"""
jarvis/ui/settings_dialog.py
Dedicated HUD Settings, Memory Management, Security & Credentials,
Permissions, and System Diagnostics dialog for JARVIS.
"""

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QTabWidget, QWidget, QLabel,
    QPushButton, QComboBox, QSlider, QSpinBox, QCheckBox, QLineEdit,
    QListWidget, QListWidgetItem, QTextEdit, QFileDialog, QMessageBox,
    QFormLayout, QFrame, QGroupBox,
)
from PySide6.QtCore import Qt

import config
from jarvis.core.credential_manager import CredentialManager, KEY_XAI_API
from jarvis.core.permission_manager import PermissionManager, PERMISSION_LABELS
from jarvis.services.audio_service import AudioService


SETTINGS_STYLESHEET = """
QDialog {
    background-color: #040812;
    color: #dbeafe;
    border: 1px solid rgba(0, 235, 255, 0.45);
}
QTabWidget::pane {
    border: 1px solid rgba(0, 235, 255, 0.28);
    background-color: rgba(8, 15, 30, 0.92);
    border-radius: 6px;
}
QTabBar::tab {
    background-color: rgba(10, 20, 38, 0.85);
    color: #94a3b8;
    border: 1px solid rgba(0, 235, 255, 0.18);
    padding: 7px 14px;
    margin-right: 3px;
    border-top-left-radius: 5px;
    border-top-right-radius: 5px;
    font-size: 11px;
    font-weight: 600;
}
QTabBar::tab:selected {
    background-color: rgba(0, 235, 255, 0.16);
    color: #00f0ff;
    border-bottom: 2px solid #00f0ff;
}
QGroupBox {
    border: 1px solid rgba(0, 235, 255, 0.22);
    border-radius: 6px;
    margin-top: 10px;
    padding-top: 10px;
    color: #00f0ff;
    font-size: 11px;
    font-weight: bold;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 6px;
}
QLabel {
    color: #cbd5e1;
    font-size: 12px;
}
QLineEdit, QComboBox, QSpinBox, QListWidget, QTextEdit {
    background-color: #071022;
    color: #e2e8f0;
    border: 1px solid rgba(0, 235, 255, 0.35);
    border-radius: 4px;
    padding: 5px 8px;
    font-size: 12px;
}
QPushButton {
    background-color: rgba(0, 235, 255, 0.10);
    color: #00f0ff;
    border: 1px solid rgba(0, 235, 255, 0.45);
    border-radius: 5px;
    padding: 6px 12px;
    font-size: 11px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: rgba(0, 235, 255, 0.24);
}
QPushButton#dangerBtn {
    color: #fb7185;
    border-color: rgba(244, 63, 94, 0.55);
    background-color: rgba(244, 63, 94, 0.10);
}
QPushButton#dangerBtn:hover {
    background-color: rgba(244, 63, 94, 0.25);
}
QCheckBox {
    color: #e2e8f0;
    spacing: 8px;
}
"""


