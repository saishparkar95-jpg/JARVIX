# 🤖 JARVIS AI — Futuristic Windows Desktop Assistant

[![Python](https://img.shields.io/badge/Python-3.9%2B-blue.svg)](https://www.python.org/)
[![GUI](https://img.shields.io/badge/GUI-PySide6%20Qt-00f0ff.svg)](https://doc.qt.io/qtforpython-6/)
[![AI](https://img.shields.io/badge/AI-xAI%20Grok%20Responses%20API-00e5ff.svg)](https://docs.x.ai/)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-0078d7.svg)](https://www.microsoft.com/windows)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

An intelligent, voice-and-text personal AI desktop assistant for Windows built with **PySide6 (Qt)**, powered by the **xAI Grok Responses API** (`POST /v1/responses`), **xAI Voice APIs** (`wss://api.x.ai/v1/realtime`, `wss://api.x.ai/v1/stt`, `POST /v1/tts`), persistent SQLite memory with schema migrations, Windows Credential Manager secret storage, and a futuristic obsidian-and-cyan HUD.

---

## 🌟 Key Features

- **Futuristic JARVIS HUD**: Frameless dark-obsidian HUD with corner-bracketed telemetry panels (`SYSTEM`, `NETWORK`, `ASSISTANT`, `QUICK ACCESS`), live `LOCAL TIME`, central circular holographic audio visualizer with wide vertical-bar waveform, and a toggleable transcript drawer & text command bar (`Ctrl+K`).
- **xAI Grok Intelligence (`POST /v1/responses`)**: Uses `grok-4.7` (runtime-configurable in Settings) with SSE streaming, `previous_response_id` multi-turn conversation chaining, and selective relevant memory retrieval.
- **Independent Voice Engine**:
  - **Realtime Speech-to-Speech**: `wss://api.x.ai/v1/realtime?model=grok-voice-latest` with `server_vad` & barge-in interruption.
  - **Streaming Speech-to-Text**: `wss://api.x.ai/v1/stt` (English, Hindi, Marathi, auto-detect) with local fallback.
  - **Neural Text-to-Speech**: `POST /v1/tts` (soft female `eve` voice default, speed/volume/voice configurable) with `edge-tts` and Windows SAPI5 offline fallbacks.
  - **Voice Controls**: Hands-free wake word (`"JARVIS"` / `"Hey JARVIS"`), Push-to-Talk, Mute/Unmute, Stop Audio, and Replay Last Response.
- **Persistent SQLite Memory**: Versioned schema (`users`, `preferences`, `conversation_sessions`, `messages`, `memories`, `tasks`, `application_settings`, plus reminders & notes), search, duplicate prevention, sensitive-data blocking, and JSON export/import.
- **Windows Integration & Security**:
  - Safe allowlisted app/folder/website launching (`Quick Access` & voice/text commands) and `ctypes` Win32 window controls.
  - Live CPU %, RAM %, CPU Temperature (when exposed by hardware sensors), Battery %, and Network Download/Upload Mbps throughput.
  - **Windows Credential Manager** storage for `XAI_API_KEY`, secret-redacting rotating logs, 3-tier `SecurityManager`, and revocable resource permissions (`PermissionManager`).

---

## 📂 Project Structure

```text
JARVIS-AI/
├── main.py                        # Desktop GUI & CLI entry point
├── config.py                      # Centralized Grok, Voice, HUD, and Security config
├── requirements.txt               # Python dependencies
├── .env.example                   # Development environment template (no secrets)
├── .gitignore                     # Protects .env, DBs, logs, caches, builds
├── Run_JARVIS.vbs                 # Silent Windows launcher
├── JARVIS.spec                    # PyInstaller build specification
│
├── jarvis/
│   ├── assistant.py               # CLI orchestrator
│   ├── services/
│   │   ├── grok_service.py        # xAI Grok Responses API client (sync/async/SSE)
│   │   ├── audio_service.py       # Single-stream mic capture, playback, waveform RMS
│   │   └── voice_service.py       # xAI Realtime, STT, TTS & offline fallbacks
│   ├── core/
│   │   ├── brain.py               # AI reasoning router & deterministic math
│   │   ├── credential_manager.py  # Windows Credential Manager (advapi32) wrapper
│   │   ├── error_handler.py       # Secret-redacting logger, error mapper & backoff
│   │   ├── permission_manager.py  # Resource permission registry & Qt confirm bridge
│   │   ├── memory.py              # SQLite memory service + schema migrations
│   │   ├── intent_router.py       # Natural language & desktop command router
│   │   ├── planner.py             # Multi-step task planner
│   │   ├── language.py            # English, Hindi, Marathi, Hinglish support
│   │   ├── wake_word.py           # Local wake-word detector & chime
│   │   ├── reminders.py           # Background reminder scheduler
│   │   ├── security_manager.py    # 3-tier security & path traversal guard
│   │   ├── context.py             # Conversational context tracker
│   │   ├── stt.py                 # STT adapter backed by VoiceService
│   │   └── tts.py                 # TTS adapter backed by VoiceService
│   ├── actions/
│   │   ├── app_actions.py         # Allowlisted Windows app launcher
│   │   ├── computer_actions.py    # Volume, media, process controls
│   │   ├── file_actions.py        # Permission-checked file/folder operations
│   │   ├── power_actions.py       # Lock, sleep, restart, shutdown (with confirm)
│   │   ├── safety.py              # Command & path safety validator
│   │   ├── system_actions.py      # Live CPU/RAM/Temp/Battery/Network telemetry
│   │   ├── web_actions.py         # Browser, search, weather, news
│   │   └── window_actions.py      # Win32 ctypes window management
│   └── ui/
│       ├── main_window.py         # Futuristic JARVIS HUD window
│       ├── core_animation.py      # Circular holographic audio visualizer widget
│       ├── settings_dialog.py     # 6-tab Settings, Memory, Security & Diagnostics UI
│       ├── worker.py              # Non-blocking QThread voice & telemetry workers
│       ├── system_tray.py         # Windows System Tray integration
│       └── assistant_bar.py       # Legacy floating overlay widget
│
├── scripts/
│   ├── build_exe.py               # Standalone .exe builder
│   ├── create_shortcut.py         # Desktop shortcut creator
│   └── setup_startup.py           # Windows Startup registration helper
│
└── tests/
    ├── test_jarvis.py             # Core integration & safety tests
    ├── test_jarvis_v2.py          # Grok, Voice, Memory v2, Security & HUD tests
    └── test_wake_word_system.py   # Wake word & 10-state lifecycle tests
```

---

## 🚀 Getting Started

### 1. Create and Activate Virtual Environment
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 2. Install Dependencies
```powershell
pip install -r requirements.txt
```

### 3. Configure API Credentials
- **Recommended (Production)**: Launch JARVIS, click **Settings (⚙)** in the top-right header → **Security & Keys**, and save your `XAI_API_KEY` in **Windows Credential Manager**.
- **Development Fallback**: Copy `.env.example` to `.env` and set `XAI_API_KEY=...` (`.env` is gitignored).

### 4. Launch JARVIS
```powershell
.\.venv\Scripts\python.exe main.py
```
Or double-click `Run_JARVIS.vbs` to launch without a console window.

---

## 🧪 Running Tests
```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -v
```

---

## 📄 License
This project is licensed under the MIT License.
