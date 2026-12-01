"""
jarvis/services/voice_service.py
Independent Voice Service for JARVIS using xAI's official Voice APIs:
  A. Realtime Speech-to-Speech: wss://api.x.ai/v1/realtime?model=grok-voice-latest
  B. Streaming Speech-to-Text:  wss://api.x.ai/v1/stt
  C. Text-to-Speech:            POST https://api.x.ai/v1/tts
Includes clean offline/local fallbacks (SpeechRecognition + edge-tts / Windows SAPI5)
when offline or unconfigured, interruptible playback, replay, and language support
for English, Hindi, Marathi, and auto-detection.
"""

import asyncio
import base64
import ctypes
import io
import json
import os
import tempfile
import threading
import time
import urllib.parse
import wave
from typing import Callable, Dict, List, Optional, Tuple
import aiohttp
import httpx
import numpy as np
import speech_recognition as sr

import config
from jarvis.core.credential_manager import CredentialManager, KEY_VOICE_API
from jarvis.core.error_handler import ErrorHandler, logger, sanitize_message
from jarvis.core.permission_manager import PermissionManager, PERMISSION_MICROPHONE
from jarvis.services.audio_service import AudioService

try:
    import edge_tts
    HAS_EDGE_TTS = True
except ImportError:
    HAS_EDGE_TTS = False

try:
    import pyttsx3
    HAS_PYTTSX3 = True
except ImportError:
    HAS_PYTTSX3 = False


