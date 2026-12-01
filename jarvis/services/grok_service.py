"""
jarvis/services/grok_service.py
Dedicated xAI Grok API Service using the official Responses API (POST /v1/responses).
Supports synchronous & asynchronous requests, SSE streaming, previous_response_id
conversation chaining, selective relevant memory injection, connection status tracking,
and centralized error handling with bounded exponential backoff.
"""

import json
import time
import uuid
from datetime import datetime
from typing import Any, Callable, Dict, Generator, AsyncGenerator, List, Optional, Tuple
import httpx

import config
from jarvis.core.credential_manager import CredentialManager
from jarvis.core.error_handler import ErrorHandler, JarvisError, logger, sanitize_message

try:
    import truststore
    truststore.inject_into_ssl()
except Exception:
    pass


# Connection Status Constants
CONN_CONNECTED = "CONNECTED"
CONN_CONNECTING = "CONNECTING"
CONN_OFFLINE = "OFFLINE"
CONN_AUTH_ERROR = "AUTH_ERROR"
CONN_RATE_LIMITED = "RATE_LIMITED"
CONN_UNCONFIGURED = "UNCONFIGURED"
CONN_ERROR = "ERROR"


def build_jarvis_system_prompt(voice_concise: bool = True, relevant_memories: Optional[List[Dict[str, Any]]] = None) -> str:
    """
    Constructs the sophisticated JARVIS system prompt (Section 2) plus
    selectively retrieved relevant memories (never the full database).
    """
    now_str = datetime.now().strftime("%A, %B %d, %Y %I:%M %p")
    brevity_rule = (
        "Keep everyday answers concise and conversational (typically 1-3 natural sentences suitable for voice), "
        "unless the user explicitly asks for a detailed explanation, code, or step-by-step breakdown."
        if voice_concise
        else "Provide clear, well-structured answers matching the requested level of detail."
    )

    lines = [
        f"You are {config.ASSISTANT_NAME}, an advanced, intelligent, calm, and sophisticated personal AI desktop assistant for Windows.",
        f"Address the user as {config.USER_NAME} when natural and appropriate.",
        f"Current local date and time: {now_str}.",
        "Personality & Behaviour Rules:",
        "- Calm, confident, polite, respectful, and conversational—never robotic or childish.",
        f"- {brevity_rule}",
        "- Understand incomplete sentences, natural commands, and multi-turn conversational context.",
        "- Avoid repeating information already given in the conversation.",
        "- Ask a concise clarifying question if a user request is ambiguous.",
        "- NEVER pretend an action succeeded when it failed, and NEVER fabricate system diagnostics or unprovided information.",
        "- For sensitive desktop actions (file deletion, system power, unknown executables), require explicit user confirmation.",
    ]

    if relevant_memories:
        lines.append("\nRelevant User Context & Preferences (use subtly when helpful):")
        for mem in relevant_memories[:6]:
            content = str(mem.get("content", "")).strip()
            cat = str(mem.get("category", "context"))
            if content:
                lines.append(f"- [{cat}] {content}")

    return "\n".join(lines)


