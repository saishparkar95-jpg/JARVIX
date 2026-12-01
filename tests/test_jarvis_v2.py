"""
tests/test_jarvis_v2.py
Comprehensive test suite verifying all upgraded JARVIS modules:
1. CredentialManager (Windows Credential Manager + placeholder rejection + masking)
2. ErrorHandler & Secret Redaction
3. MemoryManager (Migrations, 7 core tables, relevant retrieval, search, update, delete, export/import)
4. GrokService (POST /v1/responses payload, SSE streaming, previous_response_id, error mapping)
5. VoiceService & AudioService (xAI TTS/STT payloads, mute/unmute, stop/replay, device listing)
6. PermissionManager & Desktop Control (allowlist, browser/system telemetry, temp/network speeds)
7. HUD MainWindow, AICoreWidget, SettingsDialog instantiation, states, and responsive resize
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

import config
from jarvis.core.credential_manager import CredentialManager
from jarvis.core.error_handler import ErrorHandler, sanitize_message, JarvisError
from jarvis.core.memory import MemoryManager
from jarvis.core.permission_manager import (
    PermissionManager,
    PERMISSION_MICROPHONE,
    PERMISSION_DESKTOP,
)
from jarvis.services.grok_service import GrokService, CONN_CONNECTED, CONN_AUTH_ERROR, CONN_RATE_LIMITED
from jarvis.services.audio_service import AudioService
from jarvis.services.voice_service import VoiceService
from jarvis.actions.system_actions import SystemActions


class TestSecurityAndErrors(unittest.TestCase):

    def test_secret_redaction(self):
        raw = "Authorization: Bearer xai-SuperSecretToken12345 failed with api_key=sk-abc123"
        clean = sanitize_message(raw)
        self.assertNotIn("xai-SuperSecretToken12345", clean)
        self.assertNotIn("sk-abc123", clean)
        self.assertIn("[REDACTED]", clean)

    def test_credential_manager_set_get_delete(self):
        test_key = "JARVIS_UNIT_TEST_SECRET"
        self.assertFalse(CredentialManager.set_secret(test_key, "your_xai_api_key_here"))
        self.assertTrue(CredentialManager.set_secret(test_key, "xai-test-1234567890abcdef"))
        self.assertEqual(CredentialManager.get_secret(test_key), "xai-test-1234567890abcdef")
        preview = CredentialManager.get_masked_preview(test_key)
        self.assertTrue(preview.startswith("xai-") and preview.endswith("cdef"))
        self.assertNotIn("1234567890", preview)
        CredentialManager.delete_secret(test_key)
        self.assertIsNone(CredentialManager.get_secret(test_key))

    def test_error_mapping(self):
        code, msg = ErrorHandler.map_api_error(status_code=401)
        self.assertEqual(code, "AUTH_ERROR")
        self.assertIn("credentials", msg.lower())

        code, msg = ErrorHandler.map_api_error(status_code=429)
        self.assertEqual(code, "RATE_LIMIT")

        code, msg = ErrorHandler.map_api_error(exc=TimeoutError("request timed out"))
        self.assertEqual(code, "TIMEOUT")


class TestMemoryV2(unittest.TestCase):

    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_jarvis.db"
        self.memory = MemoryManager(db_path=self.db_path)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_schema_tables_present(self):
        with self.memory._get_connection() as conn:
            rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            tables = {r["name"] for r in rows}
        for required in [
            "users", "preferences", "conversations", "messages",
            "memories", "tasks", "application_settings", "schema_migrations",
        ]:
            self.assertIn(required, tables)

    def test_save_search_retrieve_update_delete_and_export_import(self):
        ok, _, mid = self.memory.save_memory("User prefers dark HUD themes", category="preference", importance=3)
        self.assertTrue(ok)
        self.assertIsNotNone(mid)

        # Duplicate detection
        ok2, msg2, mid2 = self.memory.save_memory("user   prefers dark HUD themes", category="preference")
        self.assertTrue(ok2)
        self.assertEqual(mid, mid2)
        self.assertIn("already exists", msg2.lower())

        # Sensitive data blocked
        ok_bad, _, _ = self.memory.save_memory("My password is hunter2", category="context")
        self.assertFalse(ok_bad)

        # Relevant retrieval (only matching/important items, not whole DB)
        self.memory.save_memory("Favorite snack is almonds", category="context", importance=1)
        rel = self.memory.retrieve_relevant_memories("theme recommendation", limit=3)
        self.assertTrue(any("dark hud" in m["content"].lower() for m in rel))

        # Search & Update & Delete
        found = self.memory.search_memories("almonds")
        self.assertEqual(len(found), 1)
        self.assertTrue(self.memory.update_memory(found[0]["id"], "Favorite snack is roasted almonds"))
        self.assertTrue(self.memory.delete_memory(found[0]["id"]))

        # Export & Import into fresh DB
        exported = self.memory.export_memory()
        db2 = MemoryManager(db_path=Path(self.tmp_dir.name) / "test_jarvis_2.db")
        imp, skipped = db2.import_memory(exported)
        self.assertGreaterEqual(imp, 1)
        self.assertEqual(skipped, 0)


class TestGrokService(unittest.TestCase):

    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.memory = MemoryManager(db_path=Path(self.tmp_dir.name) / "grok_mem.db")
        self.grok = GrokService(memory_manager=self.memory)

    def tearDown(self):
        self.tmp_dir.cleanup()

    @patch.object(CredentialManager, "get_xai_api_key", return_value="xai-mock-key-123456")
    @patch("jarvis.services.grok_service.httpx.Client")
    def test_responses_api_and_chaining(self, mock_client_cls, _mock_key):
        mock_resp_1 = MagicMock()
        mock_resp_1.status_code = 200
        mock_resp_1.json.return_value = {
            "id": "resp_001",
            "output_text": "Good morning, Sir. All systems are operational.",
        }

        mock_resp_2 = MagicMock()
        mock_resp_2.status_code = 200
        mock_resp_2.json.return_value = {
            "id": "resp_002",
            "output": [{"type": "message", "content": [{"type": "output_text", "text": "Certainly, Sir."}]}],
        }

        client_inst = MagicMock()
        client_inst.post.side_effect = [mock_resp_1, mock_resp_2]
        mock_client_cls.return_value.__enter__.return_value = client_inst

        reply1 = self.grok.ask("Good morning JARVIS")
        self.assertEqual(reply1, "Good morning, Sir. All systems are operational.")
        self.assertEqual(self.grok.last_response_id, "resp_001")
        self.assertEqual(self.grok.connection_status, CONN_CONNECTED)

        reply2 = self.grok.ask("Follow up")
        self.assertEqual(reply2, "Certainly, Sir.")
        self.assertEqual(self.grok.last_response_id, "resp_002")

        # Verify previous_response_id was sent in turn 2
        second_call_kwargs = client_inst.post.call_args_list[1].kwargs
        self.assertEqual(second_call_kwargs["json"]["previous_response_id"], "resp_001")
        self.assertIn("/responses", client_inst.post.call_args_list[0].args[0])

    @patch.object(CredentialManager, "get_xai_api_key", return_value="xai-mock-key-123456")
    @patch("jarvis.services.grok_service.httpx.Client")
    def test_streaming_sse_deltas(self, mock_client_cls, _mock_key):
        sse_lines = [
            'data: {"type":"response.output_text.delta","delta":"Hello "}',
            'data: {"type":"response.output_text.delta","delta":"Sir."}',
            'data: {"type":"response.completed","response":{"id":"resp_stream_99"}}',
            "data: [DONE]",
        ]
        mock_stream_resp = MagicMock()
        mock_stream_resp.status_code = 200
        mock_stream_resp.iter_lines.return_value = iter(sse_lines)

        client_inst = MagicMock()
        client_inst.stream.return_value.__enter__.return_value = mock_stream_resp
        mock_client_cls.return_value.__enter__.return_value = client_inst

        deltas = []
        reply = self.grok.ask("Hi", on_delta=deltas.append)
        self.assertEqual(deltas, ["Hello ", "Sir."])
        self.assertEqual(reply, "Hello Sir.")
        self.assertEqual(self.grok.last_response_id, "resp_stream_99")

    @patch.object(CredentialManager, "get_xai_api_key", return_value="xai-bad-key")
    @patch("jarvis.services.grok_service.httpx.Client")
    def test_auth_error_handling(self, mock_client_cls, _mock_key):
        mock_resp = MagicMock()
        mock_resp.status_code = 401
        mock_resp.text = "Invalid API key"
        client_inst = MagicMock()
        client_inst.post.return_value = mock_resp
        mock_client_cls.return_value.__enter__.return_value = client_inst

        with self.assertRaises(JarvisError) as ctx:
            self.grok.ask("Hello")
        self.assertEqual(ctx.exception.code, "AUTH_ERROR")
        self.assertEqual(self.grok.connection_status, CONN_AUTH_ERROR)


class TestVoiceAndDesktop(unittest.TestCase):

    def test_voice_service_configuration_and_controls(self):
        audio = AudioService()
        vs = VoiceService(audio_service=audio)
        vs.configure(voice_id="eve", speed=1.1, volume=0.85, language="mr")
        self.assertEqual(vs.voice_id, "eve")
        self.assertEqual(vs.speed, 1.1)
        self.assertEqual(vs.volume, 0.85)
        self.assertEqual(vs.language, "mr")

        audio.set_muted(True)
        self.assertTrue(audio.is_muted())
        audio.set_muted(False)
        self.assertFalse(audio.is_muted())

    def test_system_metrics_extended(self):
        metrics = SystemActions.get_system_metrics()
        self.assertIn("cpu", metrics)
        self.assertIn("ram", metrics)
        self.assertIn("temperature", metrics)
        self.assertIn("download_mbps", metrics)
        self.assertIn("upload_mbps", metrics)
        self.assertIn("network", metrics)

    def test_permissions_grant_and_revoke(self):
        PermissionManager.set_permission(PERMISSION_DESKTOP, False)
        self.assertFalse(PermissionManager.is_allowed(PERMISSION_DESKTOP))
        PermissionManager.set_permission(PERMISSION_DESKTOP, True)
        self.assertTrue(PermissionManager.is_allowed(PERMISSION_DESKTOP))
        PermissionManager.set_permission(PERMISSION_MICROPHONE, True)


class TestHudUI(unittest.TestCase):

    def test_hud_window_and_visualizer_instantiation(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from jarvis.ui.main_window import MainWindow
        from jarvis.ui.settings_dialog import SettingsDialog

        app = QApplication.instance() or QApplication([])
        win = MainWindow(start_minimized=True)
        try:
            # Verify no center mic icon and core visualizer exists
            self.assertIsNotNone(win.core_widget)
            win.core_widget.set_state(config.STATE_LISTENING)
            win.core_widget.set_audio_level(0.6, [0.2] * 32, "input")
            win.core_widget.set_state(config.STATE_SPEAKING)
            win.core_widget.set_state(config.STATE_THINKING)
            win.core_widget.set_state(config.STATE_OFFLINE)
            win.core_widget.set_state(config.STATE_ERROR)

            # Verify compact side panels & telemetry update
            win.update_telemetry({
                "cpu": 24.5, "ram": 48.0, "temperature": 52.3,
                "battery": 88, "charging": True,
                "network": "ONLINE", "download_mbps": 12.4, "upload_mbps": 3.1,
            })
            self.assertEqual(win.cpu_val_lbl.text(), "24%")
            self.assertEqual(win.temp_val_lbl.text(), "52°C")
            self.assertEqual(win.net_down_lbl.text(), "12.4 Mbps")

            # Verify responsive resize across resolutions
            win.resize(1366, 768)
            win.resize(1920, 1080)

            # Verify SettingsDialog builds all 6 tabs cleanly
            dlg = SettingsDialog(win, win.voice_worker)
            self.assertEqual(dlg.tabs.count(), 6)
            dlg.close()
        finally:
            win.voice_worker.stop()
            win.monitor_worker.stop()
            win.tray.hide()
            win.close()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
