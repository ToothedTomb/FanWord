"""AI assistant backend: providers, API-key config and streaming chat clients.

FanWord talks to hosted and local LLM providers using only the Python standard
library (urllib + JSON + Server-Sent Events), so no extra packages are needed
and the PyInstaller bundle stays small.  The API key is stored locally in the
user's FanWord settings file and is only ever sent to the selected provider.
"""

from __future__ import annotations

import base64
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

# Image-generation models tried in order (older/alternate ids are fallbacks when
# a provider retires or renames a model).  Users can override the model in AI
# settings via the "Image model" field.
IMAGE_MODEL_CANDIDATES: dict[str, tuple[str, ...]] = {
    "openai": ("gpt-image-1", "dall-e-3"),
    "gemini": (
        "gemini-2.5-flash-image",
        "gemini-2.5-flash-image-preview",
        "gemini-3-pro-image-preview",
    ),
    "xai": ("grok-2-image", "grok-2-image-1212"),
    "openrouter": (
        "google/gemini-2.5-flash-image",
        "google/gemini-2.5-flash-image-preview",
    ),
    "custom": ("gpt-image-1", "dall-e-3"),
}
IMAGE_MAX_BYTES = 30 * 1024 * 1024


def provider_by_key(key: str | None) -> Provider:
    return PROVIDER_BY_KEY.get(str(key or ""), PROVIDERS[0])


def provider_names() -> list[str]:
    return [provider.name for provider in PROVIDERS]


def provider_supports_images(provider: Provider) -> bool:
    return provider.key in IMAGE_MODEL_CANDIDATES


# ===================================================================== config
@dataclass
class AIConfig:
    provider: Provider
    api_key: str
    model: str
    base_url: str
    image_model: str = ""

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
    image_models = _dict_setting(settings, "ai_image_models")
    token = str(keys.get(provider.key, "") or "").strip()
    model = normalize_model(provider, models.get(provider.key, ""))
    base_url = provider.base_url
    if provider.allows_base_url:
        override = str(urls.get(provider.key, "") or "").strip()
        if override:
            base_url = override
    return AIConfig(
        provider=provider,
        api_key=token,
        model=model,
        base_url=base_url,
        image_model=str(image_models.get(provider.key, "") or "").strip(),
    )


