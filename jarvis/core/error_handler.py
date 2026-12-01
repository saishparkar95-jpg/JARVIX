"""
jarvis/core/error_handler.py
Centralized error handling, secret-redacting logger, exponential backoff retry,
and user-friendly JARVIS diagnostic messaging.
"""

import logging
import re
import time
import random
from logging.handlers import RotatingFileHandler
from typing import Callable, TypeVar, Tuple, Optional, Any
import config

T = TypeVar("T")

# Patterns to redact before writing any log line or surfacing any diagnostic message
_SECRET_PATTERNS = [
    (re.compile(r"(Bearer\s+)[A-Za-z0-9_\-\.]+", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"(xai-)[A-Za-z0-9_\-]+", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"(sk-)[A-Za-z0-9_\-]+", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"(api[_-]?key\s*[=:]\s*)['\"]?[^\s'\"]+['\"]?", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"(authorization\s*[=:]\s*)['\"]?[^\n'\"]+['\"]?", re.IGNORECASE), r"\1[REDACTED]"),
]


def sanitize_message(text: Any) -> str:
    """Strips potential API keys, bearer tokens, and secrets from text."""
    s = str(text or "")
    for pattern, repl in _SECRET_PATTERNS:
        s = pattern.sub(repl, s)
    return s


class _SecretRedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = sanitize_message(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(sanitize_message(a) for a in record.args)
            elif isinstance(record.args, dict):
                record.args = {k: sanitize_message(v) for k, v in record.args.items()}
        return True


def _build_logger() -> logging.Logger:
    logger = logging.getLogger("jarvis")
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    logger.propagate = False

    log_file = config.LOGS_DIR / "jarvis.log"
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    try:
        file_handler = RotatingFileHandler(
            str(log_file), maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        file_handler.setFormatter(formatter)
        file_handler.addFilter(_SecretRedactingFilter())
        logger.addHandler(file_handler)
    except Exception:
        pass

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    stream_handler.addFilter(_SecretRedactingFilter())
    logger.addHandler(stream_handler)
    return logger


logger = _build_logger()


class JarvisError(Exception):
    """Base application exception with user-friendly message and error code."""

    def __init__(self, code: str, user_message: str, technical_detail: str = ""):
        self.code = code
        self.user_message = user_message
        self.technical_detail = sanitize_message(technical_detail)
        super().__init__(user_message)


class ErrorHandler:
    """Centralized error mapper, secure logger, and bounded retry utility."""

    @staticmethod
    def map_api_error(status_code: Optional[int] = None, exc: Optional[Exception] = None) -> Tuple[str, str]:
        """
        Maps HTTP status codes or network exceptions into (error_code, simple_user_message).
        Never exposes secrets or raw stack traces to the user.
        """
        msg = sanitize_message(str(exc or "")).lower()

        if status_code == 401 or status_code == 403 or "unauthorized" in msg or "invalid api key" in msg:
            return (
                "AUTH_ERROR",
                f"My AI service credentials were rejected, {config.USER_NAME}. Please verify your XAI API key in Settings.",
            )
        if status_code == 429 or "rate limit" in msg:
            return (
                "RATE_LIMIT",
                f"I'm currently receiving too many requests from the AI service, {config.USER_NAME}. Please try again shortly.",
            )
        if status_code == 404 or "model" in msg and ("not found" in msg or "unavailable" in msg):
            return (
                "MODEL_UNAVAILABLE",
                f"The selected AI model is currently unavailable, {config.USER_NAME}. You can switch models in Settings.",
            )
        if status_code and status_code >= 500:
            return (
                "SERVER_UNAVAILABLE",
                f"The AI service is temporarily unavailable, {config.USER_NAME}. Please try again in a moment.",
            )
        if "timeout" in msg or "timed out" in msg:
            return (
                "TIMEOUT",
                f"The AI service took too long to respond, {config.USER_NAME}. Please try again.",
            )
        if any(k in msg for k in ["connect", "network", "dns", "name or service", "socket", "offline"]):
            return (
                "NETWORK_UNAVAILABLE",
                f"I'm unable to connect to my AI service right now, {config.USER_NAME}. Please check your connection.",
            )
        return (
            "API_ERROR",
            f"I encountered a problem communicating with my AI service, {config.USER_NAME}.",
        )

    @staticmethod
    def log_error(context: str, exc: Any, level: str = "error") -> str:
        """Logs technical details securely (with secrets redacted) and returns sanitized detail."""
        clean = sanitize_message(exc)
        log_fn = getattr(logger, level, logger.error)
        log_fn(f"[{context}] {clean}")
        return clean

    @staticmethod
    def retry_with_backoff(
        fn: Callable[[], T],
        max_retries: int = 2,
        base_delay: float = 0.8,
        should_retry: Optional[Callable[[Exception], bool]] = None,
    ) -> T:
        """
        Executes `fn` with bounded exponential backoff on transient failures.
        Prevents infinite retry loops.
        """
        attempt = 0
        while True:
            try:
                return fn()
            except Exception as exc:
                if attempt >= max_retries or (should_retry and not should_retry(exc)):
                    raise
                delay = base_delay * (2 ** attempt) + random.uniform(0.05, 0.25)
                logger.warning(f"Transient failure (attempt {attempt + 1}/{max_retries}): {sanitize_message(exc)}. Retrying in {delay:.2f}s.")
                time.sleep(delay)
                attempt += 1
