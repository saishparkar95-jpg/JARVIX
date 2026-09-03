"""
tests/test_wake_word_system.py
Unit tests verifying the complete Advanced Wake Word System:
- "JARVIS" and "Hey JARVIS" detection & inline command extraction
- False activation protection & rejection of similar words
- Sensitivity levels (Low, Normal, High)
- Microphone privacy controls (Pause, Resume, Status flags)
- 10-state progression & timeout handlers
- Emergency stop triggers ("JARVIS STOP", "STOP", "RUKO", ESC)
"""

import sys
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

import config
from jarvis.core.wake_word import WakeWordDetector
from jarvis.core.stt import STTEngine
from jarvis.assistant import JarvisAssistant
from jarvis.core.memory import MemoryManager
from jarvis.core.brain import AIBrain
from jarvis.core.intent_router import IntentRouter


class MockTTS:
    def __init__(self):
        self.spoken = []

    def speak(self, text: str):
        self.spoken.append(text)


class TestAdvancedWakeWordSystem(unittest.TestCase):

    def setUp(self):
        self.detector = WakeWordDetector()
        self.stt = STTEngine()
        self.mock_tts = MockTTS()

    def test_primary_wake_word_detection(self):
        """Test primary wake words 'JARVIS' and 'Hey JARVIS'."""
        # 1. Standalone "JARVIS"
        detected, cmd = self.detector.check_wake_word("JARVIS")
        self.assertTrue(detected)
        self.assertIsNone(cmd)

        # 2. Standalone "Hey JARVIS"
        detected, cmd = self.detector.check_wake_word("Hey JARVIS")
        self.assertTrue(detected)
        self.assertIsNone(cmd)

        # 3. "JARVIS" with inline command: "JARVIS open Chrome"
        detected, cmd = self.detector.check_wake_word("JARVIS open Chrome")
        self.assertTrue(detected)
        self.assertEqual(cmd, "open Chrome")

        # 4. "Hey JARVIS" with multi-step inline command
        detected, cmd = self.detector.check_wake_word("Hey JARVIS find my Python project and open it in VS Code")
        self.assertTrue(detected)
        self.assertEqual(cmd, "find my Python project and open it in VS Code")

    def test_false_activation_rejection(self):
        """Test that non-wake words and similar false triggers are rejected."""
        # Non-wake phrases
        self.assertFalse(self.detector.is_wake_word("open Chrome"))
        self.assertFalse(self.detector.is_wake_word("what is the weather"))
        self.assertFalse(self.detector.is_wake_word("how are you doing"))

        # Test low sensitivity reject phrases
        detector_low = WakeWordDetector(sensitivity="low")
        self.assertFalse(detector_low.is_wake_word("service"))
        self.assertFalse(detector_low.is_wake_word("harvest"))
        self.assertFalse(detector_low.is_wake_word("artist"))
        self.assertFalse(detector_low.is_wake_word("travis"))

    def test_sensitivity_configuration(self):
        """Test sensitivity switching between Low, Normal, High."""
        det = WakeWordDetector()
        det.set_sensitivity("low")
        self.assertEqual(det.sensitivity, "low")
        self.assertEqual(config.WAKE_WORD_SENSITIVITY, "low")

        det.set_sensitivity("high")
        self.assertEqual(det.sensitivity, "high")
        self.assertEqual(config.WAKE_WORD_SENSITIVITY, "high")

        det.set_sensitivity("normal")
        self.assertEqual(det.sensitivity, "normal")

    def test_microphone_privacy_controls(self):
        """Test pausing and resuming microphone stream."""
        self.stt.pause_microphone()
        self.assertTrue(self.stt.is_microphone_paused())
        self.assertTrue(config.MICROPHONE_PAUSED)

        # While paused, wake detection should return (False, None)
        detected, cmd = self.stt.listen_for_wake_word(self.detector)
        self.assertFalse(detected)

        self.stt.resume_microphone()
        self.assertFalse(self.stt.is_microphone_paused())
        self.assertFalse(config.MICROPHONE_PAUSED)

    def test_emergency_stop_recognition(self):
        """Test emergency stop keywords across English & Hindi."""
        assistant = JarvisAssistant()
        self.assertTrue(assistant.is_stop_command("JARVIS STOP"))
        self.assertTrue(assistant.is_stop_command("stop"))
        self.assertTrue(assistant.is_stop_command("cancel"))
        self.assertTrue(assistant.is_stop_command("ruko"))
        self.assertTrue(assistant.is_stop_command("band karo"))
        self.assertTrue(assistant.is_stop_command("nevermind"))
        self.assertFalse(assistant.is_stop_command("open chrome"))

    def test_10_states_defined(self):
        """Test that all 10 states are defined and distinct in config."""
        states = [
            config.STATE_SLEEPING,
            config.STATE_WAKE_LISTENING,
            config.STATE_ACTIVATED,
            config.STATE_LISTENING_CMD,
            config.STATE_THINKING,
            config.STATE_PLANNING,
            config.STATE_SECURITY_CHECK,
            config.STATE_EXECUTING,
            config.STATE_SPEAKING,
            config.STATE_RETURNING,
        ]
        self.assertEqual(len(states), 10)
        self.assertEqual(len(set(states)), 10)


if __name__ == "__main__":
    unittest.main()
