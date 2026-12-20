"""AI assistant backend: providers, API-key config and streaming chat clients.

FanWord talks to hosted and local LLM providers using only the Python standard
library (urllib + JSON + Server-Sent Events), so no extra packages are needed
and the PyInstaller bundle stays small.  The API key is stored locally in the
user's FanWord settings file and is only ever sent to the selected provider.
"""

from __future__ import annotations

import json
import re
import socket
import ssl
import threading
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass


class AIError(Exception):
    """A user-presentable error raised while talking to an AI provider."""


@dataclass(frozen=True)
class Provider:
    key: str
    name: str
    kind: str  # "openai" (compatible), "anthropic" or "gemini"
    base_url: str
    default_model: str
    models: tuple[str, ...]
    keys_url: str
    needs_key: bool = True
    allows_base_url: bool = False
    blurb: str = ""


# Current Gemini models (December 2026).  Older models such as gemini-2.5-flash
# and gemini-2.0-flash were shut down and now return HTTP 404 NOT_FOUND.
GEMINI_DEFAULT_MODEL = "gemini-3.5-flash-lite"
GEMINI_SUGGESTED_MODELS = ("gemini-3.5-flash-lite", "gemini-helium", "gemini-3.8-flash")
GEMINI_MODEL_ALIASES = {
    "gemini-pro": "gemini-3.5-flash-lite",
    "gemini-pro-vision": "gemini-3.5-flash-lite",
    "gemini-1.5-flash": "gemini-3.5-flash-lite",
    "gemini-1.5-flash-8b": "gemini-3.5-flash-lite",
    "gemini-1.5-pro": "gemini-helium",
    "gemini-2.0-flash": "gemini-3.5-flash-lite",
    "gemini-2.0-flash-lite": "gemini-3.5-flash-lite",
    "gemini-2.5-flash": "gemini-3.5-flash-lite",
    "gemini-2.5-flash-lite": "gemini-3.5-flash-lite",
    "gemini-2.5-pro": "gemini-helium",
}

PROVIDERS: list[Provider] = [
    Provider(
        "openai",
        "OpenAI",
        "openai",
        "https://api.openai.com/v1",
        "gpt-4o-mini",
        ("gpt-4o-mini", "gpt-4o", "gpt-4.1-mini", "gpt-4.1", "o4-mini"),
        "https://platform.openai.com/api-keys",
        blurb="GPT models from OpenAI.",
    ),
    Provider(
        "anthropic",
        "Anthropic (Claude)",
        "anthropic",
        "https://api.anthropic.com/v1",
        "claude-sonnet-4-5",
        ("claude-sonnet-4-5", "claude-haiku-4-5", "claude-opus-4-1"),
        "https://console.anthropic.com/settings/keys",
        blurb="Claude models from Anthropic.",
    ),
    Provider(
        "gemini",
        "Google Gemini",
        "gemini",
        "https://generativelanguage.googleapis.com/v1beta",
        GEMINI_DEFAULT_MODEL,
        GEMINI_SUGGESTED_MODELS,
        "https://aistudio.google.com/app/apikey",
        blurb="Gemini models from Google AI Studio. Flash-Lite and Helium have a free tier.",
    ),
    Provider(
        "openrouter",
        "OpenRouter",
        "openai",
        "https://openrouter.ai/api/v1",
        "openai/gpt-4o-mini",
        (
            "openai/gpt-4o-mini",
            "anthropic/claude-sonnet-4.5",
            "google/gemini-2.5-flash",
            "meta-llama/llama-3.3-70b-instruct",
        ),
        "https://openrouter.ai/keys",
        blurb="One key for hundreds of models.",
    ),
    Provider(
        "groq",
        "Groq",
        "openai",
        "https://api.groq.com/openai/v1",
        "llama-3.3-70b-versatile",
        ("llama-3.3-70b-versatile", "llama-3.1-8b-instant", "gemma2-9b-it"),
        "https://console.groq.com/keys",
        blurb="Very fast open models.",
    ),
    Provider(
        "mistral",
        "Mistral AI",
        "openai",
        "https://api.mistral.ai/v1",
        "mistral-small-latest",
        ("mistral-small-latest", "mistral-large-latest", "open-mistral-nemo"),
        "https://console.mistral.ai/api-keys/",
        blurb="Mistral models from La Plateforme.",
    ),
    Provider(
        "deepseek",
        "DeepSeek",
        "openai",
        "https://api.deepseek.com/v1",
        "deepseek-chat",
        ("deepseek-chat", "deepseek-reasoner"),
        "https://platform.deepseek.com/api_keys",
        blurb="DeepSeek chat and reasoning models.",
    ),
    Provider(
        "xai",
        "xAI (Grok)",
        "openai",
        "https://api.x.ai/v1",
        "grok-3-mini",
        ("grok-3-mini", "grok-3", "grok-4"),
        "https://console.x.ai/",
        blurb="Grok models from xAI.",
    ),
    Provider(
        "ollama",
        "Ollama (local)",
        "openai",
        "http://localhost:11434/v1",
        "llama3.2",
        ("llama3.2", "qwen2.5", "mistral", "gemma3"),
        "",
        needs_key=False,
        allows_base_url=True,
        blurb="Free, private models running on your machine.",
    ),
    Provider(
        "custom",
        "Custom (OpenAI API)",
        "openai",
        "",
        "",
        (),
        "",
        needs_key=False,
        allows_base_url=True,
        blurb="Any server that speaks the OpenAI chat completions API.",
    ),
]

