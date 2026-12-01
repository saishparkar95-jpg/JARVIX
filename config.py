"""
config.py
Centralized Configuration Manager for JARVIS AI Assistant.
Loads non-secret runtime defaults from environment variables and provides
structured settings for Grok API, Voice API, HUD appearance, and security.
Credentials are never hardcoded or logged here; use CredentialManager.
"""

import os
from pathlib import Path

# Base Paths
BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"

# Load .env file safely (development fallback)
try:
    from dotenv import load_dotenv
    load_dotenv(dotenv_path=ENV_PATH)
except ImportError:
    pass

# Application Metadata
APP_VERSION = "2.5.0"
ASSISTANT_NAME = os.getenv("ASSISTANT_NAME", "JARVIS")
ASSISTANT_SUBTITLE = "Personal AI Assistant"
USER_NAME = os.getenv("USER_NAME", "Sir")

# =====================================================================
# xAI Grok API Configuration (Primary Intelligence Engine)
# =====================================================================
XAI_BASE_URL = os.getenv("XAI_BASE_URL", "https://api.x.ai/v1").rstrip("/")
XAI_RESPONSES_ENDPOINT = f"{XAI_BASE_URL}/responses"
XAI_MODEL = os.getenv("XAI_MODEL", "grok-4.7").strip()
AVAILABLE_GROK_MODELS = [
    "grok-4.7",
    "grok-4.7-latest",
    "grok-4.3",
    "grok-4.20",
    "grok-4",
    "grok-3",
    "grok-3-mini",
]
AI_PROVIDER = os.getenv("AI_PROVIDER", "xai").lower()
AI_MODEL = XAI_MODEL  # Backwards compatibility alias

XAI_TIMEOUT_SECONDS = float(os.getenv("XAI_TIMEOUT_SECONDS", "60"))
XAI_STREAMING = os.getenv("XAI_STREAMING", "true").lower() == "true"
XAI_MAX_OUTPUT_TOKENS = int(os.getenv("XAI_MAX_OUTPUT_TOKENS", "512"))
XAI_MAX_RETRIES = int(os.getenv("XAI_MAX_RETRIES", "2"))
XAI_TEMPERATURE = float(os.getenv("XAI_TEMPERATURE", "0.6"))
XAI_REASONING_EFFORT = os.getenv("XAI_REASONING_EFFORT", "medium").lower()

# =====================================================================
# xAI Voice API Configuration
# =====================================================================
XAI_REALTIME_URL = os.getenv("XAI_REALTIME_URL", "wss://api.x.ai/v1/realtime?model=grok-voice-latest")
XAI_STT_URL = os.getenv("XAI_STT_URL", "wss://api.x.ai/v1/stt")
XAI_TTS_URL = os.getenv("XAI_TTS_URL", f"{XAI_BASE_URL}/tts")

XAI_VOICE_ID = os.getenv("XAI_VOICE_ID", "eve").lower()
AVAILABLE_XAI_VOICES = ["eve", "ara", "leo", "rex", "sal"]
XAI_VOICE_MODE = os.getenv("XAI_VOICE_MODE", "tts_stt").lower()  # "tts_stt" or "realtime"

# Voice Playback & Capture Defaults
VOICE_SPEED = float(os.getenv("JARVIS_VOICE_SPEED", "1.0"))       # 0.7 - 1.5
VOICE_RATE = int(os.getenv("JARVIS_VOICE_RATE", "180"))           # Offline SAPI5 WPM fallback
VOICE_VOLUME = float(os.getenv("JARVIS_VOICE_VOLUME", "1.0"))     # 0.0 - 1.0
VOICE_GENDER = os.getenv("JARVIS_VOICE_GENDER", "female").lower() # Soft female default
VOICE_INPUT_DEVICE = None  # System default microphone unless chosen in settings
PUSH_TO_TALK = False
HANDS_FREE_MODE = True

# Input Mode: "voice" or "text"
INPUT_MODE = os.getenv("INPUT_MODE", "voice").lower()

