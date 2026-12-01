"""
jarvis/core/memory.py
Persistent SQLite Memory & State Service for JARVIS.
Implements schema migrations and tables for:
  users, preferences, conversations, messages, memories, tasks, application_settings
while maintaining backwards compatibility with legacy tables (command_logs, user_preferences, reminders, notes).
"""

import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional, Any, Tuple
import config
from jarvis.core.error_handler import logger

# Sensitive terms that must NEVER be stored in long-term memory or logs
SENSITIVE_MEMORY_BLOCKLIST = [
    r"password", r"passwd", r"pwd", r"\bpin\b", r"\botp\b",
    r"token", r"secret", r"api[_-]?key", r"credential",
    r"credit\s*card", r"debit\s*card", r"\bcvv\b", r"bank\s*account",
    r"private\s*key", r"ssn\b", r"aadhaar",
]

# Uncertain / sensitive personal details that warrant asking confirmation before saving
SENSITIVE_CONFIRMATION_HINTS = [
    r"address", r"phone\s*number", r"mobile", r"email", r"salary",
    r"income", r"medical", r"health", r"birthday", r"dob",
]


class MemoryManager:
    """Manages persistent SQLite memory, preferences, conversations, tasks, and settings."""

    CURRENT_SCHEMA_VERSION = 2

    def __init__(self, db_path=config.DATABASE_PATH):
        self.db_path = str(db_path)
        self._init_and_migrate_db()

    def _get_connection(self) -> sqlite3.Connection:
        """Returns a SQLite connection with row factory and foreign keys enabled."""
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_and_migrate_db(self):
        """Initializes core tables and applies idempotent schema migrations."""
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()

                # Migration tracking table
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS schema_migrations (
                        version INTEGER PRIMARY KEY,
                        applied_at TEXT NOT NULL,
                        description TEXT
                    )
                """)

                cursor.execute("SELECT COALESCE(MAX(version), 0) AS ver FROM schema_migrations")
                current_ver = cursor.fetchone()["ver"]

                if current_ver < 1:
                    self._apply_migration_v1(cursor)
                    cursor.execute(
                        "INSERT OR IGNORE INTO schema_migrations (version, applied_at, description) VALUES (?, ?, ?)",
                        (1, datetime.now().isoformat(), "Initial legacy & base tables"),
                    )

                if current_ver < 2:
                    self._apply_migration_v2(cursor)
                    cursor.execute(
                        "INSERT OR IGNORE INTO schema_migrations (version, applied_at, description) VALUES (?, ?, ?)",
                        (2, datetime.now().isoformat(), "Full JARVIS schema: users, preferences, conversations, messages, memories, tasks, application_settings"),
                    )

                conn.commit()
        except Exception as e:
            logger.error(f"Database initialization/migration error: {e}")
            raise

    def _apply_migration_v1(self, cursor: sqlite3.Cursor):
        """Creates legacy tables if starting from a fresh database."""
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                speaker TEXT NOT NULL,
                message TEXT NOT NULL
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS command_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                command TEXT NOT NULL,
                action_type TEXT NOT NULL,
                status TEXT NOT NULL,
                details TEXT
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS user_preferences (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                category TEXT DEFAULT 'general',
                updated_at TEXT NOT NULL
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reminder_text TEXT NOT NULL,
                target_time TEXT NOT NULL,
                status TEXT DEFAULT 'PENDING',
                created_at TEXT NOT NULL
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

    def _apply_migration_v2(self, cursor: sqlite3.Cursor):
        """Upgrades schema with users, preferences, messages, memories, tasks, application_settings."""
        now = datetime.now().isoformat()

        # Ensure legacy tables exist too
        self._apply_migration_v1(cursor)

        # 1. Users table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                display_name TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        cursor.execute(
            "INSERT OR IGNORE INTO users (id, username, display_name, created_at, updated_at) VALUES (1, 'default', ?, ?, ?)",
            (config.USER_NAME, now, now),
        )

        # 2. Preferences table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS preferences (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER DEFAULT 1,
                category TEXT NOT NULL DEFAULT 'general',
                pref_key TEXT NOT NULL,
                pref_value TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(user_id, pref_key)
            )
        """)
        # Migrate any rows from legacy user_preferences into preferences
        try:
            cursor.execute("SELECT key, value, category, updated_at FROM user_preferences")
            for row in cursor.fetchall():
                cursor.execute(
                    """
                    INSERT OR IGNORE INTO preferences (user_id, category, pref_key, pref_value, created_at, updated_at)
                    VALUES (1, ?, ?, ?, ?, ?)
                    """,
                    (row["category"] or "general", row["key"], row["value"], row["updated_at"], row["updated_at"]),
                )
        except sqlite3.OperationalError:
            pass

        # 3. Conversation sessions metadata + Messages table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS conversation_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_uid TEXT UNIQUE NOT NULL,
                title TEXT DEFAULT 'Session',
                last_response_id TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                response_id TEXT,
                created_at TEXT NOT NULL
            )
        """)

        # 4. Memories table (structured long-term semantic memories)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER DEFAULT 1,
                category TEXT NOT NULL DEFAULT 'context',
                content TEXT NOT NULL,
                normalized_hash TEXT UNIQUE NOT NULL,
                importance INTEGER DEFAULT 1,
                source TEXT DEFAULT 'user',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        # 5. Tasks table (pending, completed, reminders)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER DEFAULT 1,
                title TEXT NOT NULL,
                task_type TEXT DEFAULT 'task',
                due_at TEXT,
                status TEXT DEFAULT 'PENDING',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        # 6. Application Settings table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS application_settings (
                setting_key TEXT PRIMARY KEY,
                setting_value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

    # =========================================================================
    # Security & Memory Intelligence Helpers
    # =========================================================================
    @staticmethod
    def contains_sensitive_data(text: str) -> bool:
        """Returns True if text appears to contain passwords, API keys, or financial secrets."""
        lower = (text or "").lower()
        return any(re.search(pattern, lower) for pattern in SENSITIVE_MEMORY_BLOCKLIST)

    @staticmethod
    def needs_confirmation_to_save(text: str) -> bool:
        """Returns True if text contains personal details that JARVIS should confirm before saving."""
        lower = (text or "").lower()
        return any(re.search(pattern, lower) for pattern in SENSITIVE_CONFIRMATION_HINTS)

    @staticmethod
    def _normalize_text(text: str) -> str:
        return re.sub(r"\s+", " ", (text or "").strip().lower())

    # =========================================================================
    # Structured Memories Operations (Save, Retrieve, Update, Search, Delete)
    # =========================================================================
    def save_memory(
        self,
        content: str,
        category: str = "context",
        importance: int = 2,
        source: str = "user",
    ) -> Tuple[bool, str, Optional[int]]:
        """
        Saves a non-sensitive memory item with duplicate prevention.
        Returns: (saved: bool, message: str, memory_id: Optional[int])
        """
        cleaned = (content or "").strip()
        if not cleaned:
            return False, "Empty memory content cannot be saved.", None

        if self.contains_sensitive_data(cleaned):
            logger.warning("Blocked attempt to store sensitive credential data in memory.")
            return False, "Security policy forbids storing passwords, tokens, or API keys in memory.", None

        norm = self._normalize_text(cleaned)
        now = datetime.now().isoformat()

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, content FROM memories WHERE normalized_hash = ?", (norm,))
            existing = cursor.fetchone()
            if existing:
                cursor.execute(
                    "UPDATE memories SET updated_at = ?, importance = MAX(importance, ?) WHERE id = ?",
                    (now, importance, existing["id"]),
                )
                conn.commit()
                return True, "Memory already exists and was refreshed.", existing["id"]

            cursor.execute(
                """
                INSERT INTO memories (user_id, category, content, normalized_hash, importance, source, created_at, updated_at)
                VALUES (1, ?, ?, ?, ?, ?, ?, ?)
                """,
                (category.strip().lower(), cleaned, norm, importance, source, now, now),
            )
            conn.commit()
            return True, "Memory saved.", cursor.lastrowid

    def retrieve_relevant_memories(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        """
        Retrieves ONLY relevant memories matching the query (plus high-importance user preferences),
        avoiding sending the entire permanent memory database on every API call.
        """
        if not config.MEMORY_ENABLED:
            return []

        tokens = [t for t in re.findall(r"[a-zA-Z0-9]{3,}", (query or "").lower()) if t not in {"the", "and", "for", "with", "that", "this", "what", "jarvis"}]

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, category, content, importance, updated_at FROM memories ORDER BY importance DESC, updated_at DESC LIMIT 100")
            rows = [dict(r) for r in cursor.fetchall()]

            cursor.execute("SELECT pref_key, pref_value, category, updated_at FROM preferences ORDER BY updated_at DESC LIMIT 50")
            prefs = [dict(r) for r in cursor.fetchall()]

        scored: List[Tuple[float, Dict[str, Any]]] = []
        for row in rows:
            content_lower = row["content"].lower()
            overlap = sum(1 for tok in tokens if tok in content_lower)
            if overlap > 0 or row["category"] == "preference" or row["importance"] >= 3:
                score = overlap * 3.0 + row["importance"] * 0.8
                scored.append((score, row))

        for pref in prefs:
            pref_text = f"{pref['pref_key'].replace('_', ' ')}: {pref['pref_value']}"
            pref_lower = pref_text.lower()
            overlap = sum(1 for tok in tokens if tok in pref_lower)
            if overlap > 0 or pref["category"] in ("preference", "appearance", "language", "voice"):
                score = overlap * 2.5 + 1.5
                scored.append((score, {"id": None, "category": pref["category"], "content": pref_text, "importance": 2, "updated_at": pref["updated_at"]}))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [item[1] for item in scored[:limit]]

    def get_all_memories(self, limit: int = 100) -> List[Dict[str, Any]]:
        """Returns stored long-term memories ordered by most recent."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, category, content, importance, source, created_at, updated_at FROM memories ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            )
            return [dict(r) for r in cursor.fetchall()]

    def search_memories(self, query: str, limit: int = 25) -> List[Dict[str, Any]]:
        """Searches memories by substring match."""
        q = f"%{(query or '').strip()}%"
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, category, content, importance, source, created_at, updated_at FROM memories WHERE content LIKE ? OR category LIKE ? ORDER BY updated_at DESC LIMIT ?",
                (q, q, limit),
            )
            return [dict(r) for r in cursor.fetchall()]

    def update_memory(self, memory_id: int, content: str, category: Optional[str] = None) -> bool:
        """Updates an existing memory record."""
        if self.contains_sensitive_data(content):
            return False
        norm = self._normalize_text(content)
        now = datetime.now().isoformat()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if category is not None:
                cursor.execute(
                    "UPDATE memories SET content = ?, normalized_hash = ?, category = ?, updated_at = ? WHERE id = ?",
                    (content.strip(), norm, category.strip().lower(), now, memory_id),
                )
            else:
                cursor.execute(
                    "UPDATE memories SET content = ?, normalized_hash = ?, updated_at = ? WHERE id = ?",
                    (content.strip(), norm, now, memory_id),
                )
            conn.commit()
            return cursor.rowcount > 0

    def delete_memory(self, memory_id: int) -> bool:
        """Deletes a specific memory by ID."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            conn.commit()
            return cursor.rowcount > 0

    # =========================================================================
    # Export / Import Memory
    # =========================================================================
    def export_memory(self, file_path: Optional[str] = None) -> str:
        """Exports preferences, memories, tasks, and notes to JSON string (and optional file)."""
        payload = {
            "exported_at": datetime.now().isoformat(),
            "schema_version": self.CURRENT_SCHEMA_VERSION,
            "preferences": self.get_all_preferences(),
            "memories": self.get_all_memories(limit=1000),
            "tasks": self.get_all_tasks(limit=500),
            "reminders": self.get_all_reminders(limit=500),
            "notes": self.get_all_notes(limit=500),
        }
        serialized = json.dumps(payload, indent=2, ensure_ascii=False)
        if file_path:
            Path(file_path).write_text(serialized, encoding="utf-8")
        return serialized

    def import_memory(self, json_or_path: str) -> Tuple[int, int]:
        """
        Imports preferences and memories from a JSON string or file path.
        Enforces sensitive-data filtering and duplicate suppression.
        Returns: (imported_count, skipped_count)
        """
        raw = json_or_path
        p = Path(json_or_path)
        if len(json_or_path) < 260 and p.exists() and p.is_file():
            raw = p.read_text(encoding="utf-8")

        data = json.loads(raw)
        imported = 0
        skipped = 0

        for pref in data.get("preferences", []):
            k = pref.get("key") or pref.get("pref_key")
            v = pref.get("value") or pref.get("pref_value")
            cat = pref.get("category", "general")
            if k and v and self.set_preference(k, v, category=cat):
                imported += 1
            else:
                skipped += 1

        for mem in data.get("memories", []):
            content = mem.get("content", "")
            cat = mem.get("category", "context")
            imp = int(mem.get("importance", 2))
            ok, _, _ = self.save_memory(content, category=cat, importance=imp, source="import")
            if ok:
                imported += 1
            else:
                skipped += 1

        return imported, skipped

    # =========================================================================
    # Conversation Sessions & Messages
    # =========================================================================
    def create_conversation_session(self, session_uid: str, title: str = "Active Session") -> int:
        now = datetime.now().isoformat()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR IGNORE INTO conversation_sessions (session_uid, title, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (session_uid, title, now, now),
            )
            cursor.execute("SELECT id FROM conversation_sessions WHERE session_uid = ?", (session_uid,))
            row = cursor.fetchone()
            conn.commit()
            return row["id"]

    def add_message(self, session_uid: str, role: str, content: str, response_id: Optional[str] = None):
        now = datetime.now().isoformat()
        conv_id = self.create_conversation_session(session_uid)
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO messages (conversation_id, role, content, response_id, created_at) VALUES (?, ?, ?, ?, ?)",
                (conv_id, role, content, response_id, now),
            )
            if response_id:
                cursor.execute(
                    "UPDATE conversation_sessions SET last_response_id = ?, updated_at = ? WHERE id = ?",
                    (response_id, now, conv_id),
                )
            conn.commit()

    def get_last_response_id(self, session_uid: str) -> Optional[str]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT last_response_id FROM conversation_sessions WHERE session_uid = ?", (session_uid,))
            row = cursor.fetchone()
            return row["last_response_id"] if row else None

    def clear_conversation_history(self):
        """Clears temporary conversation history (messages, conversations, sessions) without erasing preferences/memories."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM conversations")
            cursor.execute("DELETE FROM messages")
            cursor.execute("DELETE FROM conversation_sessions")
            conn.commit()

    # =========================================================================
    # Legacy Conversation Logs (Backwards Compatible)
    # =========================================================================
    def log_conversation(self, speaker: str, message: str):
        """Records a message in conversation history."""
        now = datetime.now().isoformat()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO conversations (timestamp, speaker, message) VALUES (?, ?, ?)",
                (now, speaker, message),
            )
            conn.commit()

    def get_recent_conversations(self, limit: int = 6) -> List[Dict[str, str]]:
        """Retrieves recent conversation context."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT speaker, message FROM conversations ORDER BY id DESC LIMIT ?",
                (limit,),
            )
            rows = cursor.fetchall()
            return [
                {
                    "role": "assistant" if row["speaker"] == config.ASSISTANT_NAME else "user",
                    "content": row["message"],
                }
                for row in reversed(rows)
            ]

    def log_action(self, command: str, action_type: str, status: str, details: str = ""):
        """Logs an action executed by JARVIS."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO command_logs (timestamp, command, action_type, status, details) VALUES (?, ?, ?, ?, ?)",
                (datetime.now().isoformat(), command, action_type, status, details),
            )
            conn.commit()

    # =========================================================================
    # Controlled Long-Term Preferences (Synced to both preferences & user_preferences)
    # =========================================================================
    def set_preference(self, key: str, value: str, category: str = "general") -> bool:
        """
        Saves a user preference or fact.
        Rejects and blocks storing passwords, tokens, API keys, or financial credentials.
        """
        combined = f"{key} {value}".lower()
        if self.contains_sensitive_data(combined):
            logger.warning("Rejected storing sensitive credential in user preferences.")
            return False

        clean_key = key.strip().lower()
        clean_val = value.strip()
        clean_cat = category.strip().lower()
        now = datetime.now().isoformat()

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO user_preferences (key, value, category, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, category=excluded.category, updated_at=excluded.updated_at
                """,
                (clean_key, clean_val, clean_cat, now),
            )
            cursor.execute(
                """
                INSERT INTO preferences (user_id, category, pref_key, pref_value, created_at, updated_at)
                VALUES (1, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, pref_key) DO UPDATE SET pref_value=excluded.pref_value, category=excluded.category, updated_at=excluded.updated_at
                """,
                (clean_cat, clean_key, clean_val, now, now),
            )
            conn.commit()
            return True

    def get_preference(self, key: str) -> Optional[str]:
        """Retrieves a specific user preference."""
        clean_key = key.strip().lower()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT pref_value FROM preferences WHERE user_id = 1 AND pref_key = ?", (clean_key,))
            row = cursor.fetchone()
            if row:
                return row["pref_value"]
            cursor.execute("SELECT value FROM user_preferences WHERE key = ?", (clean_key,))
            row = cursor.fetchone()
            return row["value"] if row else None

    def get_all_preferences(self) -> List[Dict[str, str]]:
        """Returns all stored harmless user preferences."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT pref_key AS key, pref_value AS value, category, updated_at FROM preferences WHERE user_id = 1 ORDER BY pref_key"
            )
            return [dict(row) for row in cursor.fetchall()]

    def delete_preference(self, key: str) -> bool:
        """Removes a specific preference."""
        clean_key = key.strip().lower()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM user_preferences WHERE key = ?", (clean_key,))
            c1 = cursor.rowcount
            cursor.execute("DELETE FROM preferences WHERE user_id = 1 AND pref_key = ?", (clean_key,))
            c2 = cursor.rowcount
            conn.commit()
            return (c1 + c2) > 0

    def clear_all_memory(self):
        """Clears all long-term user memories and preferences."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM user_preferences")
            cursor.execute("DELETE FROM preferences")
            cursor.execute("DELETE FROM memories")
            conn.commit()

    # =========================================================================
    # Application Settings Persistence
    # =========================================================================
    def set_setting(self, key: str, value: Any) -> None:
        now = datetime.now().isoformat()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO application_settings (setting_key, setting_value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value, updated_at=excluded.updated_at
                """,
                (key.strip(), str(value), now),
            )
            conn.commit()

    def get_setting(self, key: str, default: Optional[str] = None) -> Optional[str]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT setting_value FROM application_settings WHERE setting_key = ?", (key.strip(),))
            row = cursor.fetchone()
            return row["setting_value"] if row else default

    def get_all_settings(self) -> Dict[str, str]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT setting_key, setting_value FROM application_settings")
            return {row["setting_key"]: row["setting_value"] for row in cursor.fetchall()}

    # =========================================================================
    # Tasks & Reminders System
    # =========================================================================
    def add_task(self, title: str, task_type: str = "task", due_at: Optional[datetime] = None) -> int:
        now = datetime.now().isoformat()
        due_str = due_at.isoformat() if due_at else None
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO tasks (user_id, title, task_type, due_at, status, created_at, updated_at) VALUES (1, ?, ?, ?, 'PENDING', ?, ?)",
                (title.strip(), task_type, due_str, now, now),
            )
            conn.commit()
            return cursor.lastrowid

    def get_all_tasks(self, limit: int = 25) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, title, task_type, due_at, status, created_at FROM tasks ORDER BY id DESC LIMIT ?", (limit,))
            return [dict(r) for r in cursor.fetchall()]

    def complete_task(self, task_id: int) -> bool:
        now = datetime.now().isoformat()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE tasks SET status = 'COMPLETED', updated_at = ? WHERE id = ?", (now, task_id))
            conn.commit()
            return cursor.rowcount > 0

    def add_reminder(self, reminder_text: str, target_time: datetime) -> int:
        """Adds a new reminder (stored in reminders and tasks)."""
        now = datetime.now().isoformat()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO reminders (reminder_text, target_time, status, created_at) VALUES (?, ?, 'PENDING', ?)",
                (reminder_text.strip(), target_time.isoformat(), now),
            )
            rem_id = cursor.lastrowid
            cursor.execute(
                "INSERT INTO tasks (user_id, title, task_type, due_at, status, created_at, updated_at) VALUES (1, ?, 'reminder', ?, 'PENDING', ?, ?)",
                (reminder_text.strip(), target_time.isoformat(), now, now),
            )
            conn.commit()
            return rem_id

    def get_pending_reminders(self) -> List[Dict[str, Any]]:
        """Returns all pending reminders."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, reminder_text, target_time FROM reminders WHERE status = 'PENDING' ORDER BY target_time ASC")
            return [dict(row) for row in cursor.fetchall()]

    def mark_reminder_completed(self, reminder_id: int):
        """Marks a reminder as completed."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE reminders SET status = 'COMPLETED' WHERE id = ?", (reminder_id,))
            conn.commit()

    def get_all_reminders(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Returns recent reminders."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, reminder_text, target_time, status FROM reminders ORDER BY id DESC LIMIT ?", (limit,))
            return [dict(row) for row in cursor.fetchall()]

    def delete_reminder(self, reminder_id: int) -> bool:
        """Deletes a reminder by ID."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))
            conn.commit()
            return cursor.rowcount > 0

    # =========================================================================
    # Voice Notes System
    # =========================================================================
    def add_note(self, title: str, content: str) -> int:
        """Saves a new note in database and local Notes folder."""
        created_at = datetime.now().isoformat()
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO notes (title, content, created_at) VALUES (?, ?, ?)",
                (title.strip(), content.strip(), created_at),
            )
            conn.commit()
            note_id = cursor.lastrowid

        try:
            safe_title = "".join(c for c in title if c.isalnum() or c in (" ", "_", "-")).strip() or f"note_{note_id}"
            file_path = config.NOTES_DIR / f"{safe_title}.txt"
            file_path.write_text(f"Title: {title}\nDate: {created_at}\n\n{content}", encoding="utf-8")
        except Exception:
            pass

        return note_id

    def get_all_notes(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Returns recent notes."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, title, content, created_at FROM notes ORDER BY id DESC LIMIT ?", (limit,))
            return [dict(row) for row in cursor.fetchall()]

    def delete_note(self, note_id: int) -> bool:
        """Deletes a note by ID."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM notes WHERE id = ?", (note_id,))
            conn.commit()
            return cursor.rowcount > 0
