"""
jarvis/core/wake_word.py
Local wake-word detector, sensitivity controller, and activation chime engine for JARVIS.
Privacy Guarantee: Processes audio locally with ZERO continuous cloud/AI calls in standby.
"""

import sys
import re
import math
from typing import Tuple, Optional, List
import config

try:
    import winsound
    HAS_WINSOUND = True
except ImportError:
    HAS_WINSOUND = False


class WakeWordDetector:
    """
    Dedicated local wake-word engine.
    Handles 'JARVIS' and 'Hey JARVIS' detection with false-activation protection,
    sensitivity scaling, inline command extraction, and activation sounds.
    """

    SENSITIVITY_THRESHOLDS = {
        "low": {"min_confidence": 0.85, "energy_multiplier": 2.8, "fuzzy_allow": False},
        "normal": {"min_confidence": 0.70, "energy_multiplier": 2.2, "fuzzy_allow": True},
        "high": {"min_confidence": 0.55, "energy_multiplier": 1.6, "fuzzy_allow": True},
    }

    # Common false positive triggers that sound vaguely like jarvis but must be rejected
    REJECT_PHRASES = [
        "service", "harvest", "artist", "travis", "garvis", "target", "market",
        "starbucks", "hardly", "parties", "charge us", "car is", "jar of", "bars"
    ]

    def __init__(self, wake_words: Optional[List[str]] = None, sensitivity: Optional[str] = None):
        raw_words = wake_words or config.WAKE_WORDS
        # Sort by length descending so "hey jarvis" is checked before "jarvis"
        self.wake_words = sorted([w.lower().strip() for w in raw_words], key=len, reverse=True)
        self.sensitivity = (sensitivity or config.WAKE_WORD_SENSITIVITY).lower()
        if self.sensitivity not in self.SENSITIVITY_THRESHOLDS:
            self.sensitivity = "normal"
        self.settings = self.SENSITIVITY_THRESHOLDS[self.sensitivity]

    def set_sensitivity(self, level: str):
        """Updates the wake-word detector sensitivity ('low', 'normal', 'high')."""
        level = level.lower().strip()
        if level in self.SENSITIVITY_THRESHOLDS:
            self.sensitivity = level
            self.settings = self.SENSITIVITY_THRESHOLDS[level]
            config.WAKE_WORD_SENSITIVITY = level

    def play_activation_sound(self):
        """Plays a pleasant, crisp ascending two-tone chime upon wake-word activation."""
        if not config.ACTIVATION_CHIME or not HAS_WINSOUND:
            return

        try:
            # Ascending dual-tone notification chime (Smart speaker style: 1050 Hz -> 1520 Hz)
            winsound.Beep(1050, 80)
            winsound.Beep(1520, 110)
        except Exception:
            pass

    def check_wake_word(self, query: str) -> Tuple[bool, Optional[str]]:
        """
        Checks if the input text contains a valid wake word ("JARVIS" or "Hey JARVIS").
        Enforces false activation protection against similar sounding words.

        Returns:
            (has_wake_word: bool, remaining_command: Optional[str])
            - "JARVIS" -> (True, None)
            - "Hey JARVIS" -> (True, None)
            - "JARVIS open Chrome" -> (True, "open Chrome")
            - "Hey JARVIS what is the time" -> (True, "what is the time")
            - "This is a service" -> (False, None)
            - "Open Chrome" -> (False, None)
        """
        if not query or not query.strip():
            return False, None

        cleaned = query.strip()

        # Reject obvious false triggers if only matching noise
        if self.sensitivity == "low":
            for reject in self.REJECT_PHRASES:
                if cleaned.lower() == reject or cleaned.lower().startswith(reject + " "):
                    return False, None

        # Check primary & alternative wake words (sorted longest first)
        for wake_word in self.wake_words:
            # 1. Exact match: "jarvis", "hey jarvis"
            if cleaned.lower() == wake_word:
                return True, None

            # 2. Wake word prefix with command: "jarvis open chrome", "hey jarvis find python project"
            pattern = rf"^\b{re.escape(wake_word)}\b[\s,:\.\?!]*(.*)"
            match = re.match(pattern, cleaned, re.IGNORECASE)
            if match:
                remaining = match.group(1).strip()
                # Clean punctuation from beginning of command
                remaining = re.sub(r"^[\s,:\.\?!]+", "", remaining)
                return True, remaining if remaining else None

            # 3. Wake word with leading conversational greeting: "hello jarvis open chrome"
            pattern_greeting = rf"^(?:hello|hi|hey|oye|ok|namaste)\s+\b{re.escape(wake_word)}\b[\s,:\.\?!]*(.*)"
            match_greeting = re.match(pattern_greeting, cleaned, re.IGNORECASE)
            if match_greeting:
                remaining = match_greeting.group(1).strip()
                remaining = re.sub(r"^[\s,:\.\?!]+", "", remaining)
                return True, remaining if remaining else None

            # 4. Wake word embedded in sentence: "could you jarvis open chrome"
            boundary_pattern = rf"\b{re.escape(wake_word)}\b"
            if re.search(boundary_pattern, cleaned, re.IGNORECASE):
                remainder = re.sub(boundary_pattern, "", cleaned, flags=re.IGNORECASE).strip()
                remainder = re.sub(r"^[\s,:\.\?!]+", "", remainder)
                return True, remainder if remainder else None

        # Hindi / Hinglish phonetic matches (e.g., "जार्विस", "zarvis")
        phonetic_variants = ["जार्विस", "जार्विस", "zarvis", "jarvish"]
        if self.settings.get("fuzzy_allow", True):
            for variant in phonetic_variants:
                if cleaned == variant:
                    return True, None
                if variant in cleaned:
                    remainder = cleaned.replace(variant, "").strip()
                    remainder = re.sub(r"^[\s,:\.\?!]+", "", remainder)
                    return True, remainder if remainder else None

        return False, None

    def is_wake_word(self, query: str) -> bool:
        """Returns True if query triggers the wake word."""
        detected, _ = self.check_wake_word(query)
        return detected