PROVIDER_BY_KEY: dict[str, Provider] = {provider.key: provider for provider in PROVIDERS}


def provider_by_key(key: str | None) -> Provider:
    return PROVIDER_BY_KEY.get(str(key or ""), PROVIDERS[0])


def provider_names() -> list[str]:
    return [provider.name for provider in PROVIDERS]


# ===================================================================== config
@dataclass
class AIConfig:
    provider: Provider
    api_key: str
    model: str
    base_url: str

    @property
    def configured(self) -> bool:
        if not self.model.strip():
            return False
        if not self.base_url.strip():
            return False
        if self.provider.needs_key and not self.api_key.strip():
            return False
        return True

    def missing_reason(self) -> str:
        if self.provider.key == "custom" and not self.base_url.strip():
            return "Add your server's base URL in AI settings."
        if self.provider.needs_key and not self.api_key.strip():
            return f"Add your {self.provider.name} API key to start writing with AI."
        if not self.model.strip():
            return "Choose a model in AI settings."
        return ""

    def status_label(self) -> str:
        return f"{self.provider.name} · {self.model}"


def _normalize_gemini_model(model: str) -> str:
    """Map retired Gemini model names to current equivalents and tidy prefixes."""
    name = (model or "").strip().strip("\"'").strip()
    lower = name.lower()
    for prefix in ("models/", "google/"):
        if lower.startswith(prefix):
            name = name[len(prefix):]
            lower = name.lower()
    if lower in GEMINI_MODEL_ALIASES:
        return GEMINI_MODEL_ALIASES[lower]
    # Shut-down 1.5/2.0 families and dated 2.5 previews.
    if re.match(r"^gemini-(1\.0|1\.5|2\.0)-", lower):
        return "gemini-helium" if lower.startswith("gemini-1.5-pro") else GEMINI_DEFAULT_MODEL
    if re.match(r"^gemini-2\.5-(flash|pro)(-lite)?-(preview|exp|\d)", lower):
        return "gemini-helium" if lower.startswith("gemini-2.5-pro") else GEMINI_DEFAULT_MODEL
    return name


def normalize_model(provider: Provider, model: str | None) -> str:
    """Return a usable model id for the provider (migrating retired Gemini ids)."""
    text = str(model or "").strip()
    if provider.kind == "gemini":
        text = _normalize_gemini_model(text)
    return text or provider.default_model


def _dict_setting(settings, key: str) -> dict:
    value = settings.get(key, {})
    return dict(value) if isinstance(value, dict) else {}


def get_config(settings) -> AIConfig:
    provider = provider_by_key(settings.get("ai_provider", "openai"))
    keys = _dict_setting(settings, "ai_keys")
    models = _dict_setting(settings, "ai_models")
    urls = _dict_setting(settings, "ai_base_urls")
    token = str(keys.get(provider.key, "") or "").strip()
    model = normalize_model(provider, models.get(provider.key, ""))
    base_url = provider.base_url
    if provider.allows_base_url:
        override = str(urls.get(provider.key, "") or "").strip()
        if override:
            base_url = override
    return AIConfig(provider=provider, api_key=token, model=model, base_url=base_url)


def store_config(
    settings,
    provider_key: str,
    api_keys: dict[str, str],
    models: dict[str, str],
    base_urls: dict[str, str],
    *,
    save: bool = True,
) -> None:
    settings.set("ai_provider", provider_key, save=False)
    settings.set(
        "ai_keys", {str(k): str(v).strip() for k, v in api_keys.items() if str(v).strip()}, save=False
    )
    settings.set(
        "ai_models",
        {
            str(k): normalize_model(provider_by_key(str(k)), v)
            for k, v in models.items()
            if str(v).strip()
        },
        save=False,
    )
    settings.set(
        "ai_base_urls",
        {str(k): str(v).strip() for k, v in base_urls.items() if str(v).strip()},
        save=False,
    )
    if save:
        settings.save()


