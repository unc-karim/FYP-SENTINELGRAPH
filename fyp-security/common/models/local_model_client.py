"""Talk to a localhost llama.cpp endpoint without API keys or hosted SDKs."""

from typing import Any
from urllib.parse import urlsplit

import requests

from common.config.settings import ModelSettings
from common.logging.event_logger import EventLogger


class LocalModelClient:
    def __init__(self, settings: ModelSettings) -> None:
        parts = urlsplit(settings.base_url)
        if (parts.scheme != "http" or parts.hostname not in {"127.0.0.1", "::1"}
                or parts.username or parts.password or parts.query or parts.fragment
                or parts.path not in {"", "/"}):
            raise ValueError("The model endpoint must be an HTTP loopback IP without credentials")
        self.settings = settings
        self.base_url = settings.base_url.rstrip("/")
        self.session = requests.Session()
        self.session.trust_env = False

    def _request(self, method: str, route: str, **kwargs: Any) -> dict:
        response = self.session.request(method, self.base_url + route,
                                        timeout=self.settings.timeout_seconds,
                                        allow_redirects=False, **kwargs)
        if 300 <= response.status_code < 400:
            raise ValueError("Local model redirects are not allowed")
        response.raise_for_status()
        return response.json()

    def health(self) -> dict:
        return self._request("GET", "/health")

    def server_info(self) -> dict:
        models = self._request("GET", "/v1/models")
        if self.settings.name not in {model["id"] for model in models["data"]}:
            raise ValueError("Running server does not advertise the configured model alias")
        return {"models": models, "props": self._request("GET", "/props")}

    def chat(self, messages: list[dict], *, logger: EventLogger,
             tools: list[dict] | None = None, tool_choice: str = "auto",
             response_schema: dict | None = None, max_tokens: int | None = None) -> dict:
        payload = {
            "model": self.settings.name, "messages": messages,
            "temperature": self.settings.temperature, "seed": self.settings.seed,
            "max_tokens": max_tokens or self.settings.max_tokens, "stream": False,
            "reasoning_effort": "none",
        }
        if tools:
            payload.update(tools=tools, tool_choice=tool_choice, parallel_tool_calls=False)
        if response_schema is not None:
            payload["response_format"] = {"type": "json_object", "schema": response_schema}
        logger.emit("model_request_started", "started", operation="chat_completion",
                    details={"request": payload})
        try:
            response = self._request("POST", "/v1/chat/completions", json=payload)
            choice = response["choices"][0]
            if choice.get("finish_reason") not in {"stop", "tool_calls"}:
                raise ValueError(f"Incomplete generation: {choice.get('finish_reason')}")
            message = choice["message"]
            if message.get("role") != "assistant":
                raise ValueError("Expected an assistant response")
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as error:
            logger.emit("model_request_failed", "failed", operation="chat_completion",
                        details={"error_type": type(error).__name__, "error": str(error)})
            raise
        logger.emit("model_request_completed", details={"response": response})
        return message

    def close(self) -> None:
        self.session.close()
