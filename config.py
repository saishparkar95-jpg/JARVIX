"""
config.py
Configuration manager for JARVIS AI Assistant.
Loads environment variables from .env and defines runtime constants.
"""

import os
from pathlib import Path

# Base Paths
BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"

# Load .env file safely
try:
    from dotenv import load_dotenv
    load_dotenv(dotenv_path=ENV_PATH)
except ImportError:
    pass

# Assistant Identity
ASSISTANT_NAME = os.getenv("ASSISTANT_NAME", "JARVIS")
USER_NAME = os.getenv("USER_NAME", "Sir")

# AI Brain Settings
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
AI_PROVIDER = os.getenv("AI_PROVIDER", "openai").lower()
AI_MODEL = os.getenv("AI_MODEL", "gpt-4o-mini")

# Voice Engine Settings
VOICE_RATE = int(os.getenv("JARVIS_VOICE_RATE", "180"))
VOICE_VOLUME = float(os.getenv("JARVIS_VOICE_VOLUME", "1.0"))
VOICE_GENDER = os.getenv("JARVIS_VOICE_GENDER", "female").lower()

# Input Mode: "voice" or "text"
INPUT_MODE = os.getenv("INPUT_MODE", "voice").lower()

# Language Settings
LANG_AUTO = "auto"
LANG_EN = "en"
LANG_HI = "hi"
LANG_HINGLISH = "hinglish"
DEFAULT_LANGUAGE = os.getenv("JARVIS_LANGUAGE", LANG_EN).lower()

# Wake Word & Voice Pipeline Settings
WAKE_WORD_PRIMARY = "jarvis"
WAKE_WORDS = ["jarvis", "hey jarvis", "oye jarvis", "ok jarvis", "namaste jarvis"]
WAKE_WORD_SENSITIVITY = os.getenv("JARVIS_WAKE_SENSITIVITY", "normal").lower()  # "low", "normal", "high"
ACTIVATION_CHIME = os.getenv("ACTIVATION_CHIME", "true").lower() == "true"
LISTEN_TIMEOUT_SECONDS = int(os.getenv("LISTEN_TIMEOUT_SECONDS", "9"))
WAKE_ACTIVATION_TIMEOUT = int(os.getenv("WAKE_ACTIVATION_TIMEOUT", "9"))  # 8-10s timeout after saying "JARVIS"
CONVERSATION_FOLLOWUP_TIMEOUT = int(os.getenv("CONVERSATION_FOLLOWUP_TIMEOUT", "7"))  # Multi-turn window

# Assistant 10-State Architecture
STATE_SLEEPING = "SLEEPING"                    # STATE 1: SLEEPING / BACKGROUND
STATE_WAKE_LISTENING = "WAKE_LISTENING"        # STATE 2: WAKE-WORD LISTENING
STATE_ACTIVATED = "ACTIVATED"                  # STATE 3: ACTIVATED
STATE_LISTENING_CMD = "LISTENING_CMD"          # STATE 4: LISTENING TO COMMAND
STATE_THINKING = "THINKING"                    # STATE 5: THINKING
STATE_PLANNING = "PLANNING"                    # STATE 6: PLANNING
STATE_SECURITY_CHECK = "SECURITY_CHECK"        # STATE 7: SECURITY CHECK
STATE_EXECUTING = "EXECUTING"                  # STATE 8: EXECUTING
STATE_SPEAKING = "SPEAKING"                    # STATE 9: SPEAKING
STATE_RETURNING = "RETURNING"                  # STATE 10: RETURN TO WAKE-WORD LISTENING

# Legacy / Alias State Constants for Backwards Compatibility
STATE_IDLE = STATE_WAKE_LISTENING
STATE_LISTENING = STATE_LISTENING_CMD
STATE_ERROR = "ERROR"

# Microphone & Privacy Control States
MIC_STATE_MONITORING = "Wake-word monitoring"  # ● Wake-word monitoring
MIC_STATE_LISTENING = "Listening"              # ● Listening
MIC_STATE_PAUSED = "Paused"                    # ○ Paused
MIC_STATE_DISABLED = "Wake Word Disabled"      # ○ Wake Word Disabled

MICROPHONE_PAUSED = False
WAKE_WORD_ENABLED = True

# Allowed Safe Directories for File/Folder Operations
ALLOWED_BASE_DIRS = [
    Path.home() / "Desktop",
    Path.home() / "Documents",
    Path.home() / "Downloads",
    BASE_DIR
]

# Safety Settings
SAFE_MODE = os.getenv("SAFE_MODE", "true").lower() == "true"
REQUIRE_CONFIRMATION = os.getenv("REQUIRE_CONFIRMATION", "true").lower() == "true"

# Storage Paths
DATABASE_PATH = BASE_DIR / "jarvis_memory.db"
SCREENSHOTS_DIR = BASE_DIR / "Screenshots"
NOTES_DIR = BASE_DIR / "Notes"

# Ensure runtime directories exist
SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
NOTES_DIR.mkdir(parents=True, exist_ok=True)
