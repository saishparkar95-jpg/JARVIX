"""
jarvis/core/stt.py
Speech-to-Text adapter backed by AudioService and xAI VoiceService.
Guarantees single-stream microphone access, privacy pause/mute controls,
and seamless xAI wss://api.x.ai/v1/stt + local fallback transcription.
"""

import time
from typing import Callable, Optional, Tuple
import config
from jarvis.services.audio_service import AudioService
from jarvis.services.voice_service import VoiceService


class STTEngine:
    """Microphone capture and speech recognition engine delegating to VoiceService."""

    def __init__(self, voice_service: Optional[VoiceService] = None):
        self.voice_service = voice_service or VoiceService()
        self.audio: AudioService = self.voice_service.audio
        self.is_active = True
        self.is_paused = config.MICROPHONE_PAUSED
        self.microphone_available = self.audio.is_microphone_available()
        if self.microphone_available and not self.is_paused and config.INPUT_MODE != "text":
            self.audio.calibrate_noise_floor()

    @property
    def ambient_energy(self) -> float:
        return self.audio.ambient_rms

    @property
    def speech_threshold(self) -> float:
        return self.audio.speech_threshold

    def pause_microphone(self):
        """Completely halts hardware audio stream capture."""
        self.is_paused = True
        self.audio.set_muted(True)

    def resume_microphone(self):
        """Resumes hardware audio stream and recalibrates noise floor."""
        self.is_paused = False
        self.audio.set_muted(False)
        if self.microphone_available:
            self.audio.calibrate_noise_floor()

    def is_microphone_paused(self) -> bool:
        return self.is_paused or self.audio.is_muted()

    def listen_continuous(
        self,
        max_duration: float = 9,
        silence_limit: float = 0.65,
        silence_threshold: Optional[float] = None,
        on_partial: Optional[Callable[[str], None]] = None,
        use_local_only: bool = False,
        **kwargs,
    ) -> str:
        """Captures an utterance and returns transcribed text."""
        if config.INPUT_MODE == "text":
            return self._listen_text()

        if self.is_microphone_paused() or not self.is_active:
            time.sleep(0.1)
            return ""

        wav_bytes = self.audio.capture_utterance(
            max_duration=max_duration,
            silence_limit=silence_limit,
            threshold=silence_threshold,
        )
        if not wav_bytes:
            return ""

        if use_local_only:
            text, _ = self.voice_service._fallback_stt(wav_bytes, self.voice_service.language)
            return text

        text, _ = self.voice_service.transcribe_wav(wav_bytes, on_partial=on_partial)
        return text

    def listen_for_wake_word(self, wake_detector=None) -> Tuple[bool, Optional[str]]:
        """Listens locally for wake words without streaming standby audio to cloud APIs."""
        if self.is_microphone_paused() or not config.WAKE_WORD_ENABLED:
            time.sleep(0.2)
            return False, None

        text = self.listen_continuous(max_duration=6, use_local_only=True)
        if not text:
            return False, None

        if wake_detector:
            return wake_detector.check_wake_word(text)
        return True, text

    def listen_command(
        self,
        max_duration: Optional[int] = None,
        on_partial: Optional[Callable[[str], None]] = None,
    ) -> str:
        """Listens for a user command after activation."""
        timeout = max_duration if max_duration is not None else config.WAKE_ACTIVATION_TIMEOUT
        return self.listen_continuous(max_duration=timeout, silence_limit=0.65, on_partial=on_partial)

    def _listen_text(self) -> str:
        try:
            query = input(f"\n\033[94m[{config.USER_NAME} (Text)]\033[0m: ")
            return query.strip()
        except (KeyboardInterrupt, EOFError):
            return "exit"

    def close(self):
        self.is_active = False
        self.audio.release_microphone()
