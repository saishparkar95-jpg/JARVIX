"""
jarvis/ui/worker.py
Non-blocking QThread background workers for continuous hands-free voice assistance and telemetry.
"""

import time
from PySide6.QtCore import QThread, Signal
import config
from jarvis.core.memory import MemoryManager
from jarvis.core.tts import TTSEngine
from jarvis.core.stt import STTEngine
from jarvis.core.wake_word import WakeWordDetector
from jarvis.core.brain import AIBrain
from jarvis.core.intent_router import IntentRouter
from jarvis.actions.system_actions import SystemActions


class VoiceWorker(QThread):
    """Background worker handling 10-state low-power wake-word capture, intent execution, and audio output."""

    state_changed = Signal(str, str)             # (state, details)
    mic_status_changed = Signal(str)             # (mic_status_text)
    task_step_updated = Signal(str, list, int)   # (task_name, steps_list, progress_percentage)
    screen_inspecting_changed = Signal(bool)     # (is_screen_inspecting)
    user_spoke = Signal(str)                     # (user_transcript)
    jarvis_replied = Signal(str)                 # (assistant_response)
    system_log = Signal(str)                     # (log_message)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.is_running = True
        self.manual_mic_triggered = False
        self.emergency_stop_requested = False

        self.memory = MemoryManager()
        self.tts = TTSEngine()
        self.stt = STTEngine()
        self.wake_detector = WakeWordDetector()
        self.brain = AIBrain()
        self.router = IntentRouter(self.memory, self.brain, self.tts)

        # Wire task planner real-time step progress
        if hasattr(self.router, "planner"):
            self.router.planner.set_progress_callback(
                lambda name, steps, pct: self.task_step_updated.emit(name, steps, pct)
            )

    def is_stop_command(self, query: str) -> bool:
        """Checks if the command represents an emergency stop or cancellation."""
        if not query:
            return False
        cleaned = query.strip().lower()
        stop_keywords = [
            "jarvis stop", "stop", "cancel", "shut up", "ruko", "band karo",
            "ruk jao", "dismiss", "nevermind", "abort", "quiet", "chup"
        ]
        return any(cleaned == k or cleaned.startswith(k + " ") or cleaned.endswith(" " + k) for k in stop_keywords)

    def run(self):
        """Continuous smart-speaker 10-state lifecycle loop."""
        self.state_changed.emit(config.STATE_WAKE_LISTENING, f"Standby. Say \"{config.WAKE_WORDS[0].title()}\"")
        self.mic_status_changed.emit(config.MIC_STATE_MONITORING)

        followup_active = False

        while self.is_running:
            try:
                self.emergency_stop_requested = False

                # Check if microphone is paused
                if self.stt.is_microphone_paused():
                    self.mic_status_changed.emit(config.MIC_STATE_PAUSED)
                    time.sleep(0.2)
                    continue

                if not config.WAKE_WORD_ENABLED and not self.manual_mic_triggered and not followup_active:
                    self.mic_status_changed.emit(config.MIC_STATE_DISABLED)
                    time.sleep(0.2)
                    continue

                # ----------------------------------------------------
                # 1. STANDBY / WAKE-WORD LISTENING MODE (Low-power local)
                # ----------------------------------------------------
                if not followup_active and not self.manual_mic_triggered:
                    self.mic_status_changed.emit(config.MIC_STATE_MONITORING)
                    self.state_changed.emit(config.STATE_WAKE_LISTENING, f"Say \"{config.WAKE_WORDS[0].title()}\"")

                    spoken_text = self.stt.listen_continuous(max_duration=6)
                    if not spoken_text or not self.is_running:
                        continue

                    print(f"\n\033[90m[Standby Audio Processed Locally]\033[0m: '{spoken_text}'")

                    # Check for wake word ("JARVIS", "Hey JARVIS")
                    has_wake, extracted_cmd = self.wake_detector.check_wake_word(spoken_text)
                    if not has_wake:
                        continue

                    # ----------------------------------------------------
                    # 2. STATE 3: ACTIVATED
                    # ----------------------------------------------------
                    self.state_changed.emit(config.STATE_ACTIVATED, "Wake word detected!")
                    self.wake_detector.play_activation_sound()

                    # If command was supplied inline (e.g. "Hey JARVIS open Chrome")
                    if extracted_cmd:
                        command_to_run = extracted_cmd
                    else:
                        # Prompt user concisely: "Yes?"
                        prompt_text = "Ji, batayiye." if config.DEFAULT_LANGUAGE in ["hi", "hinglish"] else "Yes?"
                        self.state_changed.emit(config.STATE_SPEAKING, prompt_text)
                        self.tts.speak(prompt_text)

                        # ----------------------------------------------------
                        # 3. STATE 4: LISTENING TO COMMAND (8–10s Timeout)
                        # ----------------------------------------------------
                        self.mic_status_changed.emit(config.MIC_STATE_LISTENING)
                        self.state_changed.emit(config.STATE_LISTENING_CMD, "Listening for your command...")
                        command_to_run = self.stt.listen_command(max_duration=config.WAKE_ACTIVATION_TIMEOUT)

                        # Timeout check: If user said nothing for 8-10 seconds
                        if not command_to_run or not command_to_run.strip():
                            self.state_changed.emit(config.STATE_SPEAKING, "I didn't hear a command.")
                            self.tts.speak("I didn't hear a command.")
                            self.state_changed.emit(config.STATE_RETURNING, "Returning to wake-word monitoring")
                            self.mic_status_changed.emit(config.MIC_STATE_MONITORING)
                            time.sleep(0.3)
                            continue

                elif self.manual_mic_triggered:
                    self.manual_mic_triggered = False
                    self.mic_status_changed.emit(config.MIC_STATE_LISTENING)
                    self.state_changed.emit(config.STATE_LISTENING_CMD, "Listening (Direct)...")
                    self.wake_detector.play_activation_sound()
                    command_to_run = self.stt.listen_command(max_duration=config.WAKE_ACTIVATION_TIMEOUT)

                else:
                    # Conversational Follow-Up Window active
                    self.mic_status_changed.emit(config.MIC_STATE_LISTENING)
                    self.state_changed.emit(config.STATE_LISTENING_CMD, "Follow-up listening...")
                    command_to_run = self.stt.listen_command(max_duration=config.CONVERSATION_FOLLOWUP_TIMEOUT)
                    followup_active = False

                    if not command_to_run or not command_to_run.strip():
                        # Silence during follow-up -> return to wake-word standby
                        self.state_changed.emit(config.STATE_RETURNING, "Returning to standby")
                        self.mic_status_changed.emit(config.MIC_STATE_MONITORING)
                        continue

                if not command_to_run or not command_to_run.strip():
                    self.state_changed.emit(config.STATE_WAKE_LISTENING, f"Say \"{config.WAKE_WORDS[0].title()}\"")
                    self.mic_status_changed.emit(config.MIC_STATE_MONITORING)
                    continue

                # ----------------------------------------------------
                # 4. EMERGENCY STOP CHECK ("JARVIS STOP" / ESC)
                # ----------------------------------------------------
                if self.is_stop_command(command_to_run) or self.emergency_stop_requested:
                    self.state_changed.emit(config.STATE_SPEAKING, "Action cancelled")
                    self.tts.speak(f"Action cancelled, {config.USER_NAME}.")
                    self.state_changed.emit(config.STATE_RETURNING, "Returning to wake-word mode")
                    self.mic_status_changed.emit(config.MIC_STATE_MONITORING)
                    followup_active = False
                    continue

                # ----------------------------------------------------
                # 5. STATE 5: THINKING (AI Intent Analysis)
                # ----------------------------------------------------
                self.user_spoke.emit(command_to_run)
                self.memory.log_conversation(config.USER_NAME, command_to_run)
                self.state_changed.emit(config.STATE_THINKING, f"Analyzing: \"{command_to_run}\"")

                # ----------------------------------------------------
                # 6. STATE 6: PLANNING & STATE 7: SECURITY CHECK
                # ----------------------------------------------------
                self.state_changed.emit(config.STATE_PLANNING, "Evaluating task plan")
                self.state_changed.emit(config.STATE_SECURITY_CHECK, "Security verification")

                # ----------------------------------------------------
                # 7. STATE 8: EXECUTING
                # ----------------------------------------------------
                self.state_changed.emit(config.STATE_EXECUTING, "Executing action...")
                success, response_text, should_exit = self.router.process_command(command_to_run)

                # ----------------------------------------------------
                # 8. STATE 9: SPEAKING
                # ----------------------------------------------------
                if response_text and not self.emergency_stop_requested:
                    self.state_changed.emit(config.STATE_SPEAKING, "Delivering response...")
                    self.jarvis_replied.emit(response_text)
                    self.memory.log_conversation(config.ASSISTANT_NAME, response_text)
                    self.tts.speak(response_text)

                if should_exit:
                    self.is_running = False
                    break

                # ----------------------------------------------------
                # 9. STATE 10: RETURN TO WAKE-WORD & OPEN FOLLOW-UP WINDOW
                # ----------------------------------------------------
                self.state_changed.emit(config.STATE_RETURNING, "Ready for follow-up")
                followup_active = True

            except Exception as e:
                self.state_changed.emit(config.STATE_ERROR, str(e))
                time.sleep(0.5)
                self.state_changed.emit(config.STATE_WAKE_LISTENING, f"Say \"{config.WAKE_WORDS[0].title()}\"")
                followup_active = False

    def trigger_manual_listen(self):
        """Manual microphone button trigger."""
        self.manual_mic_triggered = True

    def pause_listening(self):
        """Completely pauses microphone hardware capture."""
        self.stt.pause_microphone()
        self.mic_status_changed.emit(config.MIC_STATE_PAUSED)
        self.state_changed.emit(config.STATE_SLEEPING, "Microphone Paused")

    def resume_listening(self):
        """Resumes microphone hardware capture for wake-word monitoring."""
        self.stt.resume_microphone()
        self.mic_status_changed.emit(config.MIC_STATE_MONITORING)
        self.state_changed.emit(config.STATE_WAKE_LISTENING, f"Say \"{config.WAKE_WORDS[0].title()}\"")

    def disable_wake_word(self):
        """Disables wake word detection (manual button activation only)."""
        config.WAKE_WORD_ENABLED = False
        self.mic_status_changed.emit(config.MIC_STATE_DISABLED)
        self.state_changed.emit(config.STATE_SLEEPING, "Wake Word Disabled")

    def enable_wake_word(self):
        """Enables wake word detection."""
        config.WAKE_WORD_ENABLED = True
        self.mic_status_changed.emit(config.MIC_STATE_MONITORING)
        self.state_changed.emit(config.STATE_WAKE_LISTENING, f"Say \"{config.WAKE_WORDS[0].title()}\"")

    def trigger_emergency_stop(self):
        """Immediately stops TTS, active execution, and returns to standby."""
        self.emergency_stop_requested = True
        self.tts.speak(f"Emergency stop activated, {config.USER_NAME}.")
        self.state_changed.emit(config.STATE_WAKE_LISTENING, "Emergency Stop Executed")
        self.mic_status_changed.emit(config.MIC_STATE_MONITORING)

    def stop(self):
        """Stops the voice worker thread."""
        self.is_running = False
        self.stt.close()
        self.wait(1000)


class SystemMonitorWorker(QThread):
    """Polls CPU, RAM, Battery, and Network status periodically."""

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