# Language Settings
LANG_AUTO = "auto"
LANG_EN = "en"
LANG_HI = "hi"
LANG_MR = "mr"
LANG_HINGLISH = "hinglish"
DEFAULT_LANGUAGE = os.getenv("JARVIS_LANGUAGE", LANG_EN).lower()
LANGUAGE_PREFERENCE = DEFAULT_LANGUAGE

# Wake Word & Voice Pipeline Settings
WAKE_WORD_PRIMARY = "jarvis"
WAKE_WORDS = ["jarvis", "hey jarvis", "oye jarvis", "ok jarvis", "namaste jarvis"]
WAKE_WORD_SENSITIVITY = os.getenv("JARVIS_WAKE_SENSITIVITY", "normal").lower()
ACTIVATION_CHIME = os.getenv("ACTIVATION_CHIME", "true").lower() == "true"
LISTEN_TIMEOUT_SECONDS = int(os.getenv("LISTEN_TIMEOUT_SECONDS", "9"))
WAKE_ACTIVATION_TIMEOUT = int(os.getenv("WAKE_ACTIVATION_TIMEOUT", "9"))
CONVERSATION_FOLLOWUP_TIMEOUT = int(os.getenv("CONVERSATION_FOLLOWUP_TIMEOUT", "7"))

# =====================================================================
# Application & Voice States
# =====================================================================
# Core 8 Voice/App States (Section 6)
STATE_IDLE = "IDLE"
STATE_LISTENING = "LISTENING"
STATE_TRANSCRIBING = "TRANSCRIBING"
STATE_THINKING = "THINKING"
STATE_SPEAKING = "SPEAKING"
STATE_INTERRUPTED = "INTERRUPTED"
STATE_ERROR = "ERROR"
STATE_OFFLINE = "OFFLINE"

# Extended 10-State Smart-Speaker Lifecycle (Backwards Compatible)
STATE_SLEEPING = "SLEEPING"
STATE_WAKE_LISTENING = "WAKE_LISTENING"
STATE_ACTIVATED = "ACTIVATED"
STATE_LISTENING_CMD = "LISTENING_CMD"
STATE_PLANNING = "PLANNING"
STATE_SECURITY_CHECK = "SECURITY_CHECK"
STATE_EXECUTING = "EXECUTING"
STATE_RETURNING = "RETURNING"

# Microphone & Privacy Control States
MIC_STATE_MONITORING = "Wake-word monitoring"
MIC_STATE_LISTENING = "Listening"
MIC_STATE_PAUSED = "Paused"
MIC_STATE_DISABLED = "Wake Word Disabled"

MICROPHONE_PAUSED = False
WAKE_WORD_ENABLED = True

# =====================================================================
# Appearance & UX Defaults
# =====================================================================
DARK_MODE = True
CYAN_ACCENT_INTENSITY = 1.0     # 0.4 - 1.2
ANIMATION_INTENSITY = 1.0       # 0.2 - 1.5
START_FULLSCREEN = False
NOTIFICATIONS_ENABLED = True
MEMORY_ENABLED = True

# =====================================================================
# Security & Allowed Paths
# =====================================================================
ALLOWED_BASE_DIRS = [
    Path.home() / "Desktop",
    Path.home() / "Documents",
    Path.home() / "Downloads",
    Path.home() / "Pictures",
    Path.home() / "Music",
    Path.home() / "Videos",
    BASE_DIR,
]

SAFE_MODE = os.getenv("SAFE_MODE", "true").lower() == "true"
REQUIRE_CONFIRMATION = os.getenv("REQUIRE_CONFIRMATION", "true").lower() == "true"

# Storage Paths
DATABASE_PATH = BASE_DIR / "jarvis_memory.db"
SCREENSHOTS_DIR = BASE_DIR / "Screenshots"
NOTES_DIR = BASE_DIR / "Notes"
LOGS_DIR = BASE_DIR / "logs"

# Ensure runtime directories exist
SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
NOTES_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR.mkdir(parents=True, exist_ok=True)
