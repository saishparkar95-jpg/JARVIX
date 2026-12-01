"""
jarvis/services/audio_service.py
Dedicated low-latency Audio Processing Service for JARVIS.
Manages single-instance microphone capture, input device selection,
interruptible audio playback, last-response replay, and real-time waveform telemetry.
"""

import io
import collections
import threading
import time
import wave
from typing import Callable, Dict, List, Optional, Tuple
import numpy as np

import config
from jarvis.core.error_handler import logger
from jarvis.core.permission_manager import PermissionManager, PERMISSION_MICROPHONE

try:
    import sounddevice as sd
    HAS_SOUNDDEVICE = True
except ImportError:
    sd = None
    HAS_SOUNDDEVICE = False


class AudioService:
    """Manages microphone capture, audio playback, and live waveform telemetry."""

    def __init__(self, sample_rate: int = 16000):
        self.sample_rate = sample_rate
        self.chunk_duration = 0.05  # 50 ms frames
        self.chunk_samples = int(self.sample_rate * self.chunk_duration)

        self._input_lock = threading.Lock()
        self._stream_io_lock = threading.Lock()
        self._playback_lock = threading.Lock()
        self._input_stream = None
        self._active_device_id: Optional[int] = config.VOICE_INPUT_DEVICE
        self._is_muted: bool = config.MICROPHONE_PAUSED
        self._is_listening: bool = False
        self._is_playing: bool = False
        self._stop_playback_flag = threading.Event()
        self._stop_capture_flag = threading.Event()

        # Ambient calibration
        self.ambient_rms: float = 0.005
        self.speech_threshold: float = 0.012

        # Replay buffer (PCM16 int16 numpy array + sample rate)
        self._last_audio: Optional[Tuple[np.ndarray, int]] = None

        # Telemetry subscribers: callback(rms_level: float, waveform_samples: list[float], source: str)
        self._level_callbacks: List[Callable[[float, List[float], str], None]] = []

    def add_level_callback(self, cb: Callable[[float, List[float], str], None]) -> None:
        if cb not in self._level_callbacks:
            self._level_callbacks.append(cb)

    def _emit_level(self, samples: np.ndarray, source: str) -> None:
        if not self._level_callbacks or samples is None or len(samples) == 0:
            return
        try:
            flat = samples.astype(np.float32)
            if flat.ndim > 1:
                flat = flat[:, 0]
            rms = float(np.sqrt(np.mean(flat ** 2)))
            # Normalize to 0.0..1.0 visually responsive range
            norm_rms = min(1.0, rms * 8.0)

            # Downsample to 32 points for crisp horizontal HUD waveform
            target_len = 32
            if len(flat) >= target_len:
                step = len(flat) // target_len
                trimmed = flat[: step * target_len].reshape(target_len, step)
                wave_pts = np.clip(np.mean(trimmed, axis=1) * 4.5, -1.0, 1.0).tolist()
            else:
                wave_pts = np.clip(flat * 4.5, -1.0, 1.0).tolist()

            for cb in list(self._level_callbacks):
                cb(norm_rms, wave_pts, source)
        except Exception:
            pass

    # =========================================================================
    # Device Management & Permissions
    # =========================================================================
    @staticmethod
    def list_input_devices() -> List[Dict[str, object]]:
        """Enumerates available audio input devices."""
        if not HAS_SOUNDDEVICE:
            return []
        devices = []
        try:
            for idx, dev in enumerate(sd.query_devices()):
                if dev.get("max_input_channels", 0) > 0:
                    devices.append({
                        "id": idx,
                        "name": dev.get("name", f"Microphone {idx}"),
                        "sample_rate": int(dev.get("default_samplerate", 16000)),
                    })
        except Exception as e:
            logger.warning(f"Unable to enumerate audio input devices: {e}")
        return devices

    def is_microphone_available(self) -> bool:
        return len(self.list_input_devices()) > 0

    def set_input_device(self, device_id: Optional[int]) -> None:
        """Switches active microphone device safely without duplicating streams."""
        self._active_device_id = device_id
        config.VOICE_INPUT_DEVICE = device_id
        if self._input_stream is not None:
            self.release_microphone()

    def set_muted(self, muted: bool) -> None:
        """Mutes or unmutes microphone and releases hardware stream when muted."""
        self._is_muted = bool(muted)
        config.MICROPHONE_PAUSED = self._is_muted
        if self._is_muted:
            self._stop_capture_flag.set()
            self.release_microphone()
        else:
            self._stop_capture_flag.clear()

    def request_stop_capture(self) -> None:
        """Signals any active capture_utterance loop to exit promptly."""
        self._stop_capture_flag.set()

    def is_muted(self) -> bool:
        return self._is_muted

    # =========================================================================
    # Single-Stream Microphone Capture
    # =========================================================================
    def ensure_input_stream(self) -> bool:
        """Opens the single managed microphone InputStream if permitted and unmuted."""
        if not HAS_SOUNDDEVICE:
            return False
        if self._is_muted:
            return False
        if not PermissionManager.is_allowed(PERMISSION_MICROPHONE):
            return False

        with self._input_lock:
            if self._input_stream is not None and self._input_stream.active:
                return True
            self._close_stream_unlocked()
            try:
                self._input_stream = sd.InputStream(
                    samplerate=self.sample_rate,
                    channels=1,
                    dtype="float32",
                    blocksize=self.chunk_samples,
                    device=self._active_device_id,
                )
                self._input_stream.start()
                self._is_listening = True
                return True
            except Exception as e:
                logger.warning(f"Could not start microphone input stream: {e}")
                self._input_stream = None
                self._is_listening = False
                return False

    def _close_stream_unlocked(self) -> None:
        with self._stream_io_lock:
            if self._input_stream is not None:
                try:
                    self._input_stream.stop()
                    self._input_stream.close()
                except Exception:
                    pass
                self._input_stream = None
        self._is_listening = False

    def release_microphone(self) -> None:
        """Releases microphone hardware resources immediately."""
        self._stop_capture_flag.set()
        with self._input_lock:
            self._close_stream_unlocked()

    def calibrate_noise_floor(self) -> None:
        """Samples 0.35s of ambient room audio to adapt voice activity threshold."""
        if not self.ensure_input_stream():
            return
        energies = []
        for _ in range(7):
            try:
                with self._stream_io_lock:
                    if not self._input_stream:
                        break
                    chunk, _ = self._input_stream.read(self.chunk_samples)
                energies.append(float(np.sqrt(np.mean(chunk[:, 0] ** 2))))
            except Exception:
                break
        if energies:
            self.ambient_rms = max(0.002, float(np.mean(energies)))
            mult = 2.2
            if config.WAKE_WORD_SENSITIVITY == "low":
                mult = 2.8
            elif config.WAKE_WORD_SENSITIVITY == "high":
                mult = 1.6
            self.speech_threshold = max(0.009, min(0.045, self.ambient_rms * mult))

    def read_chunk(self) -> Optional[np.ndarray]:
        """Reads a single float32 mono chunk from the active stream."""
        if self._stop_capture_flag.is_set() or not self.ensure_input_stream():
            return None
        try:
            with self._stream_io_lock:
                if not self._input_stream or self._stop_capture_flag.is_set():
                    return None
                chunk, _ = self._input_stream.read(self.chunk_samples)
            audio = chunk[:, 0]
            self._emit_level(audio, "input")
            return audio
        except Exception:
            self.release_microphone()
            return None

    def capture_utterance(
        self,
        max_duration: float = 9.0,
        silence_limit: float = 0.65,
        threshold: Optional[float] = None,
        stop_event: Optional[threading.Event] = None,
    ) -> bytes:
        """
        Captures a spoken utterance using VAD energy boundaries and returns PCM16 WAV bytes.
        Returns b"" on silence/timeout/mute.
        """
        if not self.ensure_input_stream():
            time.sleep(0.1)
            return b""
        self._stop_capture_flag.clear()

        pre_buffer = collections.deque(maxlen=10)
        frames: List[np.ndarray] = []
        started = False
        silence_time = 0.0
        start_time = time.time()
        eff_thresh = threshold if threshold is not None else self.speech_threshold

        while not self._is_muted and not self._stop_capture_flag.is_set() and PermissionManager.is_allowed(PERMISSION_MICROPHONE):
            if stop_event and stop_event.is_set():
                break
            chunk = self.read_chunk()
            if chunk is None:
                break

            energy = float(np.sqrt(np.mean(chunk ** 2)))
            if not started:
                pre_buffer.append(chunk)
                if energy > eff_thresh:
                    started = True
                    frames.extend(list(pre_buffer))
                    frames.append(chunk)
                    silence_time = 0.0
                    start_time = time.time()
                elif (time.time() - start_time) >= max_duration:
                    return b""
            else:
                frames.append(chunk)
                if energy < (eff_thresh * 0.75):
                    silence_time += self.chunk_duration
                    if silence_time >= silence_limit:
                        break
                else:
                    silence_time = 0.0
                if (time.time() - start_time) >= max_duration:
                    break

        if not started or not frames:
            return b""

        full = np.concatenate(frames)
        pcm16 = np.clip(full * 32767.0, -32768, 32767).astype(np.int16)
        wav_io = io.BytesIO()
        with wave.open(wav_io, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(self.sample_rate)
            wf.writeframes(pcm16.tobytes())
        return wav_io.getvalue()

    # =========================================================================
    # Interruptible Audio Playback & Waveform Output
    # =========================================================================
    def play_pcm16(
        self,
        pcm_bytes: bytes,
        sample_rate: int = 24000,
        volume: Optional[float] = None,
        save_for_replay: bool = True,
    ) -> bool:
        """Plays raw signed 16-bit little-endian PCM bytes with live waveform updates and interruption."""
        if not HAS_SOUNDDEVICE or not pcm_bytes:
            return False

        samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        if len(samples) == 0:
            return False

        if save_for_replay:
            self._last_audio = (samples.copy(), sample_rate)

        vol = config.VOICE_VOLUME if volume is None else max(0.0, min(1.0, float(volume)))
        scaled = np.clip(samples * vol, -1.0, 1.0)

        with self._playback_lock:
            self._stop_playback_flag.clear()
            self._is_playing = True
            chunk_sz = max(256, int(sample_rate * 0.04))  # 40ms frames
            try:
                with sd.OutputStream(samplerate=sample_rate, channels=1, dtype="float32") as out:
                    idx = 0
                    total = len(scaled)
                    while idx < total and not self._stop_playback_flag.is_set():
                        block = scaled[idx : idx + chunk_sz]
                        out.write(block.reshape(-1, 1))
                        self._emit_level(block, "output")
                        idx += chunk_sz
                return not self._stop_playback_flag.is_set()
            except Exception as e:
                logger.warning(f"Audio playback error: {e}")
                return False
            finally:
                self._is_playing = False
                self._emit_level(np.zeros(32, dtype=np.float32), "idle")

    def play_wav_bytes(self, wav_bytes: bytes, volume: Optional[float] = None, save_for_replay: bool = True) -> bool:
        """Decodes WAV bytes and plays via play_pcm16."""
        try:
            with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
                sr_rate = wf.getframerate()
                pcm = wf.readframes(wf.getnframes())
                channels = wf.getnchannels()
                if channels > 1:
                    arr = np.frombuffer(pcm, dtype=np.int16).reshape(-1, channels).mean(axis=1).astype(np.int16)
                    pcm = arr.tobytes()
            return self.play_pcm16(pcm, sample_rate=sr_rate, volume=volume, save_for_replay=save_for_replay)
        except Exception as e:
            logger.warning(f"Failed to decode WAV audio: {e}")
            return False

    def stop_playback(self) -> None:
        """Immediately interrupts ongoing speech playback."""
        self._stop_playback_flag.set()
        if HAS_SOUNDDEVICE:
            try:
                sd.stop()
            except Exception:
                pass
        self._is_playing = False

    def is_playing(self) -> bool:
        return self._is_playing

    def has_replay_audio(self) -> bool:
        return self._last_audio is not None

    def replay_last(self, volume: Optional[float] = None) -> bool:
        """Replays the last spoken audio buffer."""
        if not self._last_audio:
            return False
        samples, sr_rate = self._last_audio
        pcm = np.clip(samples * 32767.0, -32768, 32767).astype(np.int16).tobytes()
        return self.play_pcm16(pcm, sample_rate=sr_rate, volume=volume, save_for_replay=False)

    def close(self) -> None:
        self.stop_playback()
        self.release_microphone()
