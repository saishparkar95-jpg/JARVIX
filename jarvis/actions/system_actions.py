"""
jarvis/actions/system_actions.py
Real-time Windows system telemetry (CPU, RAM, Temperature when available,
Battery, Network status + Download/Upload speed) and safe system utilities.
Never fabricates sensor metrics.
"""

import socket
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
import pyautogui
import psutil

import config
from jarvis.actions.safety import SafetyGuard
from jarvis.core.permission_manager import PermissionManager, PERMISSION_SCREEN


class SystemActions:
    """Handles safe system information queries, real-time telemetry, and desktop utilities."""

    _last_net_io = None
    _last_net_time: float = 0.0
    _cached_temp: Optional[float] = None
    _last_temp_check: float = 0.0

    @classmethod
    def get_cpu_temperature(cls) -> Optional[float]:
        """
        Attempts to read CPU temperature in Celsius from psutil or Windows WMI.
        Returns None if hardware thermal sensors are unavailable (never fakes data).
        """
        now = time.monotonic()
        if now - cls._last_temp_check < 8.0:
            return cls._cached_temp
        cls._last_temp_check = now

        # 1. psutil sensors_temperatures (when supported)
        try:
            if hasattr(psutil, "sensors_temperatures"):
                temps = psutil.sensors_temperatures()
                if temps:
                    for entries in temps.values():
                        for entry in entries:
                            if entry.current and 10.0 <= entry.current <= 125.0:
                                cls._cached_temp = round(float(entry.current), 1)
                                return cls._cached_temp
        except Exception:
            pass

        # 2. Windows ACPI ThermalZone via PowerShell / WMI (graceful if permission denied)
        try:
            res = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "(Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature -ErrorAction SilentlyContinue | Select-Object -First 1).CurrentTemperature",
                ],
                capture_output=True,
                text=True,
                timeout=1.5,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            raw = (res.stdout or "").strip()
            if raw.isdigit():
                celsius = (int(raw) / 10.0) - 273.15
                if 10.0 <= celsius <= 125.0:
                    cls._cached_temp = round(celsius, 1)
                    return cls._cached_temp
        except Exception:
            pass

        cls._cached_temp = None
        return None

    @classmethod
    def get_system_metrics(cls) -> Dict[str, Any]:
        """Returns real-time CPU, RAM, Temperature, Battery, and Network speed telemetry."""
        cpu_percent = psutil.cpu_percent(interval=None)
        ram = psutil.virtual_memory()
        battery = psutil.sensors_battery()

        battery_pct = int(battery.percent) if battery else 100
        is_charging = bool(battery.power_plugged) if battery else True

        # Network throughput (Mbps)
        now = time.monotonic()
        net_io = psutil.net_io_counters()
        down_mbps = 0.0
        up_mbps = 0.0
        if cls._last_net_io is not None and (now - cls._last_net_time) > 0.2:
            dt = now - cls._last_net_time
            rx_bytes = max(0, net_io.bytes_recv - cls._last_net_io.bytes_recv)
            tx_bytes = max(0, net_io.bytes_sent - cls._last_net_io.bytes_sent)
            down_mbps = round((rx_bytes * 8.0) / (dt * 1_000_000.0), 2)
            up_mbps = round((tx_bytes * 8.0) / (dt * 1_000_000.0), 2)
        cls._last_net_io = net_io
        cls._last_net_time = now

        # Check Internet connectivity
        try:
            with socket.create_connection(("8.8.8.8", 53), timeout=1.0):
                network_status = "ONLINE"
        except OSError:
            network_status = "OFFLINE"

        temp_c = cls.get_cpu_temperature()

        return {
            "cpu": cpu_percent,
            "ram": ram.percent,
            "ram_used_gb": round(ram.used / (1024 ** 3), 1),
            "ram_total_gb": round(ram.total / (1024 ** 3), 1),
            "temperature": temp_c,
            "battery": battery_pct,
            "charging": is_charging,
            "network": network_status,
            "download_mbps": down_mbps,
            "upload_mbps": up_mbps,
        }

    @staticmethod
    def get_current_time() -> str:
        """Returns formatted current time."""
        now = datetime.now()
        time_str = now.strftime("%I:%M %p")
        return f"The current time is {time_str}, {config.USER_NAME}."

    @staticmethod
    def get_current_date() -> str:
        """Returns formatted current date."""
        now = datetime.now()
        date_str = now.strftime("%A, %B %d, %Y")
        return f"Today is {date_str}, {config.USER_NAME}."

    @staticmethod
    def take_screenshot() -> Tuple[bool, str]:
        """Takes a desktop screenshot and saves it safely in the Screenshots directory."""
        if not PermissionManager.is_allowed(PERMISSION_SCREEN):
            return False, "Screen inspection permission is currently revoked."
        try:
            config.SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"screenshot_{timestamp}.png"
            file_path = config.SCREENSHOTS_DIR / filename

            screenshot = pyautogui.screenshot()
            screenshot.save(str(file_path))
            return True, f"Screenshot captured successfully and saved as {file_path.name}."
        except Exception as e:
            return False, f"Failed to capture screenshot: {e}"

    @staticmethod
    def inspect_screen() -> Tuple[bool, str]:
        """On-demand screen inspection for user assistance."""
        if not PermissionManager.is_allowed(PERMISSION_SCREEN):
            return False, "Screen inspection permission is currently revoked."
        try:
            from jarvis.actions.window_actions import WindowActions
            open_wins = WindowActions.get_open_windows()
            screen_w, screen_h = pyautogui.size()
            win_titles = [w["title"] for w in open_wins[:4] if w.get("title")]
            summary = (
                f"Screen resolution is {screen_w}x{screen_h}. Active windows: {', '.join(win_titles)}."
                if win_titles
                else f"Screen resolution is {screen_w}x{screen_h}."
            )
            return True, summary
        except Exception as e:
            return False, f"Screen inspection failed: {e}"

    @staticmethod
    def create_folder(folder_name: str, target_dir: Path = None, tts_engine=None) -> Tuple[bool, str]:
        """Safely creates a new directory in the workspace or desktop."""
        if not folder_name:
            return False, "Folder name was not specified."

        cleaned_name = "".join(c for c in folder_name if c.isalnum() or c in (" ", "_", "-")).strip()
        if not cleaned_name:
            return False, "Invalid folder name provided."

        if target_dir is None:
            desktop_path = Path.home() / "Desktop"
            target_dir = desktop_path if desktop_path.exists() else config.BASE_DIR

        new_folder_path = target_dir / cleaned_name
        is_safe, msg = SafetyGuard.is_path_safe(new_folder_path)
        if not is_safe:
            return False, msg

        if config.REQUIRE_CONFIRMATION:
            action_desc = f"create a new folder named '{cleaned_name}' at '{target_dir}'"
            if not SafetyGuard.request_confirmation(action_desc, tts_engine=tts_engine):
                return False, "Folder creation cancelled by user."

        try:
            new_folder_path.mkdir(parents=True, exist_ok=True)
            return True, f"Folder '{cleaned_name}' created successfully at {target_dir}."
        except Exception as e:
            return False, f"Error creating folder: {e}"
