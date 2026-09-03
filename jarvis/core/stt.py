"""
jarvis/core/stt.py
Adaptive real-time Speech-to-Text engine with auto-calibrated noise floor,
strict privacy controls, and timeout enforcement.
"""

import io
import time
import wave
import collections
from typing import Tuple, Optional
import numpy as np
import speech_recognition as sr
import config

try:
    import sounddevice as sd
    HAS_SOUNDDEVICE = True
except ImportError:
    HAS_SOUNDDEVICE = False


class STTEngine:
    """Continuous stream audio capture and speech recognition engine with adaptive noise floor and privacy guards."""

    def __init__(self):
        self.recognizer = sr.Recognizer()
        self.recognizer.dynamic_energy_threshold = True
        self.sample_rate = 16000
        self.chunk_duration = 0.05
        self.chunk_samples = int(self.sample_rate * self.chunk_duration)

        self.pre_buffer = collections.deque(maxlen=10)
        self.stream = None
        self.is_active = True
        self.is_paused = config.MICROPHONE_PAUSED
        self.ambient_energy = 0.005
        self.speech_threshold = 0.012

        self.microphone_available = self._check_microphone()
        if self.microphone_available and HAS_SOUNDDEVICE and not self.is_paused:
            self._start_stream()
            self._calibrate_ambient_noise()

    def _check_microphone(self) -> bool:
        """Verifies if microphone hardware is accessible."""
        if HAS_SOUNDDEVICE:
            try:
                devices = sd.query_devices()
                input_devs = [d for d in devices if d.get('max_input_channels', 0) > 0]
                if input_devs:
                    return True
            except Exception:
                pass
        return False

    def _start_stream(self):
        """Starts a persistent low-latency audio input stream."""
        if self.is_paused or not HAS_SOUNDDEVICE:
            return
        try:
            if self.stream is not None:
                try:
                    self.stream.stop()
                    self.stream.close()
                except Exception:
                    pass
            self.stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=1,
                dtype='float32',
                blocksize=self.chunk_samples
            )
            self.stream.start()
        except Exception as e:
            print(f"[\033[93mStream notice\033[0m]: {e}")
            self.stream = None

    def pause_microphone(self):
        """
        Completely halts hardware audio stream capture.
        Guarantees zero microphone recording while paused.
        """
        self.is_paused = True
        config.MICROPHONE_PAUSED = True
        if self.stream:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None
        print("\033[93m[Microphone Hardware PAUSED - Audio Capture Stopped]\033[0m")

    def resume_microphone(self):
        """Resumes hardware audio stream and recalibrates noise floor."""
        self.is_paused = False
        config.MICROPHONE_PAUSED = False
        if self.microphone_available and HAS_SOUNDDEVICE:
            self._start_stream()
            self._calibrate_ambient_noise()
        print("\033[92m[Microphone Hardware RESUMED - Wake-word Monitoring Active]\033[0m")

    def is_microphone_paused(self) -> bool:
        """Returns True if the microphone is paused."""
        return self.is_paused

    def _calibrate_ambient_noise(self):
        """Measures ambient room sound for 0.4s to set adaptive sensitivity."""
        if not self.stream or self.is_paused:
            return
        energies = []
        for _ in range(8):
            try:
                chunk, _ = self.stream.read(self.chunk_samples)
                audio_data = chunk[:, 0]
                energies.append(float(np.sqrt(np.mean(audio_data**2))))
            except Exception:
                pass
        if energies:
            self.ambient_energy = max(0.002, float(np.mean(energies)))
            # Adaptive threshold based on wake sensitivity
            multiplier = 2.2
            if config.WAKE_WORD_SENSITIVITY == "low":
                multiplier = 2.8
            elif config.WAKE_WORD_SENSITIVITY == "high":
                multiplier = 1.6
            self.speech_threshold = max(0.010, min(0.045, self.ambient_energy * multiplier))
            print(f"\033[90m[Microphone Calibrated: Ambient={self.ambient_energy:.4f}, Threshold={self.speech_threshold:.4f}, Sensitivity={config.WAKE_WORD_SENSITIVITY.upper()}]\033[0m")

    def listen_continuous(self, max_duration=9, silence_limit=0.6, silence_threshold: Optional[float] = None, **kwargs) -> str:
        """
        Continuously reads the live audio stream with adaptive noise detection.
        Triggers automatically when voice is spoken.
        """
        if config.INPUT_MODE == "text":
            return self._listen_text()

        if self.is_paused or not self.stream:
            time.sleep(0.1)
            return ""

        frames = []
        started_speaking = False
        silence_time = 0.0
        start_time = time.time()
        effective_threshold = silence_threshold if silence_threshold is not None else self.speech_threshold

        if not self.stream.active:
            try:
                self.stream.start()
            except Exception:
                self._start_stream()
                if not self.stream:
                    return ""

        while self.is_active and not self.is_paused:
            try:
                chunk, overflow = self.stream.read(self.chunk_samples)
                audio_data = chunk[:, 0]
                energy = float(np.sqrt(np.mean(audio_data**2)))

                if not started_speaking:
                    self.pre_buffer.append(audio_data)

                    # Speech detected
                    if energy > effective_threshold:
                        started_speaking = True
                        frames.extend(list(self.pre_buffer))
                        frames.append(audio_data)
                        silence_time = 0.0
                        start_time = time.time()
                    else:
                        # If max_duration has elapsed without any speech starting, exit
                        if (time.time() - start_time) >= max_duration:
                            return ""
                else:
                    frames.append(audio_data)
                    # Use lower threshold to detect pause / silence
                    if energy < (effective_threshold * 0.75):
                        silence_time += self.chunk_duration
                        if silence_time >= silence_limit:
                            break
                    else:
                        silence_time = 0.0

                    if (time.time() - start_time) >= max_duration:
                        break

            except Exception:
                time.sleep(0.05)

        if not started_speaking or not frames:
            return ""

        # Convert to WAV
        full_audio = np.concatenate(frames)
        int_audio = (full_audio * 32767).astype(np.int16)

        wav_io = io.BytesIO()
        with wave.open(wav_io, 'wb') as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(self.sample_rate)
            wf.writeframes(int_audio.tobytes())

        wav_io.seek(0)
        return self._transcribe(wav_io.read())

    def listen_for_wake_word(self, wake_detector=None) -> Tuple[bool, Optional[str]]:
        """Listens locally for wake words (compatible with CLI assistant & background workers)."""
        if self.is_paused or not config.WAKE_WORD_ENABLED:
            time.sleep(0.2)
            return False, None

        text = self.listen_continuous(max_duration=6)
        if not text:
            return False, None

        if wake_detector:
            return wake_detector.check_wake_word(text)
        return True, text

    def listen_command(self, max_duration: Optional[int] = None) -> str:
        """
        Listens for a user command after wake word activation.
        Enforces 8-10s timeout window (default config.WAKE_ACTIVATION_TIMEOUT).
        """
        timeout = max_duration if max_duration is not None else config.WAKE_ACTIVATION_TIMEOUT
        return self.listen_continuous(max_duration=timeout, silence_limit=0.65)

    def _transcribe(self, wav_bytes: bytes) -> str:
        """Transcribes audio using Speech Recognition with Indian accent & Hindi support."""
        if not wav_bytes:
            return ""
        try:
            with sr.AudioFile(io.BytesIO(wav_bytes)) as source:
                audio = self.recognizer.record(source)

            # Try en-IN first
            try:
                text = self.recognizer.recognize_google(audio, language="en-IN")
                return text.strip()
            except sr.UnknownValueError:
                # Fallback to hi-IN
                try:
                    text = self.recognizer.recognize_google(audio, language="hi-IN")
                    return text.strip()
                except Exception:
                    return ""

        except Exception:
            return ""

    def _listen_text(self) -> str:
        """Console input fallback."""
        try:
            query = input(f"\n\033[94m[{config.USER_NAME} (Text)]\033[0m: ")
            return query.strip()
        except (KeyboardInterrupt, EOFError):
            return "exit"

    def close(self):
        """Closes audio stream cleanly."""
        self.is_active = False
        if self.stream:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass

