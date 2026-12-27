"""Backup restore, import, wipe, and in-place encryption operations."""

from __future__ import annotations

import contextlib
import io
import json
import logging
import posixpath
import tarfile
import tempfile
import zlib
from datetime import UTC, datetime
from pathlib import Path

from devops_control_plane.core.services.audit_helpers import make_auditor

from .archive import preview_backup
from .common import (
    backup_dir_for,
    decrypt_archive,
    encrypt_archive,
    get_enc_key,
    resolve_folder,
)
from .extras import _cleanup_release_sidecar

logger = logging.getLogger(__name__)


_audit = make_auditor("backup")

_PROTECTED_DIRS = frozenset({
    ".backup", ".git", ".github", ".venv", "venv", "__pycache__",
    "node_modules", ".mypy_cache", ".ruff_cache", ".pytest_cache",
})


def _write_file(dest: Path, content: bytes, mode: int) -> None:
    """Write a restored file. A new one gets the permissions it had in the backup."""
    is_new = not dest.exists()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(content)
    if is_new:
        dest.chmod(mode & 0o777 | 0o600)


def _convert(name: str, content: bytes, key: str, *, encrypt: bool) -> bytes:
    """Encrypt or decrypt the contents of a file from a backup."""
    from devops_control_plane.core.services.content.crypto import (
        decrypt_file_to_memory,
        encrypt_file,
    )

    with tempfile.TemporaryDirectory() as folder:  # only readable by this user
        path = Path(folder) / Path(name).name
        path.write_bytes(content)
        if encrypt:
            return encrypt_file(path, key).read_bytes()
        return decrypt_file_to_memory(path, key)[0]


def _check_selection(tar_path: Path, selected: set[str]) -> str:
    """Why nothing should be changed: the archive is damaged, or lacks a chosen file."""
    try:
        with tarfile.open(tar_path, "r:gz") as tar:
            missing = selected - {m.name for m in tar.getmembers() if m.isfile()}
    except (tarfile.TarError, OSError, EOFError, zlib.error) as e:
        return f"Failed to read archive: {e}"
    return f"Not in this backup: {', '.join(sorted(missing))}" if missing else ""