def store_config(
    settings,
    provider_key: str,
    api_keys: dict[str, str],
    models: dict[str, str],
    base_urls: dict[str, str],
    *,
    save: bool = True,
    image_models: dict[str, str] | None = None,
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
    if image_models is not None:
        settings.set(
            "ai_image_models",
            {
                str(k): str(v).strip()
                for k, v in image_models.items()
                if str(v).strip()
            },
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
    status: int,
    detail: str,
    provider: Provider,
    model: str = "",
    *,
    image: bool = False,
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
        if image:
            if provider.kind == "gemini":
                return (
                    "Google Gemini refused the image request (HTTP 429 \u2014 "
                    "quota exceeded). Gemini image models normally require a "
                    "paid, billing-enabled API plan; free-tier keys often have "
                    "a quota limit of 0 for image generation. Enable billing in "
                    "Google AI Studio, wait and retry, or switch to another AI "
                    "provider in AI settings. Photo search works without a key."
                )
            return (
                f"Rate limit or quota exceeded (HTTP 429) for {provider.name}. "
                "Wait a moment and retry, check your plan or billing, or switch "
                "to another AI provider in AI settings. Photo search works "
                "without a key."
            )
        return (
            f"Rate limit or quota exceeded (HTTP 429) for {provider.name}. "
            "Wait a moment and retry; free plans have per-minute and daily "
            "limits. If it persists, check your plan."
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


# ============================================================ image generation
@dataclass
class GeneratedImage:
    data: bytes
    mime: str
    provider: str
    model: str
    prompt: str
    revised_prompt: str = ""


class _ModelUnavailable(AIError):
    """Internal marker: the requested image model does not exist; try the next."""


def image_generation_support(config: AIConfig) -> tuple[bool, str]:
    """Return (supported, reason).  Image generation needs a capable provider."""
    if provider_supports_images(config.provider):
        return True, ""
    return False, (
        f"{config.provider.name} can't generate images. Choose Google Gemini, "
        "OpenAI, xAI, OpenRouter or a Custom endpoint in AI settings \u2014 or "
        "use Find photos."
    )


def image_models_for(config: AIConfig) -> list[str]:
    if not provider_supports_images(config.provider):
        return []
    override = (config.image_model or "").strip()
    if override:
        return [override]
    return list(IMAGE_MODEL_CANDIDATES.get(config.provider.key, ()))


def _looks_like_model_error(detail: str) -> bool:
    low = (detail or "").lower()
    if not low:
        return False
    needles = (
        "model_not_found",
        "model not found",
        "unknown model",
        "invalid model",
        "model is invalid",
        "does not exist",
        "no endpoints found",
        "not a valid model",
        "unsupported model",
        "model not supported",
        "model does not exist",
        "model is not available",
        "not found for model",
    )
    if any(needle in low for needle in needles):
        return True
    return "model" in low and any(
        needle in low for needle in ("not found", "unavailable", "retired", "deprecated")
    )


def _sniff_image_mime(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:2] == b"BM":
        return "image/bmp"
    if data[:4] in (b"II*\x00", b"MM\x00*"):
        return "image/tiff"
    head = data[:512].lstrip().lower()
    if head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in head):
        return "image/svg+xml"
    return "image/png"


def _looks_like_image(data: bytes) -> bool:
    if not data or len(data) < 12:
        return False
    if data.startswith(
        (
            b"\x89PNG\r\n\x1a\n",
            b"\xff\xd8\xff",
            b"GIF87a",
            b"GIF89a",
            b"BM",
            b"II*\x00",
            b"MM\x00*",
        )
    ):
        return True
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return True
    head = data[:512].lstrip().lower()
    return head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in head)


def _decode_b64_image(text: str) -> bytes | None:
    if not isinstance(text, str):
        return None
    cleaned = re.sub(r"\s+", "", text)
    if not cleaned:
        return None
    try:
        raw = base64.b64decode(cleaned + "=" * (-len(cleaned) % 4))
    except Exception:
        return None
    if not raw:
        return None
    if len(raw) > IMAGE_MAX_BYTES:
        raise AIError("The generated image is too large to insert.")
    return raw


def _parse_image_data_url(ref: str) -> tuple[bytes, str] | None:
    if not ref.startswith("data:"):
        return None
    header, _, payload = ref[5:].partition(",")
    try:
        if ";base64" in header.lower():
            raw = base64.b64decode(payload)
        else:
            raw = urllib.parse.unquote_to_bytes(payload)
    except Exception:
        return None
    if not raw:
        return None
    if len(raw) > IMAGE_MAX_BYTES:
        raise AIError("The generated image is too large to insert.")
    mime = header.split(";", 1)[0].strip().lower()
    if not mime.startswith("image/"):
        mime = _sniff_image_mime(raw)
    return raw, mime


def _fetch_image_url(
    url: str,
    provider: Provider,
    cancel_event: threading.Event | None = None,
    timeout: int = 90,
) -> tuple[bytes, str]:
    """Download an image URL returned by a provider (never sends the API key)."""
    parsed = _parse_image_data_url(url)
    if parsed is not None:
        return parsed
    if not url.startswith(("http://", "https://")):
        raise AIError(f"{provider.name} returned an unsupported image link.")
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "FanWord/1.0", "Accept": "image/*,*/*;q=0.8"},
    )
    opener = _opener_for(url)
    response = None
    try:
        try:
            response = opener.open(request, timeout=timeout)
            content_type = ""
            try:
                content_type = str(response.headers.get("Content-Type", "") or "")
            except Exception:
                pass
            chunks: list[bytes] = []
            total = 0
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise AIError("Image generation cancelled.")
                chunk = response.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > IMAGE_MAX_BYTES:
                    raise AIError("The generated image is too large to insert.")
                chunks.append(chunk)
            data = b"".join(chunks)
        except urllib.error.HTTPError as exc:
            raise AIError(
                f"Could not download the generated image (HTTP {exc.code})."
            ) from None
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            if isinstance(reason, (socket.timeout, TimeoutError)):
                raise AIError("Downloading the generated image timed out.") from None
            raise AIError(f"Could not download the generated image: {reason}") from None
        except (socket.timeout, TimeoutError):
            raise AIError("Downloading the generated image timed out.") from None
        if not data:
            raise AIError("The generated image download was empty.")
        mime = content_type.split(";", 1)[0].strip().lower()
        if not mime.startswith("image/"):
            mime = _sniff_image_mime(data)
        return data, mime
    finally:
        if response is not None:
            try:
                response.close()
            except Exception:
                pass


