"""
jarvis/actions/window_actions.py
Windows Window Management: List, Focus, Minimize, Maximize, Restore, and Switch.
Uses Win32 native user32.dll APIs via ctypes (zero pywin32 DLL version conflicts).
"""

import ctypes
from ctypes import wintypes
from typing import List, Dict, Optional, Tuple, Any

_HAS_USER32 = hasattr(ctypes, "windll")
if _HAS_USER32:
    _user32 = ctypes.windll.user32
    _SW_MINIMIZE = 6
    _SW_MAXIMIZE = 3
    _SW_RESTORE = 9
    _WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


class WindowActions:
    """Provides safe window management controls for Windows applications."""

    @staticmethod
    def _get_window_text(hwnd: int) -> str:
        length = _user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        _user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value.strip()

    @staticmethod
    def get_open_windows() -> List[Dict[str, Any]]:
        """Returns a list of all visible, named desktop windows."""
        if not _HAS_USER32:
            return []

        windows: List[Dict[str, Any]] = []

        def _enum_cb(hwnd, _lparam):
            if _user32.IsWindowVisible(hwnd):
                title = WindowActions._get_window_text(hwnd)
                if len(title) > 1 and title not in ("Program Manager", "Settings"):
                    windows.append({"hwnd": int(hwnd), "title": title})
            return True

        try:
            cb = _WNDENUMPROC(_enum_cb)
            _user32.EnumWindows(cb, 0)
        except Exception:
            pass
        return windows

    @staticmethod
    def find_window_by_name(name_query: str) -> Optional[int]:
        """Finds the first window HWND matching the application/window name query."""
        if not name_query or not _HAS_USER32:
            return None
        clean_query = name_query.lower().strip()
        for win in WindowActions.get_open_windows():
            if clean_query in win["title"].lower():
                return win["hwnd"]
        return None

    @staticmethod
    def focus_window(app_or_window_name: str) -> Tuple[bool, str]:
        """Brings the requested window to the foreground."""
        hwnd = WindowActions.find_window_by_name(app_or_window_name)
        if not hwnd or not _HAS_USER32:
            return False, f"Window for '{app_or_window_name}' not found."
        try:
            if _user32.IsIconic(hwnd):
                _user32.ShowWindow(hwnd, _SW_RESTORE)
            _user32.SetForegroundWindow(hwnd)
            title = WindowActions._get_window_text(hwnd)
            return True, f"Focused '{title}'."
        except Exception as e:
            return False, f"Failed to focus window: {e}"

    @staticmethod
    def minimize_window(app_or_window_name: Optional[str] = None) -> Tuple[bool, str]:
        """Minimizes the requested window, or the current foreground window if None."""
        if not _HAS_USER32:
            return False, "Win32 API not available."
        try:
            hwnd = WindowActions.find_window_by_name(app_or_window_name) if app_or_window_name else _user32.GetForegroundWindow()
            if hwnd:
                _user32.ShowWindow(hwnd, _SW_MINIMIZE)
                return True, "Window minimized."
            return False, "No active window found to minimize."
        except Exception as e:
            return False, f"Failed to minimize window: {e}"

    @staticmethod
    def maximize_window(app_or_window_name: Optional[str] = None) -> Tuple[bool, str]:
        """Maximizes the requested window, or the current foreground window."""
        if not _HAS_USER32:
            return False, "Win32 API not available."
        try:
            hwnd = WindowActions.find_window_by_name(app_or_window_name) if app_or_window_name else _user32.GetForegroundWindow()
            if hwnd:
                _user32.ShowWindow(hwnd, _SW_MAXIMIZE)
                return True, "Window maximized."
            return False, "No active window found to maximize."
        except Exception as e:
            return False, f"Failed to maximize window: {e}"

    @staticmethod
    def restore_window(app_or_window_name: Optional[str] = None) -> Tuple[bool, str]:
        """Restores a minimized or maximized window."""
        if not _HAS_USER32:
            return False, "Win32 API not available."
        try:
            hwnd = WindowActions.find_window_by_name(app_or_window_name) if app_or_window_name else _user32.GetForegroundWindow()
            if hwnd:
                _user32.ShowWindow(hwnd, _SW_RESTORE)
                return True, "Window restored."
            return False, "No window found to restore."
        except Exception as e:
            return False, f"Failed to restore window: {e}"
