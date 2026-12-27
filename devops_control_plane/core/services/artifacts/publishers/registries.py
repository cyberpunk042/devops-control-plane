"""
crates.io and RubyGems: one command of the language's own tool does it all.

Stages: check → publish
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from abc import abstractmethod
from collections.abc import Generator
from pathlib import Path

from ..engine import ArtifactTarget
from ..version import resolve_version
from .base import (
    ArtifactPublisher,
    ArtifactPublishResult,
    ArtifactStageInfo,
    evt_log,
    evt_pipeline_done,
    evt_pipeline_start,
    evt_stage_done,
    evt_stage_error,
    evt_stage_start,
)
from .tokens import cargo_is_signed_in, find_token, gem_is_signed_in


class _RegistryPublisher(ArtifactPublisher):
    """Runs a command for each package."""

    tool = ""

    @abstractmethod
    def commands(self, project_root: Path, version: str, files: list[Path]) -> list[tuple[str, list[str]]]:
        """What to publish, and the command that does it. ValueError says why it can't be done."""

    @abstractmethod
    def token(self, project_root: Path) -> dict[str, str]:
        """The variable that gives the token to the tool. Empty if the tool is signed in."""

    def url(self, package: str) -> str:
        return ""

    def publish(
        self,
        target: ArtifactTarget,
        project_root: Path,
        version: str,
        files: list[Path],
        *,
        release_notes: str = "",
        tag_name: str = "",
        **kwargs: object,
    ) -> Generator[dict, None, ArtifactPublishResult]:
        started = time.time()
        result = ArtifactPublishResult(
            ok=False, target_name=target.name, publish_target=self.name(), version=version,
        )
        yield evt_pipeline_start([
            ArtifactStageInfo(name="check", label="Check"),
            ArtifactStageInfo(name="publish", label=f"Publish to {self.label()}"),
        ])

        def fail(stage: str, error: str) -> Generator[dict, None, ArtifactPublishResult]:
            result.error = error
            result.duration_ms = int((time.time() - started) * 1000)
            yield evt_stage_error(stage, error)
            yield evt_pipeline_done(ok=False, total_ms=result.duration_ms, error=error)
            return result

        yield evt_stage_start("check", "Check")
        if not shutil.which(self.tool):
            return (yield from fail("check", f"{self.tool} not found"))
        try:
            commands = self.commands(project_root, version, files)
            env = {**os.environ, **self.token(project_root)}
        except ValueError as e:
            return (yield from fail("check", str(e)))
        for package, _ in commands:
            yield evt_log(package, "check")
        yield evt_stage_done("check", int((time.time() - started) * 1000))

        publishing = time.time()
        yield evt_stage_start("publish", f"Publish to {self.label()}")
        for package, command in commands:
            try:
                proc = subprocess.Popen(
                    command, cwd=str(project_root), env=env, stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", bufsize=1,
                )
            except OSError as e:
                return (yield from fail("publish", str(e)))
            assert proc.stdout is not None  # stdout=PIPE
            for line in proc.stdout:
                yield evt_log(line.rstrip("\n"), "publish")
            if proc.wait() != 0:
                done = f" (already published: {', '.join(result.files_published)})" if result.files_published else ""
                return (yield from fail("publish", f"{' '.join(command[:2])} failed for {package}{done}"))
            result.files_published.append(package)
            result.url = self.url(package)
        if result.url:
            yield evt_log(result.url, "publish")
        yield evt_stage_done("publish", int((time.time() - publishing) * 1000))

        result.ok = True
        result.duration_ms = int((time.time() - started) * 1000)
        yield evt_pipeline_done(ok=True, total_ms=result.duration_ms)
        return result


class CratesPublisher(_RegistryPublisher):
    """Publishes a crate. Cargo packs it from the sources, not from what was built."""

    tool = "cargo"
    packs_itself = True

    def name(self) -> str:
        return "crates-io"

    def label(self) -> str:
        return "crates.io"

    def commands(self, project_root: Path, version: str, files: list[Path]) -> list[tuple[str, list[str]]]:
        import tomllib

        try:
            package = tomllib.loads((project_root / "Cargo.toml").read_text(encoding="utf-8")).get("package")
        except (OSError, ValueError) as e:
            raise ValueError(f"Can't read Cargo.toml: {e}") from e
        if not package:
            raise ValueError("Cargo.toml has no [package]: publish the crates of a workspace from their folders")
        if package.get("publish") is False:
            raise ValueError("Cargo.toml says publish = false")
        return [(f"{package['name']} {resolve_version(project_root)[0]}", ["cargo", "publish"])]

    def token(self, project_root: Path) -> dict[str, str]:
        token = find_token(project_root, "CARGO_REGISTRY_TOKEN") or find_token(project_root, "CRATES_TOKEN")
        if not token and not cargo_is_signed_in():
            raise ValueError("Missing CARGO_REGISTRY_TOKEN")
        return {"CARGO_REGISTRY_TOKEN": token} if token else {}

    def url(self, package: str) -> str:
        return f"https://crates.io/crates/{package.replace(' ', '/')}"


class RubyGemsPublisher(_RegistryPublisher):
    """Publishes the .gem files of a version."""

    tool = "gem"

    def name(self) -> str:
        return "rubygems"

    def label(self) -> str:
        return "RubyGems"

    def choose(self, names: list[str], version: str) -> list[str]:
        """The gems of this version: older ones are often in the same folder.

        A gem for one platform is named shop-1.2.0-x86_64-linux.gem.
        """
        return [
            name for name in names
            if name.endswith(f"-{version}.gem") or (name.endswith(".gem") and f"-{version}-" in name)
        ]

    def commands(self, project_root: Path, version: str, files: list[Path]) -> list[tuple[str, list[str]]]:
        gems = [file for file in files if file.suffix == ".gem"]
        if not gems:
            raise ValueError(f"No gem of the version {version}: build it first")
        return [(gem.name, ["gem", "push", str(gem)]) for gem in gems]

    def token(self, project_root: Path) -> dict[str, str]:
        token = find_token(project_root, "GEM_HOST_API_KEY")
        if not token and not gem_is_signed_in():
            raise ValueError("Missing GEM_HOST_API_KEY")
        return {"GEM_HOST_API_KEY": token} if token else {}