def _post_json(
    url: str,
    headers: dict[str, str],
    payload: dict,
    config: AIConfig,
    model: str,
    cancel_event: threading.Event | None = None,
    timeout: int = 180,
) -> dict:
    provider = config.provider
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers=headers, method="POST")
    opener = _opener_for(url)
    response = None
    try:
        try:
            if cancel_event is not None and cancel_event.is_set():
                raise AIError("Image generation cancelled.")
            response = opener.open(request, timeout=timeout)
            body = response.read(IMAGE_MAX_BYTES + 4 * 1024 * 1024)
        except urllib.error.HTTPError as exc:
            try:
                error_body = exc.read()
            except Exception:
                error_body = b""
            detail = _error_detail(error_body)
            message = _friendly_http_error(
                exc.code, detail, provider, model, image=True
            )
            if exc.code == 404 or (
                exc.code in (400, 422) and _looks_like_model_error(detail)
            ):
                raise _ModelUnavailable(message) from None
            raise AIError(message) from None
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", exc)
            if isinstance(reason, ssl.SSLError):
                raise AIError(
                    f"Secure connection to {provider.name} failed: {reason}"
                ) from None
            if isinstance(reason, (socket.timeout, TimeoutError)):
                raise AIError(f"Connection to {provider.name} timed out.") from None
            host = urllib.parse.urlparse(url).hostname or ""
            hint = (
                " Is the local server running?"
                if host in ("localhost", "127.0.0.1", "::1")
                else ""
            )
            raise AIError(
                f"Could not reach {provider.name}: {reason}.{hint}"
            ) from None
        except (socket.timeout, TimeoutError):
            raise AIError(f"Connection to {provider.name} timed out.") from None
        if cancel_event is not None and cancel_event.is_set():
            raise AIError("Image generation cancelled.")
        text = body.decode("utf-8", "replace").strip()
        if not text:
            raise AIError(f"{provider.name} returned an empty response.")
        try:
            obj = json.loads(text)
        except ValueError:
            raise AIError(
                f"{provider.name} returned an unexpected response (invalid JSON)."
            ) from None
        if not isinstance(obj, dict):
            raise AIError(f"{provider.name} returned an unexpected response.")
        error = obj.get("error")
        if error:
            if isinstance(error, dict):
                message = str(error.get("message") or error.get("status") or "")
                code = error.get("code")
            else:
                message = str(error)
                code = None
            if _looks_like_model_error(message) or code in ("model_not_found", 404):
                raise _ModelUnavailable(message or "Model not found.")
            raise AIError(
                message or f"{provider.name} could not generate the image."
            )
        return obj
    finally:
        if response is not None:
            try:
                response.close()
            except Exception:
                pass


def _resolve_image_ref(ref, config: AIConfig, cancel_event=None):
    """Resolve a base64/URL/data-URL image reference to (bytes, mime)."""
    if isinstance(ref, str):
        value = ref.strip()
        if not value:
            return None
        if value.startswith("data:"):
            return _parse_image_data_url(value)
        if value.startswith(("http://", "https://")):
            return _fetch_image_url(value, config.provider, cancel_event)
        raw = _decode_b64_image(value)
        if raw is not None and _looks_like_image(raw):
            return raw, _sniff_image_mime(raw)
        return None
    if isinstance(ref, dict):
        inline = ref.get("inlineData") or ref.get("inline_data")
        if isinstance(inline, dict):
            b64 = inline.get("data")
            if isinstance(b64, str):
                raw = _decode_b64_image(b64)
                if raw is not None:
                    mime = str(
                        inline.get("mimeType") or inline.get("mime_type") or ""
                    ).strip().lower()
                    return raw, mime if mime.startswith("image/") else _sniff_image_mime(raw)
        for key in ("b64_json", "base64"):
            val = ref.get(key)
            if isinstance(val, str):
                raw = _decode_b64_image(val)
                if raw is not None:
                    return raw, _sniff_image_mime(raw)
        for key in ("image_url", "url", "uri"):
            if key in ref:
                found = _resolve_image_ref(ref.get(key), config, cancel_event)
                if found:
                    return found
    return None


