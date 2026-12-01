"""
jarvis/core/permission_manager.py
Explicit Resource Permission Registry & GUI-safe Confirmation Hook for JARVIS.
Tracks and lets the user grant or revoke permissions for Microphone, Files,
Desktop Automation, and Screen Inspection.
"""

from typing import Dict, Callable, Optional
from jarvis.core.error_handler import logger

PERMISSION_MICROPHONE = "microphone"
PERMISSION_FILES = "files"
PERMISSION_DESKTOP = "desktop_automation"
PERMISSION_SCREEN = "screen_inspection"

DEFAULT_PERMISSIONS = {
    PERMISSION_MICROPHONE: True,
    PERMISSION_FILES: True,
    PERMISSION_DESKTOP: True,
    PERMISSION_SCREEN: True,
}

PERMISSION_LABELS = {
    PERMISSION_MICROPHONE: "Microphone Audio Capture",
    PERMISSION_FILES: "Approved File & Folder Access",
    PERMISSION_DESKTOP: "Desktop Application & System Automation",
    PERMISSION_SCREEN: "On-Demand Screen & Window Inspection",
}


class PermissionManager:
    """Central permission state and runtime confirmation bridge."""

    _permissions: Dict[str, bool] = dict(DEFAULT_PERMISSIONS)
    _memory = None
    _gui_confirm_handler: Optional[Callable[[str], bool]] = None

    @classmethod
    def bind_memory(cls, memory_manager) -> None:
        """Loads persisted permission toggles from SQLite application_settings."""
        cls._memory = memory_manager
        if not memory_manager:
            return
        for perm_key in DEFAULT_PERMISSIONS:
            saved = memory_manager.get_setting(f"perm_{perm_key}")
            if saved is not None:
                cls._permissions[perm_key] = str(saved).lower() in ("true", "1", "yes")

    @classmethod
    def is_allowed(cls, resource: str) -> bool:
        """Returns True if the given resource permission is currently granted."""
        return cls._permissions.get(resource, False)

    @classmethod
    def set_permission(cls, resource: str, allowed: bool) -> None:
        """Grants or revokes a resource permission and persists it."""
        if resource not in DEFAULT_PERMISSIONS:
            return
        cls._permissions[resource] = bool(allowed)
        logger.info(f"Permission '{resource}' set to {allowed}")
        if cls._memory:
            cls._memory.set_setting(f"perm_{resource}", "true" if allowed else "false")

    @classmethod
    def revoke_all(cls) -> None:
        """Revokes all sensitive permissions."""
        for key in list(cls._permissions.keys()):
            cls.set_permission(key, False)

    @classmethod
    def get_all(cls) -> Dict[str, bool]:
        """Returns a copy of all current permission flags."""
        return dict(cls._permissions)

    @classmethod
    def register_gui_confirm_handler(cls, handler: Optional[Callable[[str], bool]]) -> None:
        """Registers a thread-safe Qt dialog handler for sensitive action confirmation."""
        cls._gui_confirm_handler = handler

    @classmethod
    def request_user_confirmation(cls, action_description: str) -> Optional[bool]:
        """
        Invokes registered GUI confirmation handler if available.
        Returns None if no GUI handler is registered (CLI fallback uses stdin).
        """
        if cls._gui_confirm_handler:
            return bool(cls._gui_confirm_handler(action_description))
        return None
