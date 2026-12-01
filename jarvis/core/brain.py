"""
jarvis/core/brain.py
AI Brain interface powered by xAI Grok Responses API (GrokService).
Handles natural language reasoning, math utilities, and transparent error reporting.
"""

import math
import re
from typing import Callable, Dict, List, Optional
import config
from jarvis.core.error_handler import JarvisError
from jarvis.services.grok_service import GrokService, CONN_CONNECTED


class AIBrain:
    """Provides Grok AI intelligence and local deterministic utilities for JARVIS."""

    def __init__(self, memory_manager=None):
        self.memory = memory_manager
        self.grok = GrokService(memory_manager=memory_manager)
        self.provider = config.AI_PROVIDER
        self.model = config.XAI_MODEL

    def bind_memory(self, memory_manager) -> None:
        self.memory = memory_manager
        self.grok.memory = memory_manager

    def get_connection_status(self) -> str:
        return self.grok.connection_status

    def ask(
        self,
        prompt: str,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        on_delta: Optional[Callable[[str], None]] = None,
        voice_concise: bool = True,
    ) -> str:
        """
        Routes the user prompt to xAI Grok Responses API.
        Uses fast deterministic evaluation for pure arithmetic expressions,
        and honestly reports API/credential/connectivity issues without faking answers.
        """
        if not prompt or not prompt.strip():
            return f"How may I assist you, {config.USER_NAME}?"

        cleaned = prompt.strip()

        # 1. Instant local arithmetic if purely a math calculation
        math_ans = self._calculate_math(cleaned.lower())
        if math_ans:
            return math_ans

        # 2. Primary Intelligence: xAI Grok Responses API
        if self.grok.is_configured():
            try:
                return self.grok.ask(
                    cleaned,
                    conversation_history=conversation_history,
                    voice_concise=voice_concise,
                    on_delta=on_delta,
                )
            except JarvisError as err:
                return err.user_message

        # 3. Unconfigured API key: handle simple persona greetings or prompt user clearly
        lower = cleaned.lower()
        if any(w in lower for w in ["good morning", "good afternoon", "good evening", "hello", "hi", "hey jarvis"]):
            return f"Good day, {config.USER_NAME}. All local systems are operational, though my Grok AI key is not configured yet."

        return (
            f"My xAI Grok API key is not configured yet, {config.USER_NAME}. "
            f"Please add your XAI_API_KEY in Settings under Security & Credentials to enable full AI intelligence."
        )

    def _calculate_math(self, text: str) -> Optional[str]:
        """Evaluates simple arithmetic expressions safely without executing arbitrary code."""
        expr = text.replace("plus", "+").replace("minus", "-").replace("multiplied by", "*")
        expr = expr.replace("into", "*").replace("times", "*").replace("divided by", "/").replace("over", "/")
        expr = expr.replace("calculate", "").replace("what is", "").replace("solve", "").replace("kitna hota hai", "")

        pct_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:%|percent)\s+of\s+(\d+(?:\.\d+)?)", expr)
        if pct_match:
            p, val = float(pct_match.group(1)), float(pct_match.group(2))
            res = (p / 100.0) * val
            return f"{p:g}% of {val:g} is {res:g}."

        # Only evaluate strictly numeric arithmetic expressions (no letters)
        stripped = expr.strip().rstrip("?.!")
        if re.fullmatch(r"[0-9\+\-\*\/\.\(\)\s]+", stripped) and any(op in stripped for op in ["+", "-", "*", "/"]):
            try:
                result = eval(stripped, {"__builtins__": None}, {"math": math})
                if isinstance(result, (int, float)):
                    return f"The answer is {result:g}."
            except Exception:
                pass
        return None