def _find_image_in_obj(obj, config: AIConfig, cancel_event=None, depth: int = 0):
    """Search common OpenAI/OpenRouter image response shapes for the first image."""
    if depth > 5 or obj is None:
        return None
    if isinstance(obj, str):
        value = obj.strip()
        if value.startswith("data:image/"):
            return _resolve_image_ref(value, config, cancel_event)
        if value.startswith(("http://", "https://")) and len(value) < 4096:
            return _resolve_image_ref(value, config, cancel_event)
        if len(value) > 128 and _looks_like_image(_decode_b64_image(value) or b""):
            return _resolve_image_ref(value, config, cancel_event)
        return None
    if isinstance(obj, list):
        for item in obj:
            found = _find_image_in_obj(item, config, cancel_event, depth + 1)
            if found:
                return found
        return None
    if isinstance(obj, dict):
        inline = obj.get("inlineData") or obj.get("inline_data")
        if isinstance(inline, dict):
            found = _resolve_image_ref({"inlineData": inline}, config, cancel_event)
            if found:
                return found
        for key in ("b64_json", "base64", "image_url", "url", "uri"):
            if key in obj:
                found = _resolve_image_ref(obj.get(key), config, cancel_event)
                if found:
                    return found
        for key in (
            "images",
            "data",
            "content",
            "parts",
            "choices",
            "message",
            "output",
            "result",
            "candidates",
        ):
            if key in obj:
                found = _find_image_in_obj(obj.get(key), config, cancel_event, depth + 1)
                if found:
                    return found
    return None


def _image_from_gemini_json(obj: dict, config: AIConfig, cancel_event=None):
    candidates = obj.get("candidates") if isinstance(obj, dict) else None
    if not isinstance(candidates, list):
        candidates = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        content = candidate.get("content") or {}
        parts = content.get("parts") if isinstance(content, dict) else None
        for part in parts or []:
            if not isinstance(part, dict) or part.get("thought"):
                continue
            inline = part.get("inlineData") or part.get("inline_data")
            if not isinstance(inline, dict):
                continue
            b64 = inline.get("data")
            if not isinstance(b64, str) or not b64:
                continue
            raw = _decode_b64_image(b64)
            if not raw:
                continue
            mime = str(
                inline.get("mimeType") or inline.get("mime_type") or ""
            ).strip().lower()
            if not mime.startswith("image/"):
                mime = _sniff_image_mime(raw)
            if mime.startswith("image/"):
                return raw, mime, ""
    reason = ""
    feedback = obj.get("promptFeedback") if isinstance(obj, dict) else None
    if isinstance(feedback, dict) and feedback.get("blockReason"):
        reason = f"prompt blocked ({feedback.get('blockReason')})"
    texts: list[str] = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        finish = str(candidate.get("finishReason") or "")
        if not reason and finish and finish not in ("STOP", "FINISH_REASON_STOP"):
            reason = f"finish reason {finish}"
        content = candidate.get("content") or {}
        if not isinstance(content, dict):
            continue
        for part in content.get("parts") or []:
            if (
                isinstance(part, dict)
                and not part.get("thought")
                and isinstance(part.get("text"), str)
                and part["text"].strip()
            ):
                texts.append(part["text"].strip())
    text = " ".join(texts)
    if text:
        reason = (reason + ": " if reason else "") + text[:240]
    message = "Google Gemini did not return an image"
    raise AIError(message + (f" \u2014 {reason}" if reason else "."))