def restore_backup(
    project_root: Path,
    backup_path: str,
    *,
    paths: list[str] | None = None,
    wipe_first: bool = False,
    target_folder: str = "",
    encrypt_restored: bool = False,
    decrypt_restored: bool = False,
) -> dict:
    """Restore (OVERRIDE) files from a backup archive."""
    if not backup_path:
        return {"error": "Missing 'backup_path'"}

    root = project_root
    file_path = (root / backup_path).resolve()

    try:
        file_path.relative_to(root)
    except ValueError:
        return {"error": "Invalid path"}

    if not file_path.exists():
        return {"error": "File not found"}

    selected_paths = set(paths) if paths else set()

    # Encryption key for enc/dec options
    enc_key = ""
    if encrypt_restored or decrypt_restored:
        enc_key = get_enc_key(root)
        if not enc_key:
            return {"error": "CONTENT_VAULT_ENC_KEY not set — cannot encrypt/decrypt during restore"}

    # Handle encrypted archives
    is_encrypted = file_path.name.endswith(".enc")
    tar_path = file_path

    if is_encrypted:
        archive_key = get_enc_key(root)
        if not archive_key:
            return {"error": "CONTENT_VAULT_ENC_KEY not set — cannot restore encrypted backup"}
        try:
            tar_path = decrypt_archive(file_path, archive_key)
        except Exception as e:
            return {"error": f"Failed to decrypt archive: {e}"}

    problem = _check_selection(tar_path, selected_paths)
    if not problem and wipe_first and target_folder and resolve_folder(root, target_folder) is None:
        problem = f"Wipe folder not found: {target_folder}"
    if problem:
        if is_encrypted:
            tar_path.unlink(missing_ok=True)
        return {"error": problem}

    # Wipe before restore
    wiped_count = 0
    if wipe_first and target_folder:
        wipe_folder_path = resolve_folder(root, target_folder)
        if wipe_folder_path is None:
            return {"error": f"Wipe folder not found: {target_folder}"}

        to_wipe: list[Path] = []
        for f in sorted(wipe_folder_path.rglob("*")):
            if not f.is_file():
                continue
            parts = set(f.relative_to(wipe_folder_path).parts)
            if parts & _PROTECTED_DIRS:
                continue
            to_wipe.append(f)

        if to_wipe:
            # Safety backup
            safety_dir = backup_dir_for(wipe_folder_path)
            now = datetime.now(UTC)
            safety_name = f"backup_{now.strftime('%Y%m%dT%H%M%S')}_pre_wipe.tar.gz"
            safety_path = safety_dir / safety_name
            try:
                with tarfile.open(safety_path, "w:gz") as tar:
                    manifest = {
                        "format_version": 2,
                        "created_at": now.isoformat(),
                        "trigger": "pre_wipe_restore",
                        "target_folder": target_folder,
                        "stats": {"total_files": len(to_wipe)},
                        "files": [str(f.relative_to(root)) for f in to_wipe],
                    }
                    mb = json.dumps(manifest, indent=2).encode("utf-8")
                    info_m = tarfile.TarInfo(name="backup_manifest.json")
                    info_m.size = len(mb)
                    info_m.mtime = int(now.timestamp())
                    tar.addfile(info_m, io.BytesIO(mb))
                    for f in to_wipe:
                        tar.add(str(f), arcname=str(f.relative_to(root)))
            except Exception as e:
                logger.exception("Pre-wipe backup failed — aborting restore")
                if is_encrypted:
                    tar_path.unlink(missing_ok=True)
                return {"error": f"Pre-wipe backup failed (restore aborted): {e}"}

            for f in to_wipe:
                try:
                    _cleanup_release_sidecar(f, root)
                    f.unlink()
                    wiped_count += 1
                except Exception:
                    pass

            # Clean up empty directories
            for d in sorted(
                (d for d in wipe_folder_path.rglob("*") if d.is_dir()),
                reverse=True,
            ):
                if d.name in _PROTECTED_DIRS:
                    continue
                with contextlib.suppress(OSError):
                    d.rmdir()

            logger.info("Pre-restore wipe: %d files deleted from %s", wiped_count, target_folder)

    restored: list[str] = []
    overridden: list[str] = []
    skipped: list[str] = []
    failed: list[dict[str, str]] = []

    try:
        with tarfile.open(tar_path, "r:gz") as tar:
            for member in tar.getmembers():
                if not member.isfile() or member.name == "backup_manifest.json":
                    continue

                if selected_paths and member.name not in selected_paths:
                    continue

                dest = root / member.name
                try:
                    dest.resolve().relative_to(root)
                except ValueError:
                    skipped.append(member.name)
                    continue

                fobj = tar.extractfile(member)
                if fobj:
                    content = fobj.read()
                    final_dest = dest
                    is_enc = member.name.endswith(".enc")

                    try:
                        if decrypt_restored and is_enc:
                            content = _convert(member.name, content, enc_key, encrypt=False)
                            final_dest = root / member.name.removesuffix(".enc")
                        elif encrypt_restored and not is_enc:
                            content = _convert(member.name, content, enc_key, encrypt=True)
                            final_dest = root / f"{member.name}.enc"
                        was_override = final_dest.exists()
                        _write_file(final_dest, content, member.mode)
                    except Exception as e:
                        logger.warning("Could not restore %s: %s", member.name, e)
                        failed.append({"path": member.name, "error": str(e)})
                        continue

                    rel = str(final_dest.relative_to(root))
                    restored.append(rel)
                    if was_override:
                        overridden.append(rel)
                else:
                    skipped.append(member.name)

        logger.info(
            "Restore: %d restored (%d overrides), %d skipped from %s",
            len(restored), len(overridden), len(skipped), backup_path,
        )
        result = {
            "success": True,
            "restored": restored,
            "overridden": overridden,
            "skipped": skipped,
            "failed": failed,
            "wiped_count": wiped_count,
        }
        new_files = [f for f in restored if f not in overridden]
        _audit(
            "♻️ Backup Restored",
            f"{backup_path} → {target_folder or 'project root'}"
            + f" ({len(restored)} files"
            + (f", {len(overridden)} overrides" if overridden else "")
            + ")"
            + (f" · {len(failed)} failed" if failed else "")
            + (" · wiped first" if wipe_first else ""),
            action="restored",
            target=backup_path,
            detail={
                "files": restored,
                **({"overridden": overridden} if overridden else {}),
                **({"new": new_files} if new_files else {}),
                **({"failed": failed} if failed else {}),
            },
            before_state={
                "source": backup_path,
                "encrypted_archive": is_encrypted,
                **({
                    "wiped_files": wiped_count,
                    "wiped_folder": target_folder,
                } if wipe_first else {}),
            },
            after_state={
                "destination": target_folder or "(project root)",
                "restored_files": len(restored),
                "overridden_files": len(overridden),
                "new_files": len(new_files),
                "skipped_files": len(skipped),
                **({
                    "encrypt_on_restore": True,
                } if encrypt_restored else {}),
                **({
                    "decrypt_on_restore": True,
                } if decrypt_restored else {}),
            },
        )
        return result

    except Exception as e:
        logger.exception("Restore failed")
        _audit(
            "❌ Restore Failed",
            f"{backup_path}: {e}",
            detail={"backup": backup_path, "error": str(e)},
        )
        return {"error": f"Restore failed: {e}"}
    finally:
        if is_encrypted and tar_path != file_path and tar_path.exists():
            with contextlib.suppress(OSError):
                tar_path.unlink()