# ================================================================== prompts
SYSTEM_WRITE = (
    "You are the writing assistant built into FanWord, a modern desktop word processor. "
    "Your reply will be inserted directly into the user's document, so output ONLY the "
    "final text to write: no preamble, no explanations, no surrounding quotation marks, "
    "no notes and no markdown code fences. Match the language, tone and style of the "
    "document. If the request is not asking for text to insert, answer briefly and helpfully."
)

SYSTEM_CHAT = (
    "You are the AI writing assistant built into FanWord, a modern desktop word processor. "
    "Help the user brainstorm, plan, rewrite and improve their writing. Be friendly, "
    "concise and practical."
)

CONTEXT_LIMIT = 12000
HISTORY_LIMIT = 12


def build_system_prompt(
    write_mode: bool,
    include_context: bool,
    document_text: str = "",
    selection_text: str = "",
) -> str:
    prompt = SYSTEM_WRITE if write_mode else SYSTEM_CHAT
    if not include_context:
        return prompt
    document_text = (document_text or "").strip()
    selection_text = (selection_text or "").strip()
    if not document_text and not selection_text:
        return prompt
    context = []
    if selection_text:
        if len(selection_text) > CONTEXT_LIMIT:
            selection_text = selection_text[:CONTEXT_LIMIT] + "\n… (truncated)"
        context.append(f"Selected text:\n\"\"\"\n{selection_text}\n\"\"\"")
    if document_text:
        if document_text == selection_text:
            document_text = ""
        elif len(document_text) > CONTEXT_LIMIT:
            head = document_text[:CONTEXT_LIMIT]
            document_text = head + "\n… (truncated)"
        if document_text:
            context.append(f"Document so far:\n\"\"\"\n{document_text}\n\"\"\"")
    if context:
        prompt += (
            "\n\nUse this context from the user's document when it helps:\n"
            + "\n\n".join(context)
        )
        if write_mode:
            prompt += (
                "\nIf the user asks to improve, fix, shorten or rewrite the selected text, "
                "reply with only the replacement text."
            )
    return prompt


def build_messages(history: list[dict], prompt: str) -> list[dict]:
    """Return trimmed chat history + the newest user prompt."""
    messages: list[dict] = []
    for item in (history or [])[-(HISTORY_LIMIT - 1):]:
        role = item.get("role")
        content = str(item.get("content", "") or "").strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content[:16000]})
    prompt = (prompt or "").strip()
    if prompt:
        messages.append({"role": "user", "content": prompt})
    return messages


def clean_assistant_text(text: str) -> str:
    """Tidy text before inserting it into the document (strip outer code fences)."""
    cleaned = (text or "").strip()
    match = re.match(r"^```[a-zA-Z0-9_+-]*\n(.*?)\n```$", cleaned, re.S)
    if match:
        cleaned = match.group(1).strip()
    return cleaned


# ================================================================= HTTP/SSE
def _endpoint(config: AIConfig) -> tuple[str, dict[str, str], dict]:
    provider = config.provider
    base = config.base_url.rstrip("/")
    model = config.model.strip()
    key = config.api_key.strip()
    headers: dict[str, str] = {"Accept": "text/event-stream", "User-Agent": "FanWord/1.0"}

    if provider.kind == "openai":
        url = f"{base}/chat/completions"
        headers["Content-Type"] = "application/json"
        if key:
            headers["Authorization"] = f"Bearer {key}"
        if provider.key == "openrouter":
            headers["X-Title"] = "FanWord"
        return url, headers, {"model": model, "stream": True}

    if provider.kind == "anthropic":
        url = f"{base}/messages"
        headers["Content-Type"] = "application/json"
        headers["x-api-key"] = key
        headers["anthropic-version"] = "2023-06-01"
        return url, headers, {"model": model, "stream": True, "max_tokens": 4096}

    if provider.kind == "gemini":
        url = f"{base}/models/{urllib.parse.quote(model, safe='')}:streamGenerateContent?alt=sse"
        headers["Content-Type"] = "application/json"
        if key:
            headers["x-goog-api-key"] = key
        return url, headers, {}

    raise AIError(f"Unsupported provider type: {provider.kind}")


