"""
jarvis/core/tts.py
Text-to-Speech adapter backed by xAI VoiceService (POST /v1/tts)
with neural edge-tts and Windows SAPI5 offline fallbacks.
"""

from typing import Optional
import config
from jarvis.services.voice_service import VoiceService


class TTSEngine:
    """Manages Text-to-Speech output, interruption, and replay via VoiceService."""

    def __init__(self, voice_service: Optional[VoiceService] = None):
        self.voice_service = voice_service or VoiceService()

    def set_gender(self, gender: str) -> str:
        """Dynamically switches between soft female ('eve') and male ('leo') voice."""
        gender = gender.lower().strip()
        if gender not in ("male", "female"):
            gender = "female"
        config.VOICE_GENDER = gender
        self.voice_service.configure(voice_id="eve" if gender == "female" else "leo")
        return f"Voice changed to {gender}."

    def speak(self, text: str, blocking: bool = True) -> bool:
        """Speaks text aloud through VoiceService."""
        if not text or not text.strip():
            return False
        print(f"\n\033[96m[{config.ASSISTANT_NAME}]\033[0m: {text}")
        return self.voice_service.speak(text, blocking=blocking)

    def stop(self) -> None:
        """Stops ongoing speech playback immediately."""
        self.voice_service.stop_speaking()

    def replay_last(self) -> bool:
        """Replays the last spoken response."""
        return self.voice_service.replay_last()