def plan_restore(
    project_root: Path,
    backup_path: str,
    paths: list[str] | None = None,
    *,
    keep_existing: bool = False,
    encrypt: bool = False,
    decrypt: bool = False,
) -> dict:
    """What a restore would do, without changing anything.

    Args:
        paths: Files or folders of the backup. None or empty = everything.

    Returns:
        {"selected": names in the archive, "new", "replaced", "kept": files of
        the project} or {"error": "..."}.
    """
    root = project_root.resolve()
    preview = preview_backup(root, backup_path)
    if "error" in preview:
        return {"error": preview["error"]}
    names = [str(f["path"]) for f in preview["files"]]

    if paths:
        chosen: set[str] = set()
        for path in paths:
            wanted = posixpath.normpath(path)
            matches = {
                n for n in names if wanted == "." or n == wanted or n.startswith(f"{wanted}/")
            }
            if not matches:
                return {"error": f"Not in this backup: {path}"}
            chosen |= matches
        names = [n for n in names if n in chosen]

    plan: dict[str, list[str]] = {"selected": names, "new": [], "replaced": [], "kept": []}
    for name in names:
        if not (root / name).resolve().is_relative_to(root):
            return {"error": f"This backup has a file outside the project: {name}"}
        target = name
        if decrypt and name.endswith(".enc"):
            target = name.removesuffix(".enc")
        elif encrypt and not name.endswith(".enc"):
            target = f"{name}.enc"
        exists = (root / target).exists()
        plan["new" if not exists else "kept" if keep_existing else "replaced"].append(target)
    return plan