def _generate_gemini_image(
    config: AIConfig, model: str, prompt: str, cancel_event=None
):
    base = config.base_url.rstrip("/")
    url = f"{base}/models/{urllib.parse.quote(model, safe='')}:generateContent"
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "FanWord/1.0",
    }
    key = config.api_key.strip()
    if key:
        headers["x-goog-api-key"] = key
    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
    }
    obj = _post_json(url, headers, payload, config, model, cancel_event)
    return _image_from_gemini_json(obj, config, cancel_event)


def _generate_openai_image(
    config: AIConfig, model: str, prompt: str, size: str, cancel_event=None
):
    provider = config.provider
    url = f"{config.base_url.rstrip('/')}/images/generations"
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "FanWord/1.0",
    }
    key = config.api_key.strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    payload = {"model": model, "prompt": prompt, "n": 1, "size": size}
    if not model.lower().startswith("gpt-image"):
        # DALL-E / xAI / most compatible servers support selecting b64 output.
        payload["response_format"] = "b64_json"
    obj = _post_json(url, headers, payload, config, model, cancel_event)
    found = _find_image_in_obj(obj, config, cancel_event)
    if not found:
        raise AIError(
            f"{provider.name} returned no image for model {model}. "
            "Try a different prompt or image model."
        )
    data, mime = found
    revised = ""
    items = obj.get("data") if isinstance(obj, dict) else None
    if isinstance(items, list) and items and isinstance(items[0], dict):
        revised = str(items[0].get("revised_prompt") or "")
    return data, mime, revised


def _generate_openrouter_image(
    config: AIConfig, model: str, prompt: str, cancel_event=None
):
    url = f"{config.base_url.rstrip('/')}/chat/completions"
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "FanWord/1.0",
        "X-Title": "FanWord",
    }
    key = config.api_key.strip()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    payload = {
        "model": model,
        "modalities": ["image", "text"],
        "messages": [{"role": "user", "content": prompt}],
    }
    obj = _post_json(url, headers, payload, config, model, cancel_event)
    found = _find_image_in_obj(obj, config, cancel_event)
    if not found:
        raise AIError(
            f"OpenRouter returned no image for model {model}. "
            "Try a different prompt or image model."
        )
    data, mime = found
    return data, mime, ""


def generate_image(
    config: AIConfig,
    prompt: str,
    *,
    size: str = "1024x1024",
    cancel_event: threading.Event | None = None,
) -> GeneratedImage:
    """Generate an image from *prompt* with the configured AI provider."""
    prompt = (prompt or "").strip()
    if not prompt:
        raise AIError("Describe the image you want to generate.")
    if not config.configured:
        raise AIError(config.missing_reason() or "AI provider is not configured.")
    supported, reason = image_generation_support(config)
    if not supported:
        raise AIError(reason)
    candidates = image_models_for(config)
    if not candidates:
        raise AIError(
            f"No image model is configured for {config.provider.name}. "
            "Set an Image model in AI settings."
        )
    last_error: AIError | None = None
    for model in candidates:
        if cancel_event is not None and cancel_event.is_set():
            raise AIError("Image generation cancelled.")
        try:
            if config.provider.kind == "gemini":
                data, mime, revised = _generate_gemini_image(
                    config, model, prompt, cancel_event
                )
            elif config.provider.key == "openrouter":
                data, mime, revised = _generate_openrouter_image(
                    config, model, prompt, cancel_event
                )
            else:
                data, mime, revised = _generate_openai_image(
                    config, model, prompt, size, cancel_event
                )
            if not data:
                raise AIError(f"{config.provider.name} returned an empty image.")
            return GeneratedImage(
                data=data,
                mime=mime or _sniff_image_mime(data),
                provider=config.provider.name,
                model=model,
                prompt=prompt,
                revised_prompt=revised,
            )
        except _ModelUnavailable as exc:
            last_error = exc
            continue
    tried = ", ".join(candidates)
    message = (
        f"No image model was available for {config.provider.name}. "
        f"Tried: {tried}. Set a current Image model in AI settings."
    )
    if last_error:
        message += f" ({last_error})"
    raise AIError(message)
