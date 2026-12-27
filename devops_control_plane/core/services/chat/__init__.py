"""
SCP Chat — embedded messaging for operations.

Public API:
    from devops_control_plane.core.services.chat import send_message, list_messages
    from devops_control_plane.core.services.chat import create_thread, list_threads
    from devops_control_plane.core.services.chat import push_chat, pull_chat
    from devops_control_plane.core.services.chat import encrypt_text, decrypt_text, is_encrypted
    from devops_control_plane.core.services.chat import parse_refs, resolve_ref, autocomplete
"""

from devops_control_plane.core.services.chat.chat_crypto import (
    decrypt_text,
    encrypt_text,
    is_encrypted,
)
from devops_control_plane.core.services.chat.chat_ops import (
    create_thread,
    delete_message,
    delete_thread,
    list_messages,
    list_threads,
    pull_chat,
    push_chat,
    send_message,
    update_message_flags,
)
from devops_control_plane.core.services.chat.models import (
    ChatMessage,
    MessageFlags,
    Thread,
)
from devops_control_plane.core.services.chat.refs_autocomplete import (
    autocomplete,
)
from devops_control_plane.core.services.chat.refs_parse import (
    parse_ref_parts,
    parse_refs,
)
from devops_control_plane.core.services.chat.refs_resolve import (
    resolve_ref,
)

__all__ = [
    "ChatMessage",
    "MessageFlags",
    "Thread",
    "autocomplete",
    "create_thread",
    "decrypt_text",
    "delete_message",
    "delete_thread",
    "encrypt_text",
    "is_encrypted",
    "list_messages",
    "list_threads",
    "parse_ref_parts",
    "parse_refs",
    "pull_chat",
    "push_chat",
    "resolve_ref",
    "send_message",
    "update_message_flags",
]