class SettingsDialog(QDialog):
    """Tabbed Settings, Memory, Security & Diagnostics Dialog."""

    def __init__(self, main_window, voice_worker, initial_tab: int = 0, parent=None):
        super().__init__(parent or main_window)
        self.main_window = main_window
        self.worker = voice_worker
        self.memory = voice_worker.memory

        self.setWindowTitle(f"{config.ASSISTANT_NAME} — System Configuration & Diagnostics")
        self.resize(680, 540)
        self.setStyleSheet(SETTINGS_STYLESHEET)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        self.tabs = QTabWidget(self)
        self.tabs.addTab(self._build_ai_tab(), "AI / Grok")
        self.tabs.addTab(self._build_voice_tab(), "Voice")
        self.tabs.addTab(self._build_appearance_tab(), "Appearance")
        self.tabs.addTab(self._build_memory_tab(), "Memory")
        self.tabs.addTab(self._build_security_tab(), "Security & Keys")
        self.tabs.addTab(self._build_diagnostics_tab(), "System & Diagnostics")
        self.tabs.setCurrentIndex(max(0, min(initial_tab, self.tabs.count() - 1)))
        layout.addWidget(self.tabs)

        footer = QHBoxLayout()
        footer.addStretch()
        apply_btn = QPushButton("Apply & Save", self)
        apply_btn.clicked.connect(self._apply_and_save)
        close_btn = QPushButton("Close", self)
        close_btn.clicked.connect(self.accept)
        footer.addWidget(apply_btn)
        footer.addWidget(close_btn)
        layout.addLayout(footer)

    # =========================================================================
    # Tab 1: AI Settings
    # =========================================================================
    def _build_ai_tab(self) -> QWidget:
        tab = QWidget()
        v = QVBoxLayout(tab)
        grp = QGroupBox("xAI Grok Responses API")
        form = QFormLayout(grp)

        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.addItems(config.AVAILABLE_GROK_MODELS)
        self.model_combo.setCurrentText(self.worker.brain.grok.model)
        form.addRow("Grok Model:", self.model_combo)

        self.max_tokens_spin = QSpinBox()
        self.max_tokens_spin.setRange(64, 4096)
        self.max_tokens_spin.setSingleStep(64)
        self.max_tokens_spin.setValue(self.worker.brain.grok.max_output_tokens)
        form.addRow("Max Response Tokens:", self.max_tokens_spin)

        temp_row = QHBoxLayout()
        self.temp_slider = QSlider(Qt.Horizontal)
        self.temp_slider.setRange(0, 150)
        self.temp_slider.setValue(int(self.worker.brain.grok.temperature * 100))
        self.temp_lbl = QLabel(f"{self.worker.brain.grok.temperature:.2f}")
        self.temp_slider.valueChanged.connect(lambda val: self.temp_lbl.setText(f"{val / 100.0:.2f}"))
        temp_row.addWidget(self.temp_slider)
        temp_row.addWidget(self.temp_lbl)
        form.addRow("Temperature:", temp_row)

        self.streaming_chk = QCheckBox("Enable Real-time SSE Streaming")
        self.streaming_chk.setChecked(self.worker.brain.grok.streaming)
        form.addRow("Streaming:", self.streaming_chk)

        self.ai_status_lbl = QLabel(f"Status: {self.worker.brain.grok.connection_status}")
        test_btn = QPushButton("Test / Reconnect")
        test_btn.clicked.connect(self._test_grok_connection)
        reset_conv_btn = QPushButton("New AI Context")
        reset_conv_btn.clicked.connect(lambda: (self.worker.brain.grok.reset_conversation(), self.ai_status_lbl.setText("Conversation context reset.")))
        status_row = QHBoxLayout()
        status_row.addWidget(self.ai_status_lbl)
        status_row.addStretch()
        status_row.addWidget(reset_conv_btn)
        status_row.addWidget(test_btn)
        form.addRow("Connection:", status_row)

        v.addWidget(grp)
        v.addStretch()
        return tab

    def _test_grok_connection(self):
        self.ai_status_lbl.setText("Testing connection...")
        ok, msg = self.worker.brain.grok.test_connection()
        self.ai_status_lbl.setText(("✓ " if ok else "✕ ") + msg)

    # =========================================================================
    # Tab 2: Voice Settings
    # =========================================================================
    def _build_voice_tab(self) -> QWidget:
        tab = QWidget()
        v = QVBoxLayout(tab)
        grp = QGroupBox("Voice Engine & Audio Controls")
        form = QFormLayout(grp)

        self.voice_combo = QComboBox()
        self.voice_combo.addItems(config.AVAILABLE_XAI_VOICES)
        self.voice_combo.setCurrentText(self.worker.voice_service.voice_id)
        form.addRow("Assistant Voice (xAI):", self.voice_combo)

        self.voice_mode_combo = QComboBox()
        self.voice_mode_combo.addItem("Standard STT + Neural TTS", "tts_stt")
        self.voice_mode_combo.addItem("Realtime Speech-to-Speech (grok-voice-latest)", "realtime")
        idx = self.voice_mode_combo.findData(self.worker.voice_service.voice_mode)
        if idx >= 0:
            self.voice_mode_combo.setCurrentIndex(idx)
        form.addRow("Voice Mode:", self.voice_mode_combo)

        self.lang_combo = QComboBox()
        self.lang_combo.addItem("English (en)", config.LANG_EN)
        self.lang_combo.addItem("Hindi (hi)", config.LANG_HI)
        self.lang_combo.addItem("Marathi (mr)", config.LANG_MR)
        self.lang_combo.addItem("Hinglish", config.LANG_HINGLISH)
        self.lang_combo.addItem("Auto-Detect", config.LANG_AUTO)
        lidx = self.lang_combo.findData(self.worker.voice_service.language)
        if lidx >= 0:
            self.lang_combo.setCurrentIndex(lidx)
        form.addRow("Language:", self.lang_combo)

        speed_row = QHBoxLayout()
        self.speed_slider = QSlider(Qt.Horizontal)
        self.speed_slider.setRange(70, 150)
        self.speed_slider.setValue(int(self.worker.voice_service.speed * 100))
        self.speed_lbl = QLabel(f"{self.worker.voice_service.speed:.2f}x")
        self.speed_slider.valueChanged.connect(lambda val: self.speed_lbl.setText(f"{val / 100.0:.2f}x"))
        speed_row.addWidget(self.speed_slider)
        speed_row.addWidget(self.speed_lbl)
        form.addRow("Speaking Speed:", speed_row)

        vol_row = QHBoxLayout()
        self.vol_slider = QSlider(Qt.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(int(self.worker.voice_service.volume * 100))
        self.vol_lbl = QLabel(f"{int(self.worker.voice_service.volume * 100)}%")
        self.vol_slider.valueChanged.connect(lambda val: self.vol_lbl.setText(f"{val}%"))
        vol_row.addWidget(self.vol_slider)
        vol_row.addWidget(self.vol_lbl)
        form.addRow("Voice Volume:", vol_row)

        self.mic_combo = QComboBox()
        self.mic_combo.addItem("System Default Microphone", None)
        for dev in AudioService.list_input_devices():
            self.mic_combo.addItem(f"[{dev['id']}] {dev['name']}", dev["id"])
        midx = self.mic_combo.findData(config.VOICE_INPUT_DEVICE)
        if midx >= 0:
            self.mic_combo.setCurrentIndex(midx)
        form.addRow("Microphone Device:", self.mic_combo)

        self.ptt_chk = QCheckBox("Enable Push-to-Talk Mode")
        self.ptt_chk.setChecked(config.PUSH_TO_TALK)
        form.addRow("Push-to-Talk:", self.ptt_chk)

        self.handsfree_chk = QCheckBox("Enable Hands-Free Wake Word ('JARVIS')")
        self.handsfree_chk.setChecked(config.HANDS_FREE_MODE and config.WAKE_WORD_ENABLED)
        form.addRow("Hands-Free:", self.handsfree_chk)

        self.sens_combo = QComboBox()
        self.sens_combo.addItems(["low", "normal", "high"])
        self.sens_combo.setCurrentText(config.WAKE_WORD_SENSITIVITY)
        form.addRow("Wake Sensitivity:", self.sens_combo)

        v.addWidget(grp)
        v.addStretch()
        return tab

    # =========================================================================
    # Tab 3: Appearance
    # =========================================================================
    def _build_appearance_tab(self) -> QWidget:
        tab = QWidget()
        v = QVBoxLayout(tab)
        grp = QGroupBox("HUD Appearance & Window Behavior")
        form = QFormLayout(grp)

        self.dark_mode_chk = QCheckBox("Futuristic HUD Dark Theme")
        self.dark_mode_chk.setChecked(config.DARK_MODE)
        form.addRow("Theme:", self.dark_mode_chk)

        cyan_row = QHBoxLayout()
        self.cyan_slider = QSlider(Qt.Horizontal)
        self.cyan_slider.setRange(40, 120)
        self.cyan_slider.setValue(int(config.CYAN_ACCENT_INTENSITY * 100))
        self.cyan_lbl = QLabel(f"{int(config.CYAN_ACCENT_INTENSITY * 100)}%")
        self.cyan_slider.valueChanged.connect(lambda val: self.cyan_lbl.setText(f"{val}%"))
        cyan_row.addWidget(self.cyan_slider)
        cyan_row.addWidget(self.cyan_lbl)
        form.addRow("Cyan Accent Intensity:", cyan_row)

        anim_row = QHBoxLayout()
        self.anim_slider = QSlider(Qt.Horizontal)
        self.anim_slider.setRange(20, 150)
        self.anim_slider.setValue(int(config.ANIMATION_INTENSITY * 100))
        self.anim_lbl = QLabel(f"{int(config.ANIMATION_INTENSITY * 100)}%")
        self.anim_slider.valueChanged.connect(lambda val: self.anim_lbl.setText(f"{val}%"))
        anim_row.addWidget(self.anim_slider)
        anim_row.addWidget(self.anim_lbl)
        form.addRow("Animation Intensity:", anim_row)

        self.fullscreen_chk = QCheckBox("Full-Screen HUD Mode")
        self.fullscreen_chk.setChecked(self.main_window.isFullScreen())
        form.addRow("Display:", self.fullscreen_chk)

        from pathlib import Path
        import os
        startup_lnk = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "JARVIS AI.lnk"
        self.startup_chk = QCheckBox("Launch JARVIS automatically on Windows Startup")
        self.startup_chk.setChecked(startup_lnk.exists())
        form.addRow("Startup:", self.startup_chk)

        v.addWidget(grp)
        v.addStretch()
        return tab

    # =========================================================================
    # Tab 4: Memory
    # =========================================================================
    def _build_memory_tab(self) -> QWidget:
        tab = QWidget()
        v = QVBoxLayout(tab)

        top_row = QHBoxLayout()
        self.mem_enabled_chk = QCheckBox("Persistent Memory Enabled")
        self.mem_enabled_chk.setChecked(config.MEMORY_ENABLED)
        top_row.addWidget(self.mem_enabled_chk)
        top_row.addStretch()

        self.mem_search_input = QLineEdit()
        self.mem_search_input.setPlaceholderText("Search memories...")
        self.mem_search_input.textChanged.connect(self._refresh_memory_list)
        top_row.addWidget(self.mem_search_input)
        v.addLayout(top_row)

        self.mem_list = QListWidget()
        v.addWidget(self.mem_list, stretch=1)
        self._refresh_memory_list()

        btn_row = QHBoxLayout()
        del_btn = QPushButton("Delete Selected")
        del_btn.setObjectName("dangerBtn")
        del_btn.clicked.connect(self._delete_selected_memory)

        clear_conv_btn = QPushButton("Clear Conversation History")
        clear_conv_btn.clicked.connect(self._clear_conversation_history)

        export_btn = QPushButton("Export JSON")
        export_btn.clicked.connect(self._export_memory)

        import_btn = QPushButton("Import JSON")
        import_btn.clicked.connect(self._import_memory)

        btn_row.addWidget(del_btn)
        btn_row.addWidget(clear_conv_btn)
        btn_row.addStretch()
        btn_row.addWidget(export_btn)
        btn_row.addWidget(import_btn)
        v.addLayout(btn_row)
        return tab

    def _refresh_memory_list(self):
        self.mem_list.clear()
        q = self.mem_search_input.text().strip() if hasattr(self, "mem_search_input") else ""
        memories = self.memory.search_memories(q) if q else self.memory.get_all_memories(limit=100)
        for mem in memories:
            item = QListWidgetItem(f"[{mem['category']}] {mem['content']}")
            item.setData(Qt.UserRole, ("memory", mem["id"]))
            self.mem_list.addItem(item)

        for pref in self.memory.get_all_preferences():
            text = f"[pref:{pref['key']}] {pref['value']}"
            if q and q.lower() not in text.lower():
                continue
            item = QListWidgetItem(text)
            item.setData(Qt.UserRole, ("pref", pref["key"]))
            self.mem_list.addItem(item)

    def _delete_selected_memory(self):
        item = self.mem_list.currentItem()
        if not item:
            return
        kind, ident = item.data(Qt.UserRole)
        if kind == "memory":
            self.memory.delete_memory(ident)
        elif kind == "pref":
            self.memory.delete_preference(ident)
        self._refresh_memory_list()

    def _clear_conversation_history(self):
        self.memory.clear_conversation_history()
        self.worker.brain.grok.reset_conversation()
        if hasattr(self.main_window, "_clear_chat"):
            self.main_window._clear_chat()
        QMessageBox.information(self, "Memory", "Conversation history cleared cleanly.")

    def _export_memory(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export JARVIS Memory", "jarvis_memory_export.json", "JSON (*.json)")
        if path:
            self.memory.export_memory(path)
            QMessageBox.information(self, "Export Complete", f"Memory exported to {path}")

    def _import_memory(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import JARVIS Memory", "", "JSON (*.json)")
        if path:
            imported, skipped = self.memory.import_memory(path)
            self._refresh_memory_list()
            QMessageBox.information(self, "Import Complete", f"Imported {imported} entries ({skipped} skipped).")

    # =========================================================================
    # Tab 5: Security, Credentials & Permissions
    # =========================================================================
    def _build_security_tab(self) -> QWidget:
        tab = QWidget()
        v = QVBoxLayout(tab)

        cred_grp = QGroupBox("Windows Credential Manager (Encrypted OS Storage)")
        cred_form = QFormLayout(cred_grp)

        self.key_preview_lbl = QLabel(f"Stored XAI_API_KEY: {CredentialManager.get_masked_preview(KEY_XAI_API)}")
        cred_form.addRow("Status:", self.key_preview_lbl)

        self.api_key_input = QLineEdit()
        self.api_key_input.setEchoMode(QLineEdit.Password)
        self.api_key_input.setPlaceholderText("Enter new xAI API key (stored securely in Windows Credential Manager)")
        cred_form.addRow("Update XAI Key:", self.api_key_input)

        key_btns = QHBoxLayout()
        save_key_btn = QPushButton("Save Key to Credential Manager")
        save_key_btn.clicked.connect(self._save_xai_key)
        del_key_btn = QPushButton("Remove Stored Key")
        del_key_btn.setObjectName("dangerBtn")
        del_key_btn.clicked.connect(self._delete_xai_key)
        key_btns.addWidget(save_key_btn)
        key_btns.addWidget(del_key_btn)
        cred_form.addRow("", key_btns)
        v.addWidget(cred_grp)

        perm_grp = QGroupBox("Resource Permissions (Grant or Revoke Access)")
        perm_layout = QVBoxLayout(perm_grp)
        self.perm_checks = {}
        current_perms = PermissionManager.get_all()
        for key, label in PERMISSION_LABELS.items():
            chk = QCheckBox(label)
            chk.setChecked(current_perms.get(key, True))
            self.perm_checks[key] = chk
            perm_layout.addWidget(chk)

        revoke_btn = QPushButton("Revoke All Resource Permissions")
        revoke_btn.setObjectName("dangerBtn")
        revoke_btn.clicked.connect(self._revoke_all_perms)
        perm_layout.addWidget(revoke_btn)
        v.addWidget(perm_grp)
        v.addStretch()
        return tab

    def _save_xai_key(self):
        val = self.api_key_input.text().strip()
        if not val:
            return
        if CredentialManager.set_secret(KEY_XAI_API, val):
            self.api_key_input.clear()
            self.key_preview_lbl.setText(f"Stored XAI_API_KEY: {CredentialManager.get_masked_preview(KEY_XAI_API)}")
            QMessageBox.information(self, "Security", "XAI API key saved securely in Windows Credential Manager.")
        else:
            QMessageBox.warning(self, "Security", "Invalid key value.")

    def _delete_xai_key(self):
        CredentialManager.delete_secret(KEY_XAI_API)
        self.key_preview_lbl.setText(f"Stored XAI_API_KEY: {CredentialManager.get_masked_preview(KEY_XAI_API)}")

    def _revoke_all_perms(self):
        PermissionManager.revoke_all()
        for chk in self.perm_checks.values():
            chk.setChecked(False)
        self.worker.pause_listening()

    # =========================================================================
    # Tab 6: System & Diagnostics
    # =========================================================================
    def _build_diagnostics_tab(self) -> QWidget:
        tab = QWidget()
        v = QVBoxLayout(tab)

        info_grp = QGroupBox("System & Application Information")
        info_form = QFormLayout(info_grp)
        info_form.addRow("Application Version:", QLabel(f"JARVIS Desktop HUD v{config.APP_VERSION}"))
        info_form.addRow("Grok API Endpoint:", QLabel(config.XAI_RESPONSES_ENDPOINT))
        info_form.addRow("Voice Realtime Endpoint:", QLabel(config.XAI_REALTIME_URL))
        self.notif_chk = QCheckBox("Enable Desktop Notifications")
        self.notif_chk.setChecked(config.NOTIFICATIONS_ENABLED)
        info_form.addRow("Notifications:", self.notif_chk)
        v.addWidget(info_grp)

        diag_btn = QPushButton("Run Full System & API Diagnostics")
        diag_btn.clicked.connect(self._run_diagnostics)
        v.addWidget(diag_btn)

        self.diag_output = QTextEdit()
        self.diag_output.setReadOnly(True)
        v.addWidget(self.diag_output, stretch=1)
        return tab

    def _run_diagnostics(self):
        lines = ["=== JARVIS DIAGNOSTICS REPORT ==="]
        lines.append(f"Version: {config.APP_VERSION}")
        lines.append(f"XAI Credential: {CredentialManager.get_masked_preview(KEY_XAI_API)}")

        # DB Check
        try:
            mems = len(self.memory.get_all_memories(limit=500))
            prefs = len(self.memory.get_all_preferences())
            lines.append(f"SQLite Database: OK ({mems} memories, {prefs} preferences)")
        except Exception as e:
            lines.append(f"SQLite Database: ERROR ({e})")

        # Audio Check
        devs = AudioService.list_input_devices()
        lines.append(f"Audio Input Devices: {len(devs)} detected")

        # Grok Live Test
        ok, msg = self.worker.brain.grok.test_connection()
        lines.append(f"Grok API Test: {'PASS' if ok else 'FAIL'} — {msg}")

        self.diag_output.setPlainText("\n".join(lines))

    # =========================================================================
    # Apply Settings
    # =========================================================================
    def _apply_and_save(self):
        # AI
        model = self.model_combo.currentText().strip()
        max_tok = self.max_tokens_spin.value()
        temp = self.temp_slider.value() / 100.0
        streaming = self.streaming_chk.isChecked()
        self.worker.brain.grok.configure(
            model=model,
            max_output_tokens=max_tok,
            temperature=temp,
            streaming=streaming,
        )
        self.memory.set_setting("xai_model", model)
        self.memory.set_setting("xai_max_tokens", max_tok)
        self.memory.set_setting("xai_temperature", temp)

        # Voice
        voice_id = self.voice_combo.currentText()
        voice_mode = self.voice_mode_combo.currentData()
        lang = self.lang_combo.currentData()
        speed = self.speed_slider.value() / 100.0
        vol = self.vol_slider.value() / 100.0
        mic_id = self.mic_combo.currentData()
        self.worker.voice_service.configure(
            voice_id=voice_id, speed=speed, volume=vol, language=lang, voice_mode=voice_mode
        )
        self.worker.audio_service.set_input_device(mic_id)
        self.worker.set_push_to_talk(self.ptt_chk.isChecked())
        if self.handsfree_chk.isChecked():
            self.worker.enable_wake_word()
        else:
            self.worker.disable_wake_word()
        self.worker.wake_detector.set_sensitivity(self.sens_combo.currentText())

        self.memory.set_setting("voice_id", voice_id)
        self.memory.set_setting("voice_speed", speed)
        self.memory.set_setting("voice_volume", vol)
        self.memory.set_setting("language", lang)
        self.memory.set_setting("hands_free", str(self.handsfree_chk.isChecked()).lower())

        # Appearance
        config.DARK_MODE = self.dark_mode_chk.isChecked()
        config.CYAN_ACCENT_INTENSITY = self.cyan_slider.value() / 100.0
        config.ANIMATION_INTENSITY = self.anim_slider.value() / 100.0
        config.START_FULLSCREEN = self.fullscreen_chk.isChecked()
        config.MEMORY_ENABLED = self.mem_enabled_chk.isChecked()
        config.NOTIFICATIONS_ENABLED = self.notif_chk.isChecked()

        self.memory.set_setting("cyan_intensity", config.CYAN_ACCENT_INTENSITY)
        self.memory.set_setting("anim_intensity", config.ANIMATION_INTENSITY)
        self.memory.set_setting("start_fullscreen", str(config.START_FULLSCREEN).lower())
        self.memory.set_setting("memory_enabled", str(config.MEMORY_ENABLED).lower())
        self.memory.set_setting("notifications_enabled", str(config.NOTIFICATIONS_ENABLED).lower())

        # Permissions
        for key, chk in self.perm_checks.items():
            PermissionManager.set_permission(key, chk.isChecked())

        # Windows Startup Toggle (only update when state differs from shortcut existence)
        try:
            from pathlib import Path
            import os
            startup_lnk = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "JARVIS AI.lnk"
            want_startup = self.startup_chk.isChecked()
            if want_startup and not startup_lnk.exists():
                from scripts.setup_startup import enable_windows_startup
                enable_windows_startup()
            elif not want_startup and startup_lnk.exists():
                from scripts.setup_startup import disable_windows_startup
                disable_windows_startup()
        except Exception:
            pass

        if config.START_FULLSCREEN and not self.main_window.isFullScreen():
            self.main_window.showFullScreen()
        elif not config.START_FULLSCREEN and self.main_window.isFullScreen():
            self.main_window.showNormal()

        if hasattr(self.main_window, "refresh_assistant_info"):
            self.main_window.refresh_assistant_info()