class VoiceService:
    """
    Modular Voice Service decoupling audio/speech APIs from UI & business logic.
    Can be upgraded or replaced independently of the main application.
    """

    def __init__(self, audio_service: Optional[AudioService] = None):
        self.audio = audio_service or AudioService(sample_rate=16000)
        self.recognizer = sr.Recognizer()
        self.recognizer.dynamic_energy_threshold = True

        self.voice_id: str = config.XAI_VOICE_ID
        self.speed: float = config.VOICE_SPEED
        self.volume: float = config.VOICE_VOLUME
        self.language: str = config.DEFAULT_LANGUAGE
        self.voice_mode: str = config.XAI_VOICE_MODE  # "tts_stt" or "realtime"

        self.voice_status: str = "READY"
        self.last_spoken_text: str = ""
        self._speak_lock = threading.Lock()
        self._realtime_stop = threading.Event()
        self._realtime_active = False
        self._pyttsx_engine = None
        self._status_callbacks: List[Callable[[str], None]] = []

    def add_status_callback(self, cb: Callable[[str], None]) -> None:
        if cb not in self._status_callbacks:
            self._status_callbacks.append(cb)

    def _set_voice_status(self, status: str) -> None:
        self.voice_status = status
        for cb in list(self._status_callbacks):
            try:
                cb(status)
            except Exception:
                pass

    @staticmethod
    def _get_api_key() -> Optional[str]:
        return CredentialManager.get_secret(KEY_VOICE_API) or CredentialManager.get_xai_api_key()

    def configure(
        self,
        voice_id: Optional[str] = None,
        speed: Optional[float] = None,
        volume: Optional[float] = None,
        language: Optional[str] = None,
        voice_mode: Optional[str] = None,
    ) -> None:
        if voice_id:
            self.voice_id = voice_id.lower().strip()
            config.XAI_VOICE_ID = self.voice_id
        if speed is not None:
            self.speed = max(0.7, min(1.5, float(speed)))
            config.VOICE_SPEED = self.speed
        if volume is not None:
            self.volume = max(0.0, min(1.0, float(volume)))
            config.VOICE_VOLUME = self.volume
        if language:
            self.language = language.lower().strip()
            config.DEFAULT_LANGUAGE = self.language
            config.LANGUAGE_PREFERENCE = self.language
        if voice_mode in ("tts_stt", "realtime"):
            self.voice_mode = voice_mode
            config.XAI_VOICE_MODE = voice_mode

    # =========================================================================
    # B. Speech-to-Text (xAI wss://api.x.ai/v1/stt + local fallback)
    # =========================================================================
    @staticmethod
    def _map_stt_language(lang: str) -> Optional[str]:
        mapping = {
            "en": "en",
            "hi": "hi",
            "mr": "mr",
            "hinglish": "hi",
        }
        return mapping.get((lang or "").lower(), None)

    def transcribe_wav(
        self,
        wav_bytes: bytes,
        language: Optional[str] = None,
        on_partial: Optional[Callable[[str], None]] = None,
    ) -> Tuple[str, str]:
        """
        Transcribes WAV PCM16 audio via xAI wss://api.x.ai/v1/stt when configured,
        falling back gracefully to local SpeechRecognition if offline/unavailable.
        Returns: (transcript_text, detected_language)
        """
        if not wav_bytes:
            return "", self.language

        self._set_voice_status("TRANSCRIBING")
        api_key = self._get_api_key()
        target_lang = language or self.language

        if api_key:
            try:
                text, det_lang = asyncio.run(
                    self._xai_stt_stream_wav(wav_bytes, api_key, target_lang, on_partial)
                )
                if text:
                    self._set_voice_status("READY")
                    return text, det_lang or target_lang
            except Exception as exc:
                ErrorHandler.log_error("VoiceService.xai_stt", exc, level="warning")

        # Fallback: Local / Google SpeechRecognition (supports English, Hindi, Marathi)
        text, det_lang = self._fallback_stt(wav_bytes, target_lang)
        self._set_voice_status("READY")
        return text, det_lang

    async def _xai_stt_stream_wav(
        self,
        wav_bytes: bytes,
        api_key: str,
        language: str,
        on_partial: Optional[Callable[[str], None]] = None,
    ) -> Tuple[str, str]:
        """Streams WAV PCM16 frames to wss://api.x.ai/v1/stt and collects transcripts."""
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            sample_rate = wf.getframerate()
            pcm_bytes = wf.readframes(wf.getnframes())

        params = {
            "sample_rate": str(sample_rate),
            "encoding": "pcm",
            "interim_results": "true",
            "endpointing": "450",
        }
        lang_code = self._map_stt_language(language)
        if lang_code and language != config.LANG_AUTO:
            params["language"] = lang_code

        url = f"{config.XAI_STT_URL}?{urllib.parse.urlencode(params)}"
        headers = {"Authorization": f"Bearer {api_key}"}

        final_segments: List[str] = []
        latest_partial = ""
        detected_lang = language

        timeout = aiohttp.ClientTimeout(total=20)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.ws_connect(url, headers=headers) as ws:
                # Stream audio in 100ms chunks
                bytes_per_chunk = int(sample_rate * 2 * 0.1)
                for offset in range(0, len(pcm_bytes), bytes_per_chunk):
                    await ws.send_bytes(pcm_bytes[offset : offset + bytes_per_chunk])
                    await asyncio.sleep(0.01)

                await ws.send_str(json.dumps({"type": "audio.done"}))

                async for msg in ws:
                    if msg.type == aiohttp.WSMsgType.TEXT:
                        data = json.loads(msg.data)
                        ev_type = data.get("type", "")
                        if ev_type == "error":
                            raise RuntimeError(data.get("message", "xAI STT error"))
                        text = (data.get("text") or data.get("transcript") or "").strip()
                        if data.get("language"):
                            detected_lang = data["language"]
                        if text:
                            if data.get("is_final"):
                                final_segments.append(text)
                                if on_partial:
                                    on_partial(" ".join(final_segments))
                            else:
                                latest_partial = text
                                if on_partial:
                                    prefix = " ".join(final_segments)
                                    on_partial(f"{prefix} {latest_partial}".strip())
                        if data.get("speech_final") or ev_type == "transcript.done":
                            break
                    elif msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                        break

        full_text = " ".join(final_segments).strip() or latest_partial
        return full_text, detected_lang

    def _fallback_stt(self, wav_bytes: bytes, language: str) -> Tuple[str, str]:
        """Fallback Speech-to-Text supporting English (en-IN), Hindi (hi-IN), and Marathi (mr-IN)."""
        try:
            with sr.AudioFile(io.BytesIO(wav_bytes)) as source:
                audio_data = self.recognizer.record(source)

            lang_order = ["en-IN", "hi-IN", "mr-IN"]
            if language == config.LANG_HI:
                lang_order = ["hi-IN", "en-IN", "mr-IN"]
            elif language == config.LANG_MR:
                lang_order = ["mr-IN", "hi-IN", "en-IN"]

            for lc in lang_order:
                try:
                    txt = self.recognizer.recognize_google(audio_data, language=lc)
                    if txt and txt.strip():
                        return txt.strip(), lc.split("-")[0]
                except sr.UnknownValueError:
                    continue
                except Exception:
                    break
        except Exception as e:
            ErrorHandler.log_error("VoiceService.fallback_stt", e, level="warning")
        return "", language

    # =========================================================================
    # C. Text-to-Speech (xAI POST /v1/tts + edge-tts / SAPI5 fallback)
    # =========================================================================
    def speak(self, text: str, blocking: bool = True) -> bool:
        """
        Synthesizes and plays text aloud using xAI /v1/tts (preferred),
        falling back to neural edge-tts or offline Windows SAPI5.
        Supports interruption via stop_speaking() and replay via replay_last().
        """
        if not text or not text.strip():
            return False

        clean_text = text.strip()
        self.last_spoken_text = clean_text
        self._set_voice_status("SPEAKING")

        def _run_tts() -> bool:
            with self._speak_lock:
                api_key = self._get_api_key()
                if api_key and self._speak_xai_tts(clean_text, api_key):
                    return True
                if self._speak_edge_tts(clean_text):
                    return True
                return self._speak_sapi5(clean_text)

        if blocking:
            try:
                return _run_tts()
            finally:
                if self.voice_status == "SPEAKING":
                    self._set_voice_status("READY")
        else:
            t = threading.Thread(
                target=lambda: (_run_tts(), self._set_voice_status("READY")),
                daemon=True,
            )
            t.start()
            return True

    def _speak_xai_tts(self, text: str, api_key: str) -> bool:
        """Calls POST https://api.x.ai/v1/tts requesting 24kHz PCM16 for instant playback & waveform."""
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        lang_code = self._map_stt_language(self.language) or "auto"
        # Auto-detect Devanagari script for Hindi/Marathi responses
        if any("\u0900" <= c <= "\u097F" for c in text):
            lang_code = "hi" if self.language != config.LANG_MR else "mr"

        payload = {
            "text": text,
            "voice_id": self.voice_id or "eve",
            "language": lang_code,
            "speed": round(self.speed, 2),
            "output_format": {
                "codec": "pcm",
                "sample_rate": 24000,
            },
        }
        try:
            with httpx.Client(timeout=20.0) as client:
                resp = client.post(config.XAI_TTS_URL, headers=headers, json=payload)
                if resp.status_code >= 400:
                    ErrorHandler.log_error("VoiceService.xai_tts", f"HTTP {resp.status_code}", level="warning")
                    return False
                audio_bytes = resp.content
                if not audio_bytes:
                    return False
                # Handle WAV header if server returned RIFF, otherwise raw PCM16
                if audio_bytes[:4] == b"RIFF":
                    return self.audio.play_wav_bytes(audio_bytes, volume=self.volume)
                return self.audio.play_pcm16(audio_bytes, sample_rate=24000, volume=self.volume)
        except Exception as exc:
            ErrorHandler.log_error("VoiceService.xai_tts", exc, level="warning")
            return False

    def _speak_edge_tts(self, text: str) -> bool:
        """Fallback Neural TTS using edge-tts."""
        if not HAS_EDGE_TTS:
            return False
        target_gender = config.VOICE_GENDER.lower()
        lower = text.lower()
        is_devanagari = any("\u0900" <= c <= "\u097F" for c in text)
        if is_devanagari or any(w in lower for w in ["kholo", "hai", "karo", "batayiye", "shukriya"]):
            voice_name = "hi-IN-SwaraNeural" if target_gender == "female" else "hi-IN-MadhurNeural"
        elif self.language == config.LANG_HINGLISH:
            voice_name = "en-IN-NeerjaNeural" if target_gender == "female" else "en-IN-PrabhatNeural"
        else:
            voice_name = "en-US-AriaNeural" if target_gender == "female" else "en-US-GuyNeural"

        rate_pct = int((self.speed - 1.0) * 100)
        rate_str = f"{rate_pct:+d}%"
        temp_audio = os.path.join(tempfile.gettempdir(), f"jarvis_tts_{os.getpid()}_{threading.get_ident()}.mp3")
        try:
            async def _synth():
                comm = edge_tts.Communicate(text, voice_name, rate=rate_str)
                await comm.save(temp_audio)

            asyncio.run(_synth())
            if os.path.exists(temp_audio) and os.path.getsize(temp_audio) > 0:
                mci = ctypes.windll.winmm.mciSendStringW
                alias = f"jarvis_tts_{os.getpid()}_{threading.get_ident()}"
                mci(f'open "{temp_audio}" type mpegvideo alias {alias}', None, 0, 0)
                vol_val = int(self.volume * 1000)
                mci(f'setaudio {alias} volume to {vol_val}', None, 0, 0)
                mci(f'play {alias} wait', None, 0, 0)
                mci(f'close {alias}', None, 0, 0)
                return True
        except Exception as e:
            ErrorHandler.log_error("VoiceService.edge_tts", e, level="warning")
        finally:
            if os.path.exists(temp_audio):
                try:
                    os.remove(temp_audio)
                except Exception:
                    pass
        return False

    def _speak_sapi5(self, text: str) -> bool:
        """Offline Windows SAPI5 fallback."""
        if not HAS_PYTTSX3:
            return False
        try:
            if self._pyttsx_engine is None:
                self._pyttsx_engine = pyttsx3.init("sapi5")
            self._pyttsx_engine.setProperty("rate", int(180 * self.speed))
            self._pyttsx_engine.setProperty("volume", self.volume)
            voices = self._pyttsx_engine.getProperty("voices") or []
            for v in voices:
                if config.VOICE_GENDER == "female" and "zira" in v.name.lower():
                    self._pyttsx_engine.setProperty("voice", v.id)
                    break
                if config.VOICE_GENDER == "male" and "david" in v.name.lower():
                    self._pyttsx_engine.setProperty("voice", v.id)
                    break
            self._pyttsx_engine.say(text)
            self._pyttsx_engine.runAndWait()
            return True
        except Exception as e:
            ErrorHandler.log_error("VoiceService.sapi5", e, level="warning")
            return False

    def stop_speaking(self) -> None:
        """Interrupts active speech output immediately."""
        self.audio.stop_playback()
        if self._pyttsx_engine:
            try:
                self._pyttsx_engine.stop()
            except Exception:
                pass
        self._set_voice_status("INTERRUPTED")

    def replay_last(self) -> bool:
        """Replays last spoken audio buffer or re-synthesizes last_spoken_text."""
        if self.audio.has_replay_audio():
            self._set_voice_status("SPEAKING")
            try:
                return self.audio.replay_last(volume=self.volume)
            finally:
                self._set_voice_status("READY")
        if self.last_spoken_text:
            return self.speak(self.last_spoken_text)
        return False

    # =========================================================================
    # A. Realtime Speech-to-Speech (wss://api.x.ai/v1/realtime?model=grok-voice-latest)
    # =========================================================================
    def start_realtime_session(
        self,
        instructions: str,
        on_user_transcript: Optional[Callable[[str], None]] = None,
        on_assistant_transcript: Optional[Callable[[str], None]] = None,
        on_state: Optional[Callable[[str], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
    ) -> bool:
        """Starts bidirectional speech-to-speech session in a managed background thread."""
        api_key = self._get_api_key()
        if not api_key:
            if on_error:
                on_error("XAI_API_KEY is required for Realtime Voice mode.")
            return False
        if not PermissionManager.is_allowed(PERMISSION_MICROPHONE):
            if on_error:
                on_error("Microphone permission is disabled.")
            return False
        if self._realtime_active:
            return True

        self._realtime_stop.clear()
        self._realtime_active = True

        def _runner():
            try:
                asyncio.run(
                    self._realtime_loop(
                        api_key,
                        instructions,
                        on_user_transcript,
                        on_assistant_transcript,
                        on_state,
                        on_error,
                    )
                )
            except Exception as exc:
                ErrorHandler.log_error("VoiceService.realtime", exc)
                if on_error:
                    on_error(ErrorHandler.map_api_error(exc=exc)[1])
            finally:
                self._realtime_active = False
                self.audio.release_microphone()
                self._set_voice_status("READY")

        threading.Thread(target=_runner, daemon=True).start()
        return True

    def stop_realtime_session(self) -> None:
        self._realtime_stop.set()
        self.audio.stop_playback()
        self.audio.release_microphone()
        self._realtime_active = False

    def is_realtime_active(self) -> bool:
        return self._realtime_active

    async def _realtime_loop(
        self,
        api_key: str,
        instructions: str,
        on_user_transcript: Optional[Callable[[str], None]],
        on_assistant_transcript: Optional[Callable[[str], None]],
        on_state: Optional[Callable[[str], None]],
        on_error: Optional[Callable[[str], None]],
    ) -> None:
        headers = {"Authorization": f"Bearer {api_key}"}
        timeout = aiohttp.ClientTimeout(total=None, sock_connect=15)

        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.ws_connect(config.XAI_REALTIME_URL, headers=headers) as ws:
                # Configure bidirectional audio session with server_vad
                await ws.send_json({
                    "type": "session.update",
                    "session": {
                        "voice": self.voice_id or "eve",
                        "instructions": instructions,
                        "turn_detection": {"type": "server_vad"},
                        "audio": {
                            "input": {"format": {"type": "pcm", "sample_rate": 16000}},
                            "output": {"format": {"type": "pcm", "sample_rate": 24000}},
                        },
                    },
                })
                if on_state:
                    on_state(config.STATE_LISTENING)
                self._set_voice_status("REALTIME_ACTIVE")

                assistant_text_buf: List[str] = []
                audio_out_buf = bytearray()

                async def _send_mic_audio():
                    while not self._realtime_stop.is_set():
                        if self.audio.is_muted() or not PermissionManager.is_allowed(PERMISSION_MICROPHONE):
                            await asyncio.sleep(0.1)
                            continue
                        chunk = self.audio.read_chunk()
                        if chunk is not None:
                            pcm16 = np.clip(chunk * 32767.0, -32768, 32767).astype(np.int16).tobytes()
                            b64 = base64.b64encode(pcm16).decode("ascii")
                            await ws.send_json({"type": "input_audio_buffer.append", "audio": b64})
                        await asyncio.sleep(0.02)

                sender_task = asyncio.create_task(_send_mic_audio())
                try:
                    async for msg in ws:
                        if self._realtime_stop.is_set():
                            break
                        if msg.type != aiohttp.WSMsgType.TEXT:
                            continue
                        ev = json.loads(msg.data)
                        ev_type = ev.get("type", "")

                        if ev_type == "input_audio_buffer.speech_started":
                            # Barge-in interruption while JARVIS is speaking
                            self.audio.stop_playback()
                            audio_out_buf.clear()
                            if on_state:
                                on_state(config.STATE_LISTENING)

                        elif ev_type == "conversation.item.input_audio_transcription.completed":
                            tr = (ev.get("transcript") or "").strip()
                            if tr and on_user_transcript:
                                on_user_transcript(tr)
                            if on_state:
                                on_state(config.STATE_THINKING)

                        elif ev_type == "response.output_audio_transcript.delta":
                            delta = ev.get("delta", "")
                            if delta:
                                assistant_text_buf.append(delta)

                        elif ev_type in ("response.output_audio.delta", "response.audio.delta"):
                            b64_audio = ev.get("delta", "")
                            if b64_audio:
                                audio_out_buf.extend(base64.b64decode(b64_audio))
                                if on_state:
                                    on_state(config.STATE_SPEAKING)

                        elif ev_type in ("response.output_audio.done", "response.done"):
                            if audio_out_buf:
                                pcm_bytes = bytes(audio_out_buf)
                                audio_out_buf.clear()
                                threading.Thread(
                                    target=self.audio.play_pcm16,
                                    args=(pcm_bytes, 24000, self.volume, True),
                                    daemon=True,
                                ).start()
                            if assistant_text_buf:
                                full_resp = "".join(assistant_text_buf).strip()
                                assistant_text_buf.clear()
                                self.last_spoken_text = full_resp
                                if full_resp and on_assistant_transcript:
                                    on_assistant_transcript(full_resp)
                            if on_state:
                                on_state(config.STATE_LISTENING)

                        elif ev_type == "error":
                            err_msg = (ev.get("error") or {}).get("message", "Realtime voice error")
                            if on_error:
                                on_error(sanitize_message(err_msg))
                finally:
                    sender_task.cancel()