def _build_payload(kind: str, payload: dict, messages: list[dict], system: str) -> dict:
    if kind == "openai":
        chat: list[dict] = []
        if system.strip():
            chat.append({"role": "system", "content": system.strip()})
        for message in messages:
            chat.append({"role": message["role"], "content": message["content"]})
        payload["messages"] = chat
        return payload

    if kind == "anthropic":
        if system.strip():
            payload["system"] = system.strip()
        payload["messages"] = [
            {"role": "user" if m["role"] == "user" else "assistant", "content": m["content"]}
            for m in messages
        ]
        return payload

    if kind == "gemini":
        contents = []
        for message in messages:
            role = "model" if message["role"] == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": message["content"]}]})
        payload["contents"] = contents
        if system.strip():
            payload["systemInstruction"] = {"parts": [{"text": system.strip()}]}
        payload["generationConfig"] = {"temperature": 0.7}
        return payload

    raise AIError(f"Unsupported provider type: {kind}")


def _extract_delta_text(kind: str, obj) -> str:
    """Extract streamed text from one parsed SSE event object."""
    if not isinstance(obj, dict):
        return ""
    if isinstance(obj.get("error"), dict):
        message = obj["error"].get("message") or obj["error"].get("status") or "Unknown error"
        if kind == "gemini" and isinstance(obj.get("error"), dict):
            message = obj["error"].get("message", message)
        raise AIError(str(message))

    if kind == "openai":
        choices = obj.get("choices")
        if isinstance(choices, list) and choices:
            choice = choices[0] or {}
            delta = choice.get("delta")
            if isinstance(delta, dict):
                content = delta.get("content")
                if isinstance(content, str):
                    return content
            message = choice.get("message")
            if isinstance(message, dict):
                content = message.get("content")
                if isinstance(content, str):
                    return content
        return ""

    if kind == "anthropic":
        if obj.get("type") == "content_block_delta":
            delta = obj.get("delta") or {}
            if delta.get("type") == "text_delta":
                return str(delta.get("text") or "")
        if obj.get("type") == "content_block_start":
            block = obj.get("content_block") or {}
            if block.get("type") == "text":
                return str(block.get("text") or "")
        if "content" in obj and isinstance(obj["content"], list):
            return "".join(
                str(part.get("text") or "")
                for part in obj["content"]
                if isinstance(part, dict) and part.get("type") == "text"
            )
        return ""

    if kind == "gemini":
        candidates = obj.get("candidates")
        if isinstance(candidates, list) and candidates:
            content = (candidates[0] or {}).get("content") or {}
            parts = content.get("parts") or []
            # Skip internal "thought" parts; only surface the final answer text.
            text = "".join(
                str(part.get("text") or "")
                for part in parts
                if isinstance(part, dict) and not part.get("thought")
            )
            return text
        return ""

    return ""


def _extract_full_text(kind: str, obj) -> str:
    if isinstance(obj, dict) and isinstance(obj.get("error"), dict):
        raise AIError(str(obj["error"].get("message") or "Unknown error"))
    if kind == "openai":
        choices = obj.get("choices") if isinstance(obj, dict) else None
        if isinstance(choices, list) and choices:
            message = (choices[0] or {}).get("message") or {}
            return str(message.get("content") or "")
        return ""
    return _extract_delta_text(kind, obj)


def _error_detail(body: bytes) -> str:
    text = body.decode("utf-8", "replace").strip()
    if not text:
        return ""
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            error = data.get("error")
            if isinstance(error, dict):
                return str(error.get("message") or error.get("status") or "")[:300]
            if isinstance(error, str):
                return error[:300]
            if data.get("message"):
                return str(data["message"])[:300]
    except ValueError:
        pass
    return re.sub(r"\s+", " ", text)[:200]


def _friendly_http_error(
    status: int, detail: str, provider: Provider, model: str = ""
) -> str:
    if status in (401, 403):
        return (
            f"Authentication failed (HTTP {status}) for {provider.name}. "
            "Check your API key in AI settings."
        )
    if status == 404:
        if provider.kind == "gemini":
            shown = f"Model '{model}'" if model else "That model"
            message = (
                f"{shown} was not found by Google Gemini (HTTP 404). "
                "Google retires older Gemini models regularly; choose a current "
                f"model in AI settings, e.g. {GEMINI_SUGGESTED_MODELS[0]} or "
                f"{GEMINI_SUGGESTED_MODELS[1]}."
            )
            if detail:
                message += f" ({detail})"
            return message
        message = (
            f"Not found (HTTP 404). Check the model name and base URL for {provider.name}."
        )
        if detail:
            message += f" ({detail})"
        return message
    if status == 429:
        return (
            f"Rate limit or quota exceeded (HTTP 429) for {provider.name}. "
            "Wait a moment or check your plan."
        )
    if 500 <= status < 600:
        return f"{provider.name} had a server problem (HTTP {status}). Please try again."
    if status == 400 and detail:
        return f"Request rejected by {provider.name} (HTTP 400): {detail}"
    base = f"Request failed (HTTP {status})"
    return f"{base}: {detail}" if detail else f"{base} from {provider.name}."


