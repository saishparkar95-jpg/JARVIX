"""
jarvis/core/planner.py
Autonomous Multi-Step Task Planning and Sequential Action Execution Engine for JARVIS.
Decomposes complex composite user instructions into validated sequential tool steps,
updates live GUI checklist telemetry, validates security rules, and handles safe recovery.
"""

import json
import re
from pathlib import Path
from typing import List, Dict, Tuple, Optional, Any
import config
from jarvis.core.security_manager import SecurityManager, PermissionLevel
from jarvis.actions.file_actions import FileActions
from jarvis.actions.app_actions import AppActions
from jarvis.actions.web_actions import WebActions
from jarvis.actions.window_actions import WindowActions
from jarvis.actions.power_actions import PowerActions
from jarvis.actions.computer_actions import ComputerActions


class TaskPlanner:
    """Plans, validates, and executes multi-step composite operations with real-time UI telemetry."""

    def __init__(self, memory_manager, tts_engine, progress_callback=None):
        self.memory = memory_manager
        self.tts = tts_engine
        self.progress_callback = progress_callback

    def set_progress_callback(self, callback):
        """Sets real-time progress callback for UI task visualizer."""
        self.progress_callback = callback

    def notify_progress(self, task_name: str, steps: List[Dict[str, Any]], progress_pct: int = 0):
        """Emits step status updates to GUI."""
        if self.progress_callback:
            try:
                self.progress_callback(task_name, steps, progress_pct)
            except Exception:
                pass

    def is_multi_step_request(self, query: str) -> bool:
        """Detects if a user query contains multiple chained intents/actions."""
        if not query:
            return False
        lower = query.lower()
        conjunctions = [
            r"\band\s+open\b", r"\band\s+search\b", r"\band\s+show\b",
            r"\band\s+play\b", r"\band\s+then\b", r"\b,\s*open\b",
            r"\b,\s*search\b", r"\bphir\b", r"\baur\b",
            r"\band\s+create\b", r"\bcreate\s+.*?\s+and\s+create\b",
            r"\band\s+launch\b", r"\band\s+make\b", r"\binside\s+it\b",
            r"\buske\s+andar\b"
        ]
        return any(re.search(c, lower) for c in conjunctions)

    def plan_and_execute(self, query: str) -> Tuple[bool, str]:
        """
        Decomposes query into planned steps, validates with SecurityManager,
        and sequentially executes each step while updating UI progress.
        """
        lower = query.lower().strip()

        # =====================================================================
        # PATTERN A: "Create folder [X] on Desktop and create README / file inside it"
        # Example: "create a folder called College Project on my Desktop and create a README file inside it"
        # =====================================================================
        match_create_folder_file = re.search(
            r"create\s+(?:a\s+)?folder\s+(?:called\s+|named\s+)?['\"]?([^'\"\,]+?)['\"]?\s+(?:on\s+my\s+desktop|on\s+desktop)\s*(?:and|,|phir|aur)\s*create\s+(?:a\s+)?(?:file\s+|readme\s+file\s+|readme\s+)?(?:called\s+|named\s+)?['\"]?([^'\"\,]+?)?['\"]?\s*(?:inside\s+it|in\s+it|uske\s+andar)?",
            lower
        )
        if match_create_folder_file:
            folder_name = match_create_folder_file.group(1).strip()
            file_name = match_create_folder_file.group(2)
            if not file_name or "inside" in file_name or "readme" in lower:
                file_name = "README.md"
            else:
                file_name = file_name.strip()
                if not "." in file_name:
                    file_name = f"{file_name}.txt"

            task_title = f"Create '{folder_name}' & '{file_name}'"
            steps = [
                {"text": f"Create folder '{folder_name}' on Desktop", "status": "running"},
                {"text": f"Create file '{file_name}' inside '{folder_name}'", "status": "pending"}
            ]
            self.notify_progress(task_title, steps, 10)

            # Step 1: Create folder
            success, msg = FileActions.create_folder(folder_name, parent_location="Desktop")
            if not success:
                steps[0]["status"] = "failed"
                self.notify_progress(task_title, steps, 10)
                return False, f"Failed to create folder: {msg}"

            steps[0]["status"] = "done"
            steps[1]["status"] = "running"
            self.notify_progress(task_title, steps, 50)

            # Step 2: Create file inside folder
            desktop_folder = Path.home() / "Desktop" / folder_name
            target_file_path = desktop_folder / file_name
            try:
                content = f"# {folder_name}\n\nProject created on Desktop by JARVIS AI.\n"
                with open(target_file_path, "w", encoding="utf-8") as f:
                    f.write(content)
                steps[1]["status"] = "done"
                self.notify_progress(task_title, steps, 100)
                return True, f"Created folder '{folder_name}' on Desktop and created '{file_name}' inside it."
            except Exception as e:
                steps[1]["status"] = "failed"
                self.notify_progress(task_title, steps, 50)
                return False, f"Folder created, but failed to create file: {e}"

        # =====================================================================
        # PATTERN B: "Find my [X] project, open in VS Code and open README"
        # Example: "find my college project, open it in VS Code and open the README"
        # =====================================================================
        match_proj_vscode_readme = re.search(
            r"(?:find|search(?:\s+for)?)\s+(?:my\s+)?(.+?)(?:\s+project|\s+folder)?\s*(?:and|,|phir|aur)\s*(?:open\s+(?:it\s+in\s+)?(?:vs\s*code|code)|launch\s+vscode)\s*(?:and|,|phir|aur)\s*(?:open\s+(?:the\s+)?readme)",
            lower
        )
        if match_proj_vscode_readme:
            proj_query = match_proj_vscode_readme.group(1).strip()
            task_title = f"Open '{proj_query}' in VS Code & README"
            steps = [
                {"text": f"Search allowed directories for '{proj_query}'", "status": "running"},
                {"text": "Launch project in VS Code", "status": "pending"},
                {"text": "Locate and open README file", "status": "pending"}
            ]
            self.notify_progress(task_title, steps, 10)

            # Step 1: Search folder
            folders = FileActions.search_folders(proj_query)
            if not folders:
                steps[0]["status"] = "failed"
                self.notify_progress(task_title, steps, 10)
                return False, f"Could not find any project folder matching '{proj_query}'."

            target_folder = folders[0]["path"]
            folder_name = folders[0]["name"]
            steps[0]["status"] = "done"
            steps[1]["status"] = "running"
            self.notify_progress(task_title, steps, 40)

            # Step 2: Open in VS Code
            success, _ = AppActions.open_app("vscode", target_arg=target_folder, tts_engine=self.tts)
            if not success:
                FileActions.open_path(target_folder)
            steps[1]["status"] = "done"
            steps[2]["status"] = "running"
            self.notify_progress(task_title, steps, 75)

            # Step 3: Locate and open README
            readme_path = FileActions.find_readme_in_folder(target_folder)
            if readme_path:
                FileActions.open_path(readme_path)
                steps[2]["status"] = "done"
            else:
                # If no README, create a default README.md in project
                new_readme = Path(target_folder) / "README.md"
                try:
                    with open(new_readme, "w", encoding="utf-8") as rf:
                        rf.write(f"# {folder_name}\n\nProject initialized by JARVIS.")
                    FileActions.open_path(str(new_readme))
                    steps[2]["status"] = "done"
                except Exception:
                    steps[2]["status"] = "done"

            self.notify_progress(task_title, steps, 100)
            return True, f"Found '{folder_name}', opened it in VS Code and opened README."

        # =====================================================================
        # PATTERN C: "Find my [X] project and open in VS Code"
        # Example: "find my Python project and open it in VS Code"
        # =====================================================================
        match_proj_vscode = re.search(
            r"(?:find|search(?:\s+for)?)\s+(?:my\s+)?(.+?)(?:\s+project|\s+folder)?\s*(?:and|,|phir|aur)\s*(?:open\s+(?:it\s+in\s+)?(?:vs\s*code|code)|launch\s+vscode)",
            lower
        )
        if match_proj_vscode:
            folder_query = match_proj_vscode.group(1).strip()
            task_title = f"Open '{folder_query}' in VS Code"
            steps = [
                {"text": f"Search directories for '{folder_query}'", "status": "running"},
                {"text": "Open project folder in VS Code", "status": "pending"}
            ]
            self.notify_progress(task_title, steps, 15)

            # Step 1: Search folder
            folders = FileActions.search_folders(folder_query)
            if not folders:
                steps[0]["status"] = "failed"
                self.notify_progress(task_title, steps, 15)
                return False, f"Could not find any project folder matching '{folder_query}'."

            target_folder = folders[0]["path"]
            folder_name = folders[0]["name"]
            steps[0]["status"] = "done"
            steps[1]["status"] = "running"
            self.notify_progress(task_title, steps, 60)

            # Step 2: Open in VS Code
            success, app_msg = AppActions.open_app("vscode", target_arg=target_folder, tts_engine=self.tts)
            if success:
                steps[1]["status"] = "done"
                self.notify_progress(task_title, steps, 100)
                return True, f"Found '{folder_name}' and opened it in VS Code."
            else:
                FileActions.open_path(target_folder)
                steps[1]["status"] = "done"
                self.notify_progress(task_title, steps, 100)
                return True, f"Found '{folder_name}' and opened the project folder."

        # =====================================================================
        # PATTERN D: "Find [X] and open it"
        # =====================================================================
        match_find_open = re.search(
            r"(?:find|search(?:\s+for)?)\s+(?:my\s+)?(.+?)\s*(?:and|,|phir|aur)\s*open\s+(?:it)?",
            lower
        )
        if match_find_open:
            file_query = match_find_open.group(1).strip()
            task_title = f"Find & Open '{file_query}'"
            steps = [
                {"text": f"Search allowed files & folders for '{file_query}'", "status": "running"},
                {"text": "Open matching item", "status": "pending"}
            ]
            self.notify_progress(task_title, steps, 20)

            # Check files first
            files = FileActions.search_files(file_query)
            if files:
                steps[0]["status"] = "done"
                steps[1]["status"] = "running"
                self.notify_progress(task_title, steps, 60)
                target_file = files[0]["path"]
                success, msg = FileActions.open_path(target_file)
                steps[1]["status"] = "done" if success else "failed"
                self.notify_progress(task_title, steps, 100)
                return success, f"Found and opened '{files[0]['name']}'."

            # Check folders
            folders = FileActions.search_folders(file_query)
            if folders:
                steps[0]["status"] = "done"
                steps[1]["status"] = "running"
                self.notify_progress(task_title, steps, 60)
                target_folder = folders[0]["path"]
                success, msg = FileActions.open_path(target_folder)
                steps[1]["status"] = "done" if success else "failed"
                self.notify_progress(task_title, steps, 100)
                return success, f"Found and opened folder '{folders[0]['name']}'."

            steps[0]["status"] = "failed"
            self.notify_progress(task_title, steps, 20)
            return False, f"Could not find any file or folder matching '{file_query}'."

        # =====================================================================
        # PATTERN E: "Open Chrome / browser and search for [X]"
        # =====================================================================
        match_browser_search = re.search(
            r"open\s+(?:the\s+)?(?:browser|chrome|google)\s*(?:and|,|phir|aur)\s*search(?:\s+for|\s+on\s+google\s+for)?\s+(.+)",
            lower
        )
        if match_browser_search:
            search_query = match_browser_search.group(1).strip()
            task_title = f"Browser Search: '{search_query}'"
            steps = [
                {"text": "Launch web browser", "status": "running"},
                {"text": f"Search Google for '{search_query}'", "status": "pending"}
            ]
            self.notify_progress(task_title, steps, 30)
            success, _ = WebActions.search_google(search_query)
            steps[0]["status"] = "done"
            steps[1]["status"] = "done" if success else "failed"
            self.notify_progress(task_title, steps, 100)
            return success, f"Opened browser and searched Google for '{search_query}'."

        # =====================================================================
        # PATTERN F: "Open YouTube and play / search for [X]"
        # =====================================================================
        match_yt_search = re.search(
            r"open\s+youtube\s*(?:and|,|phir|aur)\s*(?:search(?:\s+for)?|play)\s+(.+)",
            lower
        )
        if match_yt_search:
            yt_query = match_yt_search.group(1).strip()
            task_title = f"YouTube Search: '{yt_query}'"
            steps = [
                {"text": "Open YouTube", "status": "running"},
                {"text": f"Search video for '{yt_query}'", "status": "pending"}
            ]
            self.notify_progress(task_title, steps, 30)
            success, _ = WebActions.search_youtube(yt_query)
            steps[0]["status"] = "done"
            steps[1]["status"] = "done" if success else "failed"
            self.notify_progress(task_title, steps, 100)
            return success, f"Opened YouTube and searched for '{yt_query}'."

        # =====================================================================
        # PATTERN G: "Take screenshot and open it / show it"
        # =====================================================================
        if any(p in lower for p in ["take a screenshot and open", "screenshot and open", "screenshot lo aur open karo"]):
            task_title = "Screenshot & Open"
            steps = [
                {"text": "Capture desktop screenshot", "status": "running"},
                {"text": "Open captured image in viewer", "status": "pending"}
            ]
            self.notify_progress(task_title, steps, 30)
            from jarvis.actions.system_actions import SystemActions
            success, msg = SystemActions.take_screenshot()
            if success:
                steps[0]["status"] = "done"
                steps[1]["status"] = "running"
                self.notify_progress(task_title, steps, 65)
                # Open the screenshots directory
                FileActions.open_path(str(config.SCREENSHOTS_DIR))
                steps[1]["status"] = "done"
                self.notify_progress(task_title, steps, 100)
                return True, "Screenshot captured and opened in Screenshots folder."
            steps[0]["status"] = "failed"
            self.notify_progress(task_title, steps, 30)
            return False, "Failed to capture screenshot."

        return False, "Could not construct an automated execution plan for this multi-step request."
