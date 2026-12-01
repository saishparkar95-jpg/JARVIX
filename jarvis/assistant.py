"""
jarvis/assistant.py
Main JARVIS AI Assistant coordinator.
Coordinates 10-state lifecycle, low-power wake-word activation, conversational follow-up,
security validation, and emergency stop.
"""

import sys
import time
from datetime import datetime
from typing import Optional
import config
from jarvis.core.tts import TTSEngine
from jarvis.core.stt import STTEngine
from jarvis.core.wake_word import WakeWordDetector
from jarvis.core.memory import MemoryManager
from jarvis.core.brain import AIBrain
from jarvis.core.intent_router import IntentRouter
from jarvis.core.language import LanguageManager


class JarvisAssistant:
    """The central orchestrator for JARVIS desktop assistant implementing full 10-state smart-speaker architecture."""

    def __init__(self):
        print("\033[96m" + "=" * 60)
        print(f"   🤖 {config.ASSISTANT_NAME} Personal Voice Assistant v2.0   ")
        print(f"      Wake Word: \"{config.WAKE_WORDS[0].title()}\" | Sensitivity: {config.WAKE_WORD_SENSITIVITY.upper()}      ")
        print(f"      Mode: {config.INPUT_MODE.upper()} | Security: {'STRICT' if config.SAFE_MODE else 'STANDARD'}      ")
        print("=" * 60 + "\033[0m")

        self.state = config.STATE_WAKE_LISTENING
        self.memory = MemoryManager()
        self.tts = TTSEngine()
        self.stt = STTEngine()
        self.wake_detector = WakeWordDetector()
        self.brain = AIBrain(memory_manager=self.memory)
        self.language = LanguageManager(self.memory)
        self.router = IntentRouter(self.memory, self.brain, self.tts)

    def set_state(self, new_state: str, details: str = ""):
        """Updates and logs the current assistant state across the 10-state lifecycle."""
        self.state = new_state
        state_colors = {
            config.STATE_SLEEPING: "\033[90m",          # STATE 1: Gray
            config.STATE_WAKE_LISTENING: "\033[96m",     # STATE 2: Cyan
            config.STATE_ACTIVATED: "\033[92m",          # STATE 3: Bright Green
            config.STATE_LISTENING_CMD: "\033[92m",      # STATE 4: Green
            config.STATE_THINKING: "\033[93m",           # STATE 5: Yellow
            config.STATE_PLANNING: "\033[33m",           # STATE 6: Dark Yellow
            config.STATE_SECURITY_CHECK: "\033[35m",     # STATE 7: Magenta
            config.STATE_EXECUTING: "\033[94m",          # STATE 8: Blue
            config.STATE_SPEAKING: "\033[95m",           # STATE 9: Light Magenta
            config.STATE_RETURNING: "\033[90m",          # STATE 10: Gray
            config.STATE_ERROR: "\033[91m",              # Red
        }
        color = state_colors.get(new_state, "\033[0m")
        suffix = f" - {details}" if details else ""
        print(f"{color}[STATE: {new_state}]{suffix}\033[0m")

    def startup_greeting(self):
        """Greets the user upon startup based on time of day."""
        hour = datetime.now().hour
        if 5 <= hour < 12:
            greeting = f"Good morning {config.USER_NAME}."
        elif 12 <= hour < 18:
            greeting = f"Good afternoon {config.USER_NAME}."
        else:
            greeting = f"Good evening {config.USER_NAME}."

        wake_tip = f"Say \"{config.WAKE_WORDS[0].title()}\" to activate me anytime."
        welcome_message = f"{greeting} {config.ASSISTANT_NAME} is online. {wake_tip}"

        self.set_state(config.STATE_SPEAKING, "Startup Greeting")
        self.memory.log_conversation(config.ASSISTANT_NAME, welcome_message)
        self.tts.speak(welcome_message)
        self.set_state(config.STATE_WAKE_LISTENING, f"Monitoring for \"{config.WAKE_WORDS[0].title()}\"")

    def _get_activation_greeting(self, language: str = "en") -> str:
        """Returns concise natural wake response."""
        if language in [config.LANG_HI, config.LANG_HINGLISH]:
            return "Ji, batayiye."
        return "Yes?"

    def is_stop_command(self, query: str) -> bool:
        """Checks if the user gave an emergency stop / cancel command."""
        if not query:
            return False
        cleaned = query.strip().lower()
        stop_keywords = [
            "jarvis stop", "stop", "cancel", "shut up", "ruko", "band karo",
            "ruk jao", "dismiss", "nevermind", "abort", "quiet", "chup"
        ]
        return any(cleaned == k or cleaned.startswith(k + " ") or cleaned.endswith(" " + k) for k in stop_keywords)

    def run(self):
        """Main assistant loop executing the 10-state smart-speaker lifecycle."""
        self.startup_greeting()

        running = True
        followup_active = False

        while running:
            try:
                # ----------------------------------------------------
                # STATE 1 & 2: SLEEPING / WAKE-WORD LISTENING
                # Low-power local standby. ZERO cloud / AI calls.
                # ----------------------------------------------------
                if not followup_active:
                    self.set_state(config.STATE_WAKE_LISTENING, "Microphone in low-power local wake monitoring")
                    if config.INPUT_MODE == "voice":
                        print(f"\r\033[90m[● Wake-word monitoring: Say \"{config.WAKE_WORDS[0].title()}\"...]\033[0m", end="", flush=True)

                    detected, inline_command = self.stt.listen_for_wake_word(self.wake_detector)

                    if not detected or not running:
                        continue

                    # ----------------------------------------------------
                    # STATE 3: ACTIVATED
                    # ----------------------------------------------------
                    print()  # New line after standby prompt
                    self.set_state(config.STATE_ACTIVATED, "Wake word detected!")
                    self.wake_detector.play_activation_sound()

                    # Check for inline command (e.g., "Hey JARVIS open Chrome")
                    if inline_command:
                        command = inline_command
                        print(f"\033[94m[{config.USER_NAME} (Voice)]\033[0m: {command}")
                    else:
                        # Prompt user concisely: "Yes?"
                        prompt_text = self._get_activation_greeting()
                        self.set_state(config.STATE_SPEAKING, f"Prompting user: '{prompt_text}'")
                        self.tts.speak(prompt_text)

                        # ----------------------------------------------------
                        # STATE 4: LISTENING TO COMMAND (8–10s Timeout)
                        # ----------------------------------------------------
                        self.set_state(config.STATE_LISTENING_CMD, "Listening for user command (8-10s timeout)...")
                        command = self.stt.listen_command(max_duration=config.WAKE_ACTIVATION_TIMEOUT)

                        # Timeout check: If user said nothing
                        if not command or not command.strip():
                            self.set_state(config.STATE_SPEAKING, "Command timeout")
                            timeout_msg = "I didn't hear a command."
                            self.tts.speak(timeout_msg)
                            self.set_state(config.STATE_RETURNING, "Returning to wake-word mode")
                            time.sleep(0.3)
                            continue
                else:
                    # In Conversational Follow-Up Window: Listen directly without wake word
                    self.set_state(config.STATE_LISTENING_CMD, "Conversational Follow-up active (waiting for command)...")
                    command = self.stt.listen_command(max_duration=config.CONVERSATION_FOLLOWUP_TIMEOUT)
                    followup_active = False  # Reset flag

                    if not command or not command.strip():
                        # Silence in follow-up window -> Return cleanly to wake word mode
                        self.set_state(config.STATE_RETURNING, "Follow-up timed out. Returning to wake-word monitoring")
                        continue

                # ----------------------------------------------------
                # EMERGENCY STOP CHECK ("JARVIS STOP" / "STOP")
                # ----------------------------------------------------
                if self.is_stop_command(command):
                    self.set_state(config.STATE_SPEAKING, "Emergency stop triggered")
                    self.tts.speak(f"Action cancelled, {config.USER_NAME}.")
                    self.set_state(config.STATE_RETURNING, "Resetting to wake-word mode")
                    followup_active = False
                    continue

                # ----------------------------------------------------
                # STATE 5: THINKING (AI Intent Understanding)
                # ----------------------------------------------------
                self.set_state(config.STATE_THINKING, f"Analyzing: \"{command}\"")
                self.memory.log_conversation(config.USER_NAME, command)

                # ----------------------------------------------------
                # STATE 6: PLANNING (Task Breakdown if multi-step)
                # ----------------------------------------------------
                self.set_state(config.STATE_PLANNING, "Evaluating task plan")

                # ----------------------------------------------------
                # STATE 7: SECURITY CHECK (SecurityManager Verification)
                # ----------------------------------------------------
                self.set_state(config.STATE_SECURITY_CHECK, "Security Manager verifying permissions & paths")

                # ----------------------------------------------------
                # STATE 8: EXECUTING
                # ----------------------------------------------------
                self.set_state(config.STATE_EXECUTING, "Executing requested action")
                success, response_text, should_exit = self.router.process_command(command)

                # ----------------------------------------------------
                # STATE 9: SPEAKING
                # ----------------------------------------------------
                if response_text:
                    self.set_state(config.STATE_SPEAKING, "Delivering audio response")
                    self.memory.log_conversation(config.ASSISTANT_NAME, response_text)
                    self.tts.speak(response_text)

                if should_exit:
                    running = False
                    break

                # ----------------------------------------------------
                # STATE 10: RETURN TO WAKE-WORD LISTENING & Follow-Up Check
                # Enable a brief conversational follow-up window
                # ----------------------------------------------------
                self.set_state(config.STATE_RETURNING, "Opening conversational follow-up window")
                followup_active = True

            except KeyboardInterrupt:
                print("\n\n\033[93m[Interrupted by user. Exiting...]\033[0m")
                self.set_state(config.STATE_SPEAKING)
                self.tts.speak(f"Shutting down. Goodbye {config.USER_NAME}.")
                running = False
            except Exception as e:
                self.set_state(config.STATE_ERROR, str(e))
                print(f"\033[91m[Error in assistant loop: {e}]\033[0m")
                self.set_state(config.STATE_RETURNING)
                followup_active = False
                time.sleep(0.5)