def import_backup(project_root: Path, backup_path: str, *, paths: list[str] | None = None) -> dict:
    """Import (ADDITIVE) from a backup archive. Existing files are skipped."""
    if not backup_path:
        return {"error": "Missing 'backup_path'"}

    root = project_root
    file_path = (root / backup_path).resolve()

    try:
        file_path.relative_to(root)
    except ValueError:
        return {"error": "Invalid path"}

    if not file_path.exists():
        return {"error": "File not found"}

    is_encrypted = file_path.name.endswith(".enc")
    tar_path = file_path

    if is_encrypted:
        enc_key = get_enc_key(root)
        if not enc_key:
            return {"error": "CONTENT_VAULT_ENC_KEY not set"}
        try:
            tar_path = decrypt_archive(file_path, enc_key)
        except Exception as e:
            return {"error": f"Failed to decrypt archive: {e}"}

    selected_paths = set(paths) if paths else set()
    problem = _check_selection(tar_path, selected_paths)
    if problem:
        if is_encrypted:
            tar_path.unlink(missing_ok=True)
        return {"error": problem}

    imported: list[str] = []
    skipped: list[str] = []

    try:
        with tarfile.open(tar_path, "r:gz") as tar:
            for member in tar.getmembers():
                if not member.isfile() or member.name == "backup_manifest.json":
                    continue

                if selected_paths and member.name not in selected_paths:
                    continue

                dest = root / member.name
                try:
                    dest.resolve().relative_to(root)
                except ValueError:
                    skipped.append(f"{member.name} (path traversal)")
                    continue

                if dest.exists():
                    skipped.append(f"{member.name} (exists)")
                    continue

                fobj = tar.extractfile(member)
                if fobj:
                    _write_file(dest, fobj.read(), member.mode)
                    imported.append(member.name)
                else:
                    skipped.append(f"{member.name} (empty)")

        logger.info("Import: %d imported, %d skipped from %s", len(imported), len(skipped), backup_path)
        _audit(
            "📥 Backup Imported",
            f"{backup_path} → project (additive) · {len(imported)} new, {len(skipped)} skipped",
            action="imported",
            target=backup_path,
            detail={"files": imported},
            before_state={
                "source": backup_path,
                "encrypted_archive": is_encrypted,
            },
            after_state={
                "new_files": len(imported),
                "skipped_existing": len(skipped),
                "mode": "additive (no overwrite)",
            },
        )
        return {"success": True, "imported": imported, "skipped": skipped}

    except Exception as e:
        logger.exception("Import failed")
        return {"error": f"Import failed: {e}"}
    finally:
        if is_encrypted and tar_path != file_path and tar_path.exists():
            with contextlib.suppress(OSError):
                tar_path.unlink()


def wipe_folder(
    project_root: Path,
    target_folder: str,
    paths: list[str],
    *,
    create_backup_first: bool = True,
) -> dict:
    """Factory-reset a folder: optionally back up first, then delete selected files."""
    if not target_folder:
        return {"error": "Missing 'target_folder'"}
    if not paths:
        return {"error": "No paths specified — select files to wipe"}

    folder = resolve_folder(project_root, target_folder)
    if folder is None:
        return {"error": f"Folder not found: {target_folder}"}

    root = project_root

    to_delete: list[Path] = []
    for p in paths:
        abs_p = (root / p).resolve()
        try:
            abs_p.relative_to(root)
        except ValueError:
            continue
        if abs_p.is_file():
            to_delete.append(abs_p)
        elif abs_p.is_dir() and abs_p.name != ".backup":
            for f in sorted(abs_p.rglob("*")):
                if f.is_file() and ".backup" not in f.parts:
                    to_delete.append(f)

    if not to_delete:
        return {"error": "Nothing to wipe"}

    backup_info = None
    if create_backup_first:
        bak_dir = backup_dir_for(folder)
        now = datetime.now(UTC)
        timestamp = now.strftime("%Y%m%dT%H%M%S")
        archive_name = f"backup_{timestamp}.tar.gz"
        archive_path = bak_dir / archive_name

        manifest = {
            "format_version": 2,
            "created_at": now.isoformat(),
            "trigger": "factory_reset",
            "target_folder": target_folder,
            "stats": {
                "total_files": len(to_delete),
                "total_bytes": sum(f.stat().st_size for f in to_delete),
            },
            "files": [str(f.relative_to(root)) for f in to_delete],
        }

        try:
            with tarfile.open(archive_path, "w:gz") as tar:
                manifest_bytes = json.dumps(manifest, indent=2).encode("utf-8")
                info = tarfile.TarInfo(name="backup_manifest.json")
                info.size = len(manifest_bytes)
                info.mtime = int(now.timestamp())
                tar.addfile(info, io.BytesIO(manifest_bytes))
                for f in to_delete:
                    tar.add(str(f), arcname=str(f.relative_to(root)))
            backup_info = {
                "filename": archive_name,
                "full_path": str(archive_path.relative_to(root)),
                "size_bytes": archive_path.stat().st_size,
            }
        except Exception as e:
            logger.exception("Pre-wipe backup failed")
            return {"error": f"Backup failed (wipe aborted): {e}"}

    deleted: list[str] = []
    errors: list[str] = []
    for f in to_delete:
        try:
            _cleanup_release_sidecar(f, root)
            f.unlink()
            deleted.append(str(f.relative_to(root)))
        except Exception as e:
            errors.append(f"{f.relative_to(root)}: {e}")

    for dirpath in sorted(set(f.parent for f in to_delete), key=lambda d: -len(d.parts)):
        try:
            if dirpath.is_dir() and dirpath != folder and dirpath.name != ".backup":
                remaining = [x for x in dirpath.iterdir() if x.name != ".backup"]
                if not remaining:
                    dirpath.rmdir()
        except OSError:
            pass

    logger.info("Wipe: %d deleted, %d errors in %s", len(deleted), len(errors), target_folder)
    _audit(
        "🧹 Folder Wiped",
        f"{target_folder}: {len(deleted)} files removed"
        + (f" · safety backup: {backup_info['filename']}" if backup_info else " · NO backup"),
        action="wiped",
        target=target_folder,
        detail={"files": deleted},
        before_state={
            "folder": target_folder,
            "selected_items": len(paths),
            "safety_backup": backup_info["filename"] if backup_info else "(none)",
        },
        after_state={
            "deleted_files": len(deleted),
            "errors": len(errors),
        },
    )
    return {"success": True, "deleted": deleted, "errors": errors, "backup": backup_info}