class GrokService:
    """Client service for xAI's official Responses API (POST /v1/responses)."""

    def __init__(self, memory_manager=None):
        self.memory = memory_manager
        self.base_url = config.XAI_BASE_URL
        self.model = config.XAI_MODEL
        self.timeout = config.XAI_TIMEOUT_SECONDS
        self.max_output_tokens = config.XAI_MAX_OUTPUT_TOKENS
        self.temperature = config.XAI_TEMPERATURE
        self.streaming = config.XAI_STREAMING
        self.max_retries = config.XAI_MAX_RETRIES

        self.session_uid = f"session_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        self.last_response_id: Optional[str] = None
        self.connection_status: str = CONN_UNCONFIGURED if not self._get_api_key() else CONN_CONNECTING
        self.last_error: Optional[str] = None
        self._status_listeners: List[Callable[[str, Optional[str]], None]] = []

    def add_status_listener(self, callback: Callable[[str, Optional[str]], None]) -> None:
        if callback not in self._status_listeners:
            self._status_listeners.append(callback)

    def _set_status(self, status: str, detail: Optional[str] = None) -> None:
        self.connection_status = status
        self.last_error = sanitize_message(detail) if detail else None
        for cb in list(self._status_listeners):
            try:
                cb(status, self.last_error)
            except Exception:
                pass

    @staticmethod
    def _get_api_key() -> Optional[str]:
        return CredentialManager.get_xai_api_key()

    def is_configured(self) -> bool:
        return self._get_api_key() is not None

    def configure(
        self,
        model: Optional[str] = None,
        max_output_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        streaming: Optional[bool] = None,
        timeout: Optional[float] = None,
    ) -> None:
        """Updates runtime model and request parameters without modifying code."""
        if model:
            self.model = model.strip()
            config.XAI_MODEL = self.model
            config.AI_MODEL = self.model
        if max_output_tokens is not None:
            self.max_output_tokens = int(max_output_tokens)
            config.XAI_MAX_OUTPUT_TOKENS = self.max_output_tokens
        if temperature is not None:
            self.temperature = float(temperature)
            config.XAI_TEMPERATURE = self.temperature
        if streaming is not None:
            self.streaming = bool(streaming)
            config.XAI_STREAMING = self.streaming
        if timeout is not None:
            self.timeout = float(timeout)
            config.XAI_TIMEOUT_SECONDS = self.timeout

    def reset_conversation(self) -> None:
        """Starts a fresh Responses API conversation chain."""
        self.last_response_id = None
        self.session_uid = f"session_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"

    def _build_headers(self) -> Dict[str, str]:
        api_key = self._get_api_key()
        if not api_key:
            self._set_status(CONN_UNCONFIGURED, "XAI_API_KEY is not configured.")
            raise JarvisError(
                "UNCONFIGURED",
                f"My xAI API key is not configured yet, {config.USER_NAME}. Please add your XAI API key in Settings.",
            )
        return {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _build_payload(
        self,
        prompt: str,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        stream: bool = False,
        voice_concise: bool = True,
        extra_context: Optional[str] = None,
    ) -> Dict[str, Any]:
        relevant_memories = (
            self.memory.retrieve_relevant_memories(prompt, limit=5) if self.memory else []
        )
        system_prompt = build_jarvis_system_prompt(
            voice_concise=voice_concise,
            relevant_memories=relevant_memories,
        )
        if extra_context:
            system_prompt += f"\n\nAdditional Context:\n{extra_context}"

        input_items: List[Dict[str, str]] = []
        if not self.last_response_id:
            input_items.append({"role": "system", "content": system_prompt})
            if conversation_history:
                for msg in conversation_history[-6:]:
                    role = msg.get("role", "user")
                    content = msg.get("content", "")
                    if role in ("user", "assistant", "system") and content:
                        input_items.append({"role": role, "content": content})
        else:
            # Chaining via previous_response_id: only send instructions if memories/time updated + new turn
            pass

        input_items.append({"role": "user", "content": prompt})

        payload: Dict[str, Any] = {
            "model": self.model,
            "input": input_items,
            "max_output_tokens": self.max_output_tokens,
            "store": True,
            "stream": stream,
        }
        if self.last_response_id:
            payload["previous_response_id"] = self.last_response_id
            payload["instructions"] = system_prompt

        # Note: Some reasoning models (e.g. grok-4.7) support reasoning.effort;
        # temperature is included when supported by non-reasoning or standard models.
        if "4.7" not in self.model:
            payload["temperature"] = self.temperature

        return payload

    @staticmethod
    def _extract_text_from_response(data: Dict[str, Any]) -> str:
        """Extracts assistant text from xAI /v1/responses JSON payload."""
        if not isinstance(data, dict):
            return ""
        if isinstance(data.get("output_text"), str) and data["output_text"].strip():
            return data["output_text"].strip()

        parts: List[str] = []
        for item in data.get("output", []) or []:
            if item.get("type") == "message":
                for block in item.get("content", []) or []:
                    if block.get("type") in ("output_text", "text") and block.get("text"):
                        parts.append(block["text"])
        return "".join(parts).strip()

    @staticmethod
    def _should_retry_exception(exc: Exception) -> bool:
        if isinstance(exc, JarvisError):
            return exc.code in ("RATE_LIMIT", "SERVER_UNAVAILABLE", "TIMEOUT")
        return isinstance(exc, (httpx.TimeoutException, httpx.ConnectError, httpx.RemoteProtocolError))

    def _handle_http_error(self, status_code: int, body_text: str) -> JarvisError:
        code, user_msg = ErrorHandler.map_api_error(status_code=status_code, exc=Exception(body_text))
        if code == "AUTH_ERROR":
            self._set_status(CONN_AUTH_ERROR, f"HTTP {status_code}: Authentication failed")
        elif code == "RATE_LIMIT":
            self._set_status(CONN_RATE_LIMITED, f"HTTP {status_code}: Rate limit exceeded")
        elif code in ("NETWORK_UNAVAILABLE", "SERVER_UNAVAILABLE"):
            self._set_status(CONN_OFFLINE, f"HTTP {status_code}: Service unavailable")
        else:
            self._set_status(CONN_ERROR, f"HTTP {status_code}: {sanitize_message(body_text[:200])}")
        ErrorHandler.log_error("GrokService", f"HTTP {status_code}: {body_text[:300]}")
        return JarvisError(code, user_msg, body_text[:300])

    # =========================================================================
    # Synchronous Request & Streaming
    # =========================================================================
    def ask(
        self,
        prompt: str,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        voice_concise: bool = True,
        on_delta: Optional[Callable[[str], None]] = None,
        extra_context: Optional[str] = None,
    ) -> str:
        """
        Sends a prompt to POST /v1/responses (streaming if enabled and on_delta provided or streaming=True).
        Returns the full assistant text response, or raises JarvisError on unrecoverable error.
        """
        if self.streaming and on_delta is not None:
            chunks: List[str] = []
            for delta in self.stream_ask(
                prompt,
                conversation_history=conversation_history,
                voice_concise=voice_concise,
                extra_context=extra_context,
            ):
                chunks.append(delta)
                on_delta(delta)
            return "".join(chunks).strip()

        headers = self._build_headers()
        payload = self._build_payload(
            prompt,
            conversation_history=conversation_history,
            stream=False,
            voice_concise=voice_concise,
            extra_context=extra_context,
        )
        url = f"{self.base_url}/responses"
        self._set_status(CONN_CONNECTING)

        def _do_request() -> Dict[str, Any]:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(url, headers=headers, json=payload)
                if resp.status_code >= 400:
                    raise self._handle_http_error(resp.status_code, resp.text)
                return resp.json()

        try:
            data = ErrorHandler.retry_with_backoff(
                _do_request,
                max_retries=self.max_retries,
                should_retry=self._should_retry_exception,
            )
            resp_id = data.get("id")
            if resp_id:
                self.last_response_id = resp_id
            text = self._extract_text_from_response(data)
            if not text:
                raise JarvisError(
                    "INVALID_RESPONSE",
                    f"I received an empty response from the AI service, {config.USER_NAME}.",
                    "Missing output_text in /responses JSON",
                )
            self._set_status(CONN_CONNECTED)
            if self.memory:
                self.memory.add_message(self.session_uid, "user", prompt)
                self.memory.add_message(self.session_uid, "assistant", text, response_id=resp_id)
            return text
        except JarvisError:
            raise
        except Exception as exc:
            code, user_msg = ErrorHandler.map_api_error(exc=exc)
            self._set_status(CONN_OFFLINE if code == "NETWORK_UNAVAILABLE" else CONN_ERROR, str(exc))
            ErrorHandler.log_error("GrokService.ask", exc)
            raise JarvisError(code, user_msg, str(exc))

    def stream_ask(
        self,
        prompt: str,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        voice_concise: bool = True,
        extra_context: Optional[str] = None,
    ) -> Generator[str, None, None]:
        """Streams output text deltas from POST /v1/responses SSE stream."""
        headers = self._build_headers()
        headers["Accept"] = "text/event-stream"
        payload = self._build_payload(
            prompt,
            conversation_history=conversation_history,
            stream=True,
            voice_concise=voice_concise,
            extra_context=extra_context,
        )
        url = f"{self.base_url}/responses"
        self._set_status(CONN_CONNECTING)

        collected: List[str] = []
        completed_id: Optional[str] = None

        try:
            with httpx.Client(timeout=self.timeout) as client:
                with client.stream("POST", url, headers=headers, json=payload) as resp:
                    if resp.status_code >= 400:
                        body = resp.read().decode("utf-8", errors="ignore")
                        raise self._handle_http_error(resp.status_code, body)

                    self._set_status(CONN_CONNECTED)
                    for raw_line in resp.iter_lines():
                        if not raw_line or not raw_line.startswith("data:"):
                            continue
                        data_str = raw_line[5:].strip()
                        if data_str == "[DONE]":
                            break
                        try:
                            event = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue

                        ev_type = event.get("type", "")
                        if ev_type == "response.output_text.delta":
                            delta = event.get("delta", "")
                            if delta:
                                collected.append(delta)
                                yield delta
                        elif ev_type == "response.completed":
                            resp_obj = event.get("response", {}) or {}
                            completed_id = resp_obj.get("id") or event.get("response_id")
                            if not collected:
                                full_text = self._extract_text_from_response(resp_obj)
                                if full_text:
                                    collected.append(full_text)
                                    yield full_text
                        elif ev_type in ("response.failed", "error"):
                            err = event.get("error", {}) or {}
                            err_msg = err.get("message", "Streaming response failed")
                            raise JarvisError("API_ERROR", f"AI streaming failed, {config.USER_NAME}.", err_msg)

            if completed_id:
                self.last_response_id = completed_id
            full_reply = "".join(collected).strip()
            if self.memory and full_reply:
                self.memory.add_message(self.session_uid, "user", prompt)
                self.memory.add_message(self.session_uid, "assistant", full_reply, response_id=completed_id)

        except JarvisError:
            raise
        except Exception as exc:
            code, user_msg = ErrorHandler.map_api_error(exc=exc)
            self._set_status(CONN_OFFLINE if code == "NETWORK_UNAVAILABLE" else CONN_ERROR, str(exc))
            ErrorHandler.log_error("GrokService.stream_ask", exc)
            raise JarvisError(code, user_msg, str(exc))

    # =========================================================================
    # Asynchronous Request & Streaming
    # =========================================================================
    async def async_ask(
        self,
        prompt: str,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        voice_concise: bool = True,
        extra_context: Optional[str] = None,
    ) -> str:
        """Async version of ask() using httpx.AsyncClient."""
        headers = self._build_headers()
        payload = self._build_payload(
            prompt,
            conversation_history=conversation_history,
            stream=False,
            voice_concise=voice_concise,
            extra_context=extra_context,
        )
        url = f"{self.base_url}/responses"
        self._set_status(CONN_CONNECTING)

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(url, headers=headers, json=payload)
                if resp.status_code >= 400:
                    raise self._handle_http_error(resp.status_code, resp.text)
                data = resp.json()

            resp_id = data.get("id")
            if resp_id:
                self.last_response_id = resp_id
            text = self._extract_text_from_response(data)
            if not text:
                raise JarvisError("INVALID_RESPONSE", f"Empty response received, {config.USER_NAME}.")
            self._set_status(CONN_CONNECTED)
            if self.memory:
                self.memory.add_message(self.session_uid, "user", prompt)
                self.memory.add_message(self.session_uid, "assistant", text, response_id=resp_id)
            return text
        except JarvisError:
            raise
        except Exception as exc:
            code, user_msg = ErrorHandler.map_api_error(exc=exc)
            self._set_status(CONN_OFFLINE if code == "NETWORK_UNAVAILABLE" else CONN_ERROR, str(exc))
            ErrorHandler.log_error("GrokService.async_ask", exc)
            raise JarvisError(code, user_msg, str(exc))

    async def async_stream_ask(
        self,
        prompt: str,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        voice_concise: bool = True,
        extra_context: Optional[str] = None,
    ) -> AsyncGenerator[str, None]:
        """Async SSE streaming generator for POST /v1/responses."""
        headers = self._build_headers()
        headers["Accept"] = "text/event-stream"
        payload = self._build_payload(
            prompt,
            conversation_history=conversation_history,
            stream=True,
            voice_concise=voice_concise,
            extra_context=extra_context,
        )
        url = f"{self.base_url}/responses"
        self._set_status(CONN_CONNECTING)
        collected: List[str] = []
        completed_id: Optional[str] = None

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                async with client.stream("POST", url, headers=headers, json=payload) as resp:
                    if resp.status_code >= 400:
                        body = await resp.aread()
                        raise self._handle_http_error(resp.status_code, body.decode("utf-8", errors="ignore"))

                    self._set_status(CONN_CONNECTED)
                    async for raw_line in resp.aiter_lines():
                        if not raw_line or not raw_line.startswith("data:"):
                            continue
                        data_str = raw_line[5:].strip()
                        if data_str == "[DONE]":
                            break
                        try:
                            event = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue

                        ev_type = event.get("type", "")
                        if ev_type == "response.output_text.delta":
                            delta = event.get("delta", "")
                            if delta:
                                collected.append(delta)
                                yield delta
                        elif ev_type == "response.completed":
                            resp_obj = event.get("response", {}) or {}
                            completed_id = resp_obj.get("id") or event.get("response_id")

            if completed_id:
                self.last_response_id = completed_id
            full_reply = "".join(collected).strip()
            if self.memory and full_reply:
                self.memory.add_message(self.session_uid, "user", prompt)
                self.memory.add_message(self.session_uid, "assistant", full_reply, response_id=completed_id)
        except JarvisError:
            raise
        except Exception as exc:
            code, user_msg = ErrorHandler.map_api_error(exc=exc)
            self._set_status(CONN_OFFLINE if code == "NETWORK_UNAVAILABLE" else CONN_ERROR, str(exc))
            ErrorHandler.log_error("GrokService.async_stream_ask", exc)
            raise JarvisError(code, user_msg, str(exc))

    # =========================================================================
    # Diagnostics / Connection Verification
    # =========================================================================
    def test_connection(self) -> Tuple[bool, str]:
        """Tests live connectivity and credentials against xAI API without leaking secrets."""
        if not self.is_configured():
            self._set_status(CONN_UNCONFIGURED, "No XAI_API_KEY configured.")
            return False, "XAI_API_KEY is not configured. Add it in Security & Credentials."

        headers = self._build_headers()
        payload = {
            "model": self.model,
            "input": [{"role": "user", "content": "Respond with OK."}],
            "max_output_tokens": 16,
            "store": False,
            "stream": False,
        }
        start = time.monotonic()
        try:
            with httpx.Client(timeout=min(15.0, self.timeout)) as client:
                resp = client.post(f"{self.base_url}/responses", headers=headers, json=payload)
            elapsed_ms = int((time.monotonic() - start) * 1000)
            if resp.status_code >= 400:
                err = self._handle_http_error(resp.status_code, resp.text)
                return False, f"{err.code}: {err.user_message}"
            self._set_status(CONN_CONNECTED)
            return True, f"Connected to xAI ({self.model}) in {elapsed_ms} ms."
        except Exception as exc:
            code, user_msg = ErrorHandler.map_api_error(exc=exc)
            self._set_status(CONN_OFFLINE if code == "NETWORK_UNAVAILABLE" else CONN_ERROR, str(exc))
            return False, f"{code}: {user_msg}"
