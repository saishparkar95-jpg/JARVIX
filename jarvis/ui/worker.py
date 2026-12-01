"""
jarvis/ui/worker.py
Non-blocking QThread background workers for JARVIS HUD:
- VoiceWorker: coordinates VoiceService, AudioService, GrokService/AIBrain, IntentRouter,
  push-to-talk, hands-free mode, realtime speech-to-speech, and async text commands.
- SystemMonitorWorker: polls live CPU, RAM, Temperature, Battery, and Network speeds.
"""

import queue
import threading
import time
from typing import Optional
from PySide6.QtCore import QThread, Signal

import config
from jarvis.core.memory import MemoryManager
from jarvis.core.permission_manager import PermissionManager, PERMISSION_MICROPHONE
from jarvis.core.stt import STTEngine
from jarvis.core.tts import TTSEngine
from jarvis.core.wake_word import WakeWordDetector
from jarvis.core.brain import AIBrain
from jarvis.core.intent_router import IntentRouter
from jarvis.services.audio_service import AudioService
from jarvis.services.voice_service import VoiceService
from jarvis.actions.system_actions import SystemActions


class VoiceWorker(QThread):
    """Background worker managing voice lifecycle, text commands, and AI/voice telemetry."""

    state_changed = Signal(str, str)             # (state, details)
    mic_status_changed = Signal(str)             # (mic_status_text)
    voice_status_changed = Signal(str)           # (voice_status_text)
    ai_status_changed = Signal(str, str, str)    # (status, model, error_detail)
    audio_level_updated = Signal(float, list, str)  # (rms, waveform, source)
    partial_transcript = Signal(str)             # (partial_text)
    task_step_updated = Signal(str, list, int)   # (task_name, steps, progress_pct)
    screen_inspecting_changed = Signal(bool)
    user_spoke = Signal(str)
    jarvis_replied = Signal(str)
    error_occurred = Signal(str)                 # (diagnostic_message)
    confirmation_requested = Signal(str, object) # (description, dict_with_event_and_result)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.is_running = True
        self.manual_mic_triggered = False
        self.listening_active = False
        self.push_to_talk = config.PUSH_TO_TALK
        self.ptt_held = threading.Event()
        self.emergency_stop_requested = False
        self._text_queue: queue.Queue[str] = queue.Queue()

        # Core & Services
        self.memory = MemoryManager()
        PermissionManager.bind_memory(self.memory)
        self._load_saved_settings()

        self.audio_service = AudioService(sample_rate=16000)
        self.voice_service = VoiceService(audio_service=self.audio_service)
        self.tts = TTSEngine(voice_service=self.voice_service)
        self.stt = STTEngine(voice_service=self.voice_service)
        self.wake_detector = WakeWordDetector()
        self.brain = AIBrain(memory_manager=self.memory)
        self.router = IntentRouter(self.memory, self.brain, self.tts)

        # Subscribe to real-time audio waveform, AI status, and voice status
        self.audio_service.add_level_callback(
            lambda rms, wave, src: self.audio_level_updated.emit(rms, wave, src)
        )
        self.voice_service.add_status_callback(
            lambda st: self.voice_status_changed.emit(st)
        )
        self.brain.grok.add_status_listener(
            lambda st, detail: self.ai_status_changed.emit(st, self.brain.grok.model, detail or "")
        )

        if hasattr(self.router, "planner"):
            self.router.planner.set_progress_callback(
                lambda name, steps, pct: self.task_step_updated.emit(name, steps, pct)
            )

        # Register GUI confirmation handler for SafetyGuard
        PermissionManager.register_gui_confirm_handler(self._gui_confirm)

    def _load_saved_settings(self) -> None:
        """Restores saved user settings from SQLite application_settings."""
        settings = self.memory.get_all_settings()
        if "xai_model" in settings:
            config.XAI_MODEL = settings["xai_model"]
            config.AI_MODEL = settings["xai_model"]
        if "xai_max_tokens" in settings:
            try:
                config.XAI_MAX_OUTPUT_TOKENS = int(settings["xai_max_tokens"])
            except ValueError:
                pass
        if "xai_temperature" in settings:
            try:
                config.XAI_TEMPERATURE = float(settings["xai_temperature"])
            except ValueError:
                pass
        if "voice_id" in settings:
            config.XAI_VOICE_ID = settings["voice_id"]
        if "voice_speed" in settings:
            try:
                config.VOICE_SPEED = float(settings["voice_speed"])
            except ValueError:
                pass
        if "voice_volume" in settings:
            try:
                config.VOICE_VOLUME = float(settings["voice_volume"])
            except ValueError:
                pass
        if "language" in settings:
            config.DEFAULT_LANGUAGE = settings["language"]
            config.LANGUAGE_PREFERENCE = settings["language"]
        if "cyan_intensity" in settings:
            try:
                config.CYAN_ACCENT_INTENSITY = float(settings["cyan_intensity"])
            except ValueError:
                pass
        if "anim_intensity" in settings:
            try:
                config.ANIMATION_INTENSITY = float(settings["anim_intensity"])
            except ValueError:
                pass
        if "memory_enabled" in settings:
            config.MEMORY_ENABLED = settings["memory_enabled"].lower() == "true"
        if "notifications_enabled" in settings:
            config.NOTIFICATIONS_ENABLED = settings["notifications_enabled"].lower() == "true"
        if "start_fullscreen" in settings:
            config.START_FULLSCREEN = settings["start_fullscreen"].lower() == "true"
        if "hands_free" in settings:
            config.HANDS_FREE_MODE = settings["hands_free"].lower() == "true"
        if "push_to_talk" in settings:
            config.PUSH_TO_TALK = settings["push_to_talk"].lower() == "true"
            self.push_to_talk = config.PUSH_TO_TALK

    def _gui_confirm(self, action_description: str) -> bool:
        """Blocks worker thread safely until the GUI thread returns user's Yes/No decision."""
        payload = {"event": threading.Event(), "result": False}
        self.confirmation_requested.emit(action_description, payload)
        payload["event"].wait(timeout=30.0)
        return bool(payload["result"])

    def is_stop_command(self, query: str) -> bool:
        if not query:
            return False
        cleaned = query.strip().lower()
        stop_keywords = [
            "jarvis stop", "stop", "cancel", "shut up", "ruko", "band karo",
            "ruk jao", "dismiss", "nevermind", "abort", "quiet", "chup",
        ]
        return any(cleaned == k or cleaned.startswith(k + " ") or cleaned.endswith(" " + k) for k in stop_keywords)

    # =========================================================================
    # Async Text Command Submission (Non-blocking UI)
    # =========================================================================
    def submit_text_command(self, text: str) -> None:
        """Queues a typed command for async execution without freezing the HUD."""
        if text and text.strip():
            self._text_queue.put(text.strip())

    def _process_command_turn(self, command_text: str, speak_reply: bool = True) -> None:
        """Executes a single user turn across THINKING -> EXECUTING -> SPEAKING."""
        self.user_spoke.emit(command_text)
        if config.MEMORY_ENABLED:
            self.memory.log_conversation(config.USER_NAME, command_text)

        if self.is_stop_command(command_text):
            self.tts.stop()
            self.state_changed.emit(config.STATE_INTERRUPTED, "Operation cancelled")
            reply = f"Action cancelled, {config.USER_NAME}."
            self.jarvis_replied.emit(reply)
            if speak_reply:
                self.tts.speak(reply)
            self.state_changed.emit(config.STATE_IDLE, "Awaiting Command")
            return

        self.state_changed.emit(config.STATE_THINKING, f"Analyzing: \"{command_text[:48]}\"")
        stream_buf = []

        def _on_stream_delta(delta: str):
            stream_buf.append(delta)
            self.partial_transcript.emit("".join(stream_buf)[-160:])

        success, response_text, should_exit = self.router.process_command(command_text, on_delta=_on_stream_delta)

        if response_text and not self.emergency_stop_requested:
            self.jarvis_replied.emit(response_text)
            if config.MEMORY_ENABLED:
                self.memory.log_conversation(config.ASSISTANT_NAME, response_text)
            if speak_reply:
                self.state_changed.emit(config.STATE_SPEAKING, "Speaking response...")
                self.tts.speak(response_text)

        if not success and response_text:
            self.error_occurred.emit(response_text)

        if should_exit:
            self.is_running = False
            return

        self.state_changed.emit(config.STATE_IDLE, "Awaiting Command")

    # =========================================================================
    # Main Non-Blocking Worker Loop
    # =========================================================================
    def run(self):
        self.ai_status_changed.emit(self.brain.grok.connection_status, self.brain.grok.model, "")
        self.voice_status_changed.emit(self.voice_service.voice_status)
        self.state_changed.emit(config.STATE_IDLE, "Awaiting Command")

        if self.stt.is_microphone_paused() or not PermissionManager.is_allowed(PERMISSION_MICROPHONE):
            self.mic_status_changed.emit(config.MIC_STATE_PAUSED)
        elif not config.WAKE_WORD_ENABLED:
            self.mic_status_changed.emit(config.MIC_STATE_DISABLED)
        else:
            self.mic_status_changed.emit(config.MIC_STATE_MONITORING)

        while self.is_running:
            try:
                self.emergency_stop_requested = False

                # 1. Process any queued typed commands immediately
                try:
                    typed_cmd = self._text_queue.get_nowait()
                    self._process_command_turn(typed_cmd, speak_reply=True)
                    continue
                except queue.Empty:
                    pass

                # 2. If Realtime Voice session is active, let its async WS loop run
                if self.voice_service.is_realtime_active():
                    time.sleep(0.15)
                    continue

                # 3. Check microphone privacy & permission
                if self.stt.is_microphone_paused() or not PermissionManager.is_allowed(PERMISSION_MICROPHONE):
                    self.mic_status_changed.emit(config.MIC_STATE_PAUSED)
                    time.sleep(0.2)
                    continue

                # 4. Push-to-Talk mode
                if self.push_to_talk and not self.manual_mic_triggered:
                    if not self.ptt_held.is_set():
                        self.mic_status_changed.emit("Push-to-Talk Ready")
                        time.sleep(0.08)
                        continue
                    self.mic_status_changed.emit(config.MIC_STATE_LISTENING)
                    self.state_changed.emit(config.STATE_LISTENING, "Listening (Push-to-Talk)...")
                    cmd = self.stt.listen_command(
                        max_duration=config.WAKE_ACTIVATION_TIMEOUT,
                        on_partial=lambda p: self.partial_transcript.emit(p),
                    )
                    if cmd:
                        self._process_command_turn(cmd, speak_reply=True)
                    else:
                        self.state_changed.emit(config.STATE_IDLE, "Awaiting Command")
                    continue

                # 5. Manual listen button trigger
                if self.manual_mic_triggered:
                    self.manual_mic_triggered = False
                    self.mic_status_changed.emit(config.MIC_STATE_LISTENING)
                    self.state_changed.emit(config.STATE_LISTENING, "Listening...")
                    self.wake_detector.play_activation_sound()
                    cmd = self.stt.listen_command(
                        max_duration=config.WAKE_ACTIVATION_TIMEOUT,
                        on_partial=lambda p: self.partial_transcript.emit(p),
                    )
                    if cmd:
                        self._process_command_turn(cmd, speak_reply=True)
                    else:
                        self.state_changed.emit(config.STATE_IDLE, "Awaiting Command")
                    continue

                # 6. Hands-free Wake-Word Monitoring (Only when enabled)
                if not config.WAKE_WORD_ENABLED or not config.HANDS_FREE_MODE:
                    self.mic_status_changed.emit(config.MIC_STATE_DISABLED if not config.WAKE_WORD_ENABLED else "Standby")
                    time.sleep(0.2)
                    continue

                self.mic_status_changed.emit(config.MIC_STATE_MONITORING)
                spoken_text = self.stt.listen_continuous(max_duration=5, use_local_only=True)
                if not spoken_text or not self.is_running:
                    continue

                has_wake, extracted_cmd = self.wake_detector.check_wake_word(spoken_text)
                if not has_wake:
                    continue

                self.state_changed.emit(config.STATE_ACTIVATED, "Wake word detected")
                self.wake_detector.play_activation_sound()

                if extracted_cmd:
                    self._process_command_turn(extracted_cmd, speak_reply=True)
                else:
                    prompt_text = "Ji, batayiye." if config.DEFAULT_LANGUAGE in ["hi", "hinglish"] else "Yes, Sir?"
                    self.state_changed.emit(config.STATE_SPEAKING, prompt_text)
                    self.tts.speak(prompt_text)
                    self.mic_status_changed.emit(config.MIC_STATE_LISTENING)
                    self.state_changed.emit(config.STATE_LISTENING, "Listening for command...")
                    cmd = self.stt.listen_command(
                        max_duration=config.WAKE_ACTIVATION_TIMEOUT,
                        on_partial=lambda p: self.partial_transcript.emit(p),
                    )
                    if cmd and cmd.strip():
                        self._process_command_turn(cmd, speak_reply=True)
                    else:
                        self.state_changed.emit(config.STATE_IDLE, "Awaiting Command")

            except Exception as e:
                self.state_changed.emit(config.STATE_ERROR, str(e))
                self.error_occurred.emit(str(e))
                time.sleep(0.5)
                self.state_changed.emit(config.STATE_IDLE, "Awaiting Command")

    # =========================================================================
    # Voice & Playback Control Slots
    # =========================================================================
    def trigger_manual_listen(self):
        if self.stt.is_microphone_paused():
            self.resume_listening()
        self.manual_mic_triggered = True

    def stop_listening(self):
        self.manual_mic_triggered = False
        self.ptt_held.clear()
        if self.voice_service.is_realtime_active():
            self.voice_service.stop_realtime_session()
        self.audio_service.release_microphone()
        self.state_changed.emit(config.STATE_IDLE, "Awaiting Command")

    def pause_listening(self):
        self.stop_listening()
        self.stt.pause_microphone()
        self.mic_status_changed.emit(config.MIC_STATE_PAUSED)
        self.voice_status_changed.emit("MUTED")
        self.state_changed.emit(config.STATE_IDLE, "Microphone Muted")

    def resume_listening(self):
        if not PermissionManager.is_allowed(PERMISSION_MICROPHONE):
            self.error_occurred.emit("Microphone permission is currently revoked in Security Settings.")
            return
        self.stt.resume_microphone()
        self.mic_status_changed.emit(config.MIC_STATE_MONITORING)
        self.voice_status_changed.emit("READY")
        self.state_changed.emit(config.STATE_IDLE, "Awaiting Command")

    def disable_wake_word(self):
        config.WAKE_WORD_ENABLED = False
        config.HANDS_FREE_MODE = False
        self.mic_status_changed.emit(config.MIC_STATE_DISABLED)

    def enable_wake_word(self):
        config.WAKE_WORD_ENABLED = True
        config.HANDS_FREE_MODE = True
        self.mic_status_changed.emit(config.MIC_STATE_MONITORING)

    def set_push_to_talk(self, enabled: bool):
        self.push_to_talk = bool(enabled)
        config.PUSH_TO_TALK = self.push_to_talk
        self.memory.set_setting("push_to_talk", str(self.push_to_talk).lower())

    def ptt_press(self):
        if self.stt.is_microphone_paused():
            self.resume_listening()
        self.ptt_held.set()

    def ptt_release(self):
        self.ptt_held.clear()

    def stop_speaking(self):
        self.tts.stop()
        self.state_changed.emit(config.STATE_INTERRUPTED, "Speech interrupted")

    def replay_last(self):
        def _do_replay():
            self.state_changed.emit(config.STATE_SPEAKING, "Replaying last response...")
            self.tts.replay_last()
            self.state_changed.emit(config.STATE_IDLE, "Awaiting Command")

        threading.Thread(target=_do_replay, daemon=True).start()

    def toggle_realtime_voice(self, enable: bool):
        if enable:
            from jarvis.services.grok_service import build_jarvis_system_prompt
            instructions = build_jarvis_system_prompt(voice_concise=True)
            ok = self.voice_service.start_realtime_session(
                instructions=instructions,
                on_user_transcript=lambda t: self.user_spoke.emit(t),
                on_assistant_transcript=lambda t: self.jarvis_replied.emit(t),
                on_state=lambda st: self.state_changed.emit(st, "Realtime Voice Active"),
                on_error=lambda err: self.error_occurred.emit(err),
            )
            if not ok:
                self.error_occurred.emit("Could not start Realtime Voice session. Check XAI API key & microphone.")
        else:
            self.voice_service.stop_realtime_session()
            self.state_changed.emit(config.STATE_IDLE, "Awaiting Command")

    def trigger_emergency_stop(self):
        self.emergency_stop_requested = True
        self.stop_speaking()
        self.stop_listening()
        self.state_changed.emit(config.STATE_IDLE, "Operations Halted")

    def stop(self):
        self.is_running = False
        self.stt.is_active = False
        self.audio_service.request_stop_capture()
        self.voice_service.stop_realtime_session()
        self.wait(2000)
        self.stt.close()


class SystemMonitorWorker(QThread):
    """Polls CPU, RAM, Temperature, Battery, and Network speed periodically."""

    metrics_updated = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.is_running = True

    def run(self):
        while self.is_running:
            try:
                metrics = SystemActions.get_system_metrics()
                self.metrics_updated.emit(metrics)
            except Exception:
                pass
            time.sleep(2.0)

    def stop(self):
        self.is_running = False
        self.wait(500)