# ═══════════════════════════════════════════════════════════════════
#  In-place encrypt / decrypt
# ═══════════════════════════════════════════════════════════════════


def encrypt_backup_inplace(project_root: Path, backup_path: str) -> dict:
    """Encrypt an existing .tar.gz backup in place."""
    if not backup_path:
        return {"error": "Missing 'backup_path'"}

    passphrase = get_enc_key(project_root)
    if not passphrase:
        return {"error": "No CONTENT_VAULT_ENC_KEY configured"}

    file_path = (project_root / backup_path).resolve()
    try:
        file_path.relative_to(project_root)
    except ValueError:
        return {"error": "Invalid path"}

    if not file_path.exists():
        return {"error": "File not found"}

    if file_path.name.endswith(".enc"):
        return {"error": "Already encrypted"}

    try:
        enc_path = encrypt_archive(file_path, passphrase)
        _audit(
            "🔐 Backup Encrypted",
            f"{backup_path} → {enc_path.name}",
            action="encrypted",
            target=backup_path,
            before_state={
                "file": backup_path,
                "size": file_path.stat().st_size if file_path.exists() else 0,
            },
            after_state={
                "file": enc_path.name,
                "size": enc_path.stat().st_size,
            },
        )
        return {
            "success": True,
            "filename": enc_path.name,
            "full_path": str(enc_path.relative_to(project_root)),
            "size_bytes": enc_path.stat().st_size,
        }
    except Exception as e:
        logger.exception("Failed to encrypt backup")
        return {"error": f"Encryption failed: {e}"}


def decrypt_backup_inplace(project_root: Path, backup_path: str) -> dict:
    """Decrypt an existing .tar.gz.enc backup in place."""
    if not backup_path:
        return {"error": "Missing 'backup_path'"}

    passphrase = get_enc_key(project_root)
    if not passphrase:
        return {"error": "No CONTENT_VAULT_ENC_KEY configured"}

    file_path = (project_root / backup_path).resolve()
    try:
        file_path.relative_to(project_root)
    except ValueError:
        return {"error": "Invalid path"}

    if not file_path.exists():
        return {"error": "File not found"}

    if not file_path.name.endswith(".enc"):
        return {"error": "Not an encrypted archive"}

    try:
        dec_tmp = decrypt_archive(file_path, passphrase)
        dec_final = file_path.parent / file_path.name[:-4]
        dec_tmp.rename(dec_final)
        file_path.unlink()
        _audit(
            "🔓 Backup Decrypted",
            f"{backup_path} → {dec_final.name}",
            action="decrypted",
            target=backup_path,
            before_state={
                "file": file_path.name,
                "encrypted": True,
            },
            after_state={
                "file": dec_final.name,
                "size": dec_final.stat().st_size,
                "encrypted": False,
            },
        )
        return {
            "success": True,
            "filename": dec_final.name,
            "full_path": str(dec_final.relative_to(project_root)),
            "size_bytes": dec_final.stat().st_size,
        }
    except Exception as e:
        logger.exception("Failed to decrypt backup")
        return {"error": f"Decryption failed: {e}"}
