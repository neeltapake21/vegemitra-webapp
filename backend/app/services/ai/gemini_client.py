"""Google Gemini API client wrapper built on official google-genai Python SDK.

Security rules:
- API key read strictly from backend Settings (never exposed to React/Vite or logs).
- Handles missing keys, timeouts, and API failures gracefully via deterministic fallback.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from ...config import get_settings

logger = logging.getLogger("vegmitra.ai.gemini")


class GeminiClientManager:
    def __init__(self) -> None:
        self.total_requests: int = 0
        self.successful_requests: int = 0
        self.failed_requests: int = 0
        self.total_tokens_used: int = 0
        self.last_request_at: Optional[str] = None
        self.last_success_at: Optional[str] = None
        self.last_error: Optional[str] = None
        self._startup_validated: bool = False

    def validate_startup(self) -> Dict[str, Any]:
        settings = get_settings()
        self._startup_validated = True
        status = self.get_status()
        logger.info(
            "Gemini config validated: configured=%s enabled=%s model=%s default_mode=%s",
            status["configured"],
            status["enabled"],
            status["model"],
            settings.default_operating_mode,
        )
        return status

    def get_status(self) -> Dict[str, Any]:
        settings = get_settings()
        sdk_available = False
        try:
            import google.genai  # noqa: F401
            sdk_available = True
        except Exception:
            sdk_available = False

        # Estimated rough cost assuming flash pricing (~$0.0001 / 1k tokens) when tokens tracked
        est_cost_usd = round((self.total_tokens_used / 1000.0) * 0.0001, 6)
        return {
            "sdk_installed": sdk_available,
            "configured": settings.is_gemini_configured,
            "enabled": settings.is_gemini_enabled,
            "connection_status": (
                "connected"
                if (settings.is_gemini_configured and settings.is_gemini_enabled and sdk_available and not self.last_error)
                else ("degraded_error" if (settings.is_gemini_configured and self.last_error) else "fallback_unconfigured")
            ),
            "model": settings.GEMINI_MODEL,
            "timeout_seconds": settings.GEMINI_REQUEST_TIMEOUT_SECONDS,
            "total_requests": self.total_requests,
            "successful_requests": self.successful_requests,
            "failed_requests": self.failed_requests,
            "total_tokens_used": self.total_tokens_used,
            "estimated_cost_usd": est_cost_usd,
            "last_request_at": self.last_request_at,
            "last_success_at": self.last_success_at,
            "last_error": self.last_error,
        }

    def _build_client(self):
        from google import genai
        from google.genai import types

        settings = get_settings()
        return genai.Client(
            api_key=settings.GEMINI_API_KEY,
            http_options=types.HttpOptions(timeout=settings.GEMINI_REQUEST_TIMEOUT_SECONDS * 1000),
        )

    def generate_text(
        self,
        system_instruction: str,
        prompt: str,
        temperature: float = 0.2,
    ) -> Dict[str, Any]:
        """Run single structured text generation call; never raises on network/auth failure."""
        settings = get_settings()
        if not (settings.is_gemini_configured and settings.is_gemini_enabled):
            return {
                "used_gemini": False,
                "text": None,
                "model": settings.GEMINI_MODEL,
                "tokens_used": 0,
                "latency_ms": 0,
                "error": None,
            }

        self.total_requests += 1
        self.last_request_at = datetime.now(timezone.utc).isoformat()
        t0 = time.perf_counter()
        try:
            from google.genai import types

            client = self._build_client()
            resp = client.models.generate_content(
                model=settings.GEMINI_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    temperature=temperature,
                ),
            )
            tokens = 0
            if getattr(resp, "usage_metadata", None):
                tokens = int(getattr(resp.usage_metadata, "total_token_count", 0) or 0)
            self.total_tokens_used += tokens
            self.successful_requests += 1
            self.last_success_at = datetime.now(timezone.utc).isoformat()
            self.last_error = None
            return {
                "used_gemini": True,
                "text": (resp.text or "").strip(),
                "model": settings.GEMINI_MODEL,
                "tokens_used": tokens,
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "error": None,
            }
        except Exception as exc:
            err_msg = f"{type(exc).__name__}: {str(exc)[:180]}"
            self.failed_requests += 1
            self.last_error = err_msg
            return {
                "used_gemini": False,
                "text": None,
                "model": settings.GEMINI_MODEL,
                "tokens_used": 0,
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "error": err_msg,
            }

    def generate_with_tools(
        self,
        system_instruction: str,
        prompt: str,
        tool_declarations: List[Dict[str, Any]],
        on_tool_call: Callable[[str, Dict[str, Any]], Dict[str, Any]],
        max_rounds: int = 3,
    ) -> Dict[str, Any]:
        """Structured function-calling loop where backend executes & validates every tool call."""
        settings = get_settings()
        if not (settings.is_gemini_configured and settings.is_gemini_enabled):
            return {
                "used_gemini": False,
                "text": None,
                "tool_calls": [],
                "model": settings.GEMINI_MODEL,
                "tokens_used": 0,
                "latency_ms": 0,
                "error": None,
            }

        self.total_requests += 1
        self.last_request_at = datetime.now(timezone.utc).isoformat()
        t0 = time.perf_counter()
        executed_tools: List[Dict[str, Any]] = []
        tokens_sum = 0
        try:
            from google.genai import types

            client = self._build_client()
            fn_decls = [
                types.FunctionDeclaration(
                    name=td["name"],
                    description=td["description"],
                    parameters_json_schema=td["parameters"],
                )
                for td in tool_declarations
            ]
            config = types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=0.2,
                tools=[types.Tool(function_declarations=fn_decls)] if fn_decls else None,
            )

            contents: Any = [prompt]
            final_text = ""
            for _ in range(max_rounds):
                resp = client.models.generate_content(
                    model=settings.GEMINI_MODEL,
                    contents=contents,
                    config=config,
                )
                if getattr(resp, "usage_metadata", None):
                    tokens_sum += int(getattr(resp.usage_metadata, "total_token_count", 0) or 0)

                calls = getattr(resp, "function_calls", None) or []
                if not calls:
                    final_text = (resp.text or "").strip()
                    break

                # Append model turn and validate/execute every requested tool call via backend handler
                if resp.candidates and resp.candidates[0].content:
                    contents.append(resp.candidates[0].content)
                tool_parts = []
                for fc in calls:
                    fname = fc.name
                    fargs = dict(fc.args or {})
                    outcome = on_tool_call(fname, fargs)
                    executed_tools.append({"name": fname, "args": fargs, "result": outcome})
                    tool_parts.append(
                        types.Part.from_function_response(name=fname, response=outcome)
                    )
                contents.append(types.Content(role="tool", parts=tool_parts))

            self.total_tokens_used += tokens_sum
            self.successful_requests += 1
            self.last_success_at = datetime.now(timezone.utc).isoformat()
            self.last_error = None
            return {
                "used_gemini": True,
                "text": final_text,
                "tool_calls": executed_tools,
                "model": settings.GEMINI_MODEL,
                "tokens_used": tokens_sum,
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "error": None,
            }
        except Exception as exc:
            err_msg = f"{type(exc).__name__}: {str(exc)[:180]}"
            self.failed_requests += 1
            self.last_error = err_msg
            return {
                "used_gemini": False,
                "text": None,
                "tool_calls": executed_tools,
                "model": settings.GEMINI_MODEL,
                "tokens_used": tokens_sum,
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "error": err_msg,
            }

    def analyze_packaging_image(self, image_bytes: bytes, mime_type: str, order_code: str) -> Dict[str, Any]:
        """Advisory-only multimodal inspection helper for packaging photos (never certifies food safety)."""
        settings = get_settings()
        if not (settings.is_gemini_configured and settings.is_gemini_enabled):
            return {
                "used_gemini": False,
                "advisory_note": "Gemini API not configured; manual 7-point human quality check required.",
                "disclaimer": "AI visual check is advisory only and never replaces human hygiene inspection.",
            }
        self.total_requests += 1
        self.last_request_at = datetime.now(timezone.utc).isoformat()
        try:
            from google.genai import types

            client = self._build_client()
            resp = client.models.generate_content(
                model=settings.GEMINI_MODEL,
                contents=[
                    types.Part.from_bytes(data=image_bytes, mime_type=mime_type or "image/jpeg"),
                    f"Inspect this fresh-cut vegetable packaging photo for order {order_code}. Comment briefly on seal visibility, cleanliness, and label readability. Never claim official food safety certification.",
                ],
            )
            tokens = int(getattr(getattr(resp, "usage_metadata", None), "total_token_count", 0) or 0)
            self.total_tokens_used += tokens
            self.successful_requests += 1
            self.last_success_at = datetime.now(timezone.utc).isoformat()
            self.last_error = None
            return {
                "used_gemini": True,
                "advisory_note": (resp.text or "").strip(),
                "disclaimer": "Advisory observation only — food safety must always be confirmed by human partner checklist.",
                "tokens_used": tokens,
            }
        except Exception as exc:
            self.failed_requests += 1
            self.last_error = f"{type(exc).__name__}: {str(exc)[:180]}"
            return {
                "used_gemini": False,
                "advisory_note": "Visual AI assist temporarily unavailable; rely on mandatory 7-point human verification.",
                "disclaimer": "AI visual check never replaces human hygiene inspection.",
            }


gemini_client = GeminiClientManager()