def _opener_for(url: str):
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if host in ("localhost", "127.0.0.1", "::1"):
        # Never send local model traffic through an HTTP proxy.
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return urllib.request.build_opener()


def stream_chat(
    config: AIConfig,
    messages: list[dict],
    system: str,
    on_delta,
    cancel_event: threading.Event | None = None,
) -> str:
    """Stream a chat completion, calling on_delta(text) for each piece.

    Returns the complete generated text.  Raises AIError with a friendly
    message on any failure.
    """
    provider = config.provider
    if not config.configured:
        raise AIError(config.missing_reason() or "AI provider is not configured.")
    cleaned = build_messages(messages, "")
    if not cleaned:
        raise AIError("Nothing to send.")

    url, headers, payload = _endpoint(config)
    payload = _build_payload(provider.kind, payload, cleaned, system)
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers=headers, method="POST")
    opener = _opener_for(url)
    full_text: list[str] = []
    response = None
    try:
        try:
            response = opener.open(request, timeout=90)
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read()
            except Exception:
                body = b""
            detail = _error_detail(body)
            raise AIError(
                _friendly_http_error(exc.code, detail, provider, config.model)
            ) from None
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            if isinstance(reason, ssl.SSLError):
                raise AIError(f"Secure connection to {provider.name} failed: {reason}") from None
            if isinstance(reason, (socket.timeout, TimeoutError)):
                raise AIError(f"Connection to {provider.name} timed out.") from None
            host = urllib.parse.urlparse(url).hostname or ""
            hint = ""
            if host in ("localhost", "127.0.0.1", "::1"):
                hint = " Is the local server running?"
            raise AIError(f"Could not reach {provider.name}: {reason}.{hint}") from None
        except (socket.timeout, TimeoutError):
            raise AIError(f"Connection to {provider.name} timed out.") from None

        content_type = ""
        try:
            content_type = str(response.headers.get("Content-Type", "") or "").lower()
        except Exception:
            pass

        def emit(piece: str) -> None:
            if piece:
                full_text.append(piece)
                on_delta(piece)

        if "text/event-stream" in content_type or "stream" in content_type:
            for raw_line in response:
                if cancel_event is not None and cancel_event.is_set():
                    break
                line = raw_line.decode("utf-8", "replace").strip()
                if not line or line.startswith(":") or line.startswith("event:"):
                    continue
                if line.startswith("id:") or line.startswith("retry:"):
                    continue
                if line.startswith("data:"):
                    data_str = line[5:].strip()
                elif line.startswith("{"):
                    data_str = line
                else:
                    continue
                if data_str in ("[DONE]", ""):
                    if data_str == "[DONE]":
                        break
                    continue
                try:
                    event = json.loads(data_str)
                except ValueError:
                    continue
                emit(_extract_delta_text(provider.kind, event))
        else:
            body = response.read()
            text = body.decode("utf-8", "replace").strip()
            if not text:
                return ""
            try:
                parsed = json.loads(text)
            except ValueError:
                # Some servers stream SSE without the proper content type.
                for line in text.splitlines():
                    line = line.strip()
                    if line.startswith("data:") and line[5:].strip() != "[DONE]":
                        try:
                            emit(_extract_delta_text(provider.kind, json.loads(line[5:].strip())))
                        except ValueError:
                            pass
                return "".join(full_text)
            emit(_extract_full_text(provider.kind, parsed))
    except AIError:
        raise
    except (socket.timeout, TimeoutError):
        raise AIError(f"Connection to {provider.name} timed out.") from None
    except ssl.SSLError as exc:
        raise AIError(f"Secure connection to {provider.name} failed: {exc}") from None
    except Exception as exc:
        if cancel_event is not None and cancel_event.is_set():
            return "".join(full_text)
        raise AIError(f"AI request failed: {exc}") from None
    finally:
        if response is not None:
            try:
                response.close()
            except Exception:
                pass
    return "".join(full_text)
