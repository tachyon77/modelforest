"""Small native HTTP adapters. No SDK dependencies or hidden retries."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field


class ProviderError(RuntimeError):
    pass


@dataclass
class Reply:
    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass
class Model:
    name: str
    provider: str
    adapter: str
    model: str
    api_key_env: str = ""
    base_url: str = ""
    scores: dict = field(default_factory=dict)
    profiles: dict = field(default_factory=dict)
    input_per_million: float | None = None
    output_per_million: float | None = None
    max_output_tokens: int = 4096

    def rate(self, incoming: int, outgoing: int) -> float | None:
        if self.input_per_million is None or self.output_per_million is None:
            return None
        return (incoming * self.input_per_million + outgoing * self.output_per_million) / 1_000_000


DEFAULT_URLS = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta",
}


def build_request(model: Model, system: str, prompt: str, effort: str):
    key = os.environ.get(model.api_key_env, "") if model.api_key_env else ""
    if model.api_key_env and not key:
        raise ProviderError(f"Missing environment variable: {model.api_key_env}")
    base = (model.base_url or DEFAULT_URLS.get(model.adapter, "")).rstrip("/")
    parsed = urllib.parse.urlparse(base)
    if parsed.scheme != "https" and not (
        parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    ):
        raise ProviderError("API endpoint must use HTTPS (HTTP allowed only on loopback)")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ProviderError("API endpoint must not contain credentials, query, or fragment")
    headers = {"Content-Type": "application/json"}
    profile = model.profiles.get(effort, {})
    if model.adapter == "openai":
        url = base + "/responses"
        headers["Authorization"] = "Bearer " + key
        body = dict(model=model.model, instructions=system, input=prompt,
                    max_output_tokens=model.max_output_tokens, store=False)
        allowed = {"reasoning"}
    elif model.adapter == "openai_compatible":
        url = base + "/chat/completions"
        if key:
            headers["Authorization"] = "Bearer " + key
        body = dict(model=model.model, messages=[{"role": "system", "content": system},
                    {"role": "user", "content": prompt}], max_tokens=model.max_output_tokens)
        allowed = {"reasoning_effort", "reasoning"}
    elif model.adapter == "anthropic":
        url = base + "/messages"
        headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
        body = dict(model=model.model, system=system,
                    messages=[{"role": "user", "content": prompt}], max_tokens=model.max_output_tokens)
        allowed = {"thinking", "output_config"}
    elif model.adapter == "gemini":
        url = base + "/models/" + urllib.parse.quote(model.model, safe="") + ":generateContent"
        headers["x-goog-api-key"] = key
        body = {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"maxOutputTokens": model.max_output_tokens}}
        allowed = {"thinkingConfig"}
    else:
        raise ProviderError("Unknown adapter")
    if set(profile) - allowed:
        raise ProviderError("Unsupported profile fields for adapter")
    if model.adapter == "gemini":
        body["generationConfig"].update(profile)
    else:
        body.update(profile)
    return url, headers, body


def decode_response(adapter: str, data: dict) -> Reply:
    if adapter == "openai":
        if data.get("status") != "completed":
            raise ProviderError("Incomplete OpenAI response; increase output cap or lower effort")
        text = "\n".join(part["text"] for item in data.get("output", [])
                         if item.get("type") == "message" for part in item.get("content", [])
                         if part.get("type") == "output_text")
        usage = data.get("usage") or {}
        incoming, outgoing = usage.get("input_tokens"), usage.get("output_tokens")
    elif adapter == "anthropic":
        if data.get("stop_reason") != "end_turn":
            raise ProviderError("Incomplete or unsupported Claude response")
        text = "\n".join(x["text"] for x in data.get("content", []) if x.get("type") == "text")
        usage = data.get("usage") or {}
        incoming, outgoing = usage.get("input_tokens"), usage.get("output_tokens")
    elif adapter == "gemini":
        candidates = data.get("candidates", [])
        if not candidates or candidates[0].get("finishReason") != "STOP":
            raise ProviderError("Blocked or incomplete Gemini response")
        text = "\n".join(x["text"] for x in candidates[0].get("content", {}).get("parts", [])
                         if "text" in x and not x.get("thought"))
        usage = data.get("usageMetadata") or {}
        incoming = usage.get("promptTokenCount")
        outgoing = (usage["candidatesTokenCount"] + usage.get("thoughtsTokenCount", 0)
                    if "candidatesTokenCount" in usage else None)
    else:
        choices = data.get("choices", [])
        if not choices or choices[0].get("finish_reason") != "stop":
            raise ProviderError("Incomplete compatible API response")
        text = choices[0].get("message", {}).get("content")
        usage = data.get("usage") or {}
        incoming, outgoing = usage.get("prompt_tokens"), usage.get("completion_tokens")
    if not isinstance(text, str) or not text.strip():
        raise ProviderError("Provider returned no usable text")
    for value in (incoming, outgoing):
        if value is not None and (type(value) is not int or value < 0):
            raise ProviderError("Invalid token usage")
    return Reply(text, incoming, outgoing)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # Never forward authentication headers to a redirect target.


def complete(model: Model, system: str, prompt: str, effort: str, timeout: float) -> Reply:
    if model.adapter == "mock":
        return mock_reply(system, prompt)
    url, headers, body = build_request(model, system, prompt, effort)
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=timeout) as response:
            raw = response.read(4_000_001)
        if len(raw) > 4_000_000:
            raise ProviderError("Provider response exceeds 4 MB")
        return decode_response(model.adapter, json.loads(raw))
    except urllib.error.HTTPError as exc:
        raise ProviderError(f"HTTP {exc.code}; check model, key, quota, and profile settings") from None
    except (OSError, ValueError, KeyError, TypeError) as exc:
        # Do not log request headers, credentials, URLs, or raw provider error bodies.
        raise ProviderError(f"Provider transport/format failure ({type(exc).__name__})") from None


def mock_reply(system: str, prompt: str) -> Reply:
    """Deterministic offline demo, not an LLM and not a quality benchmark."""
    if "STAGE: review" in system:
        text = json.dumps({"issues": [] if "REVISION COMPLETE" in prompt else [
            {"title": "Missing acceptance test", "severity": "major",
             "evidence": "The draft gives no measurable acceptance test.",
             "fix": "Add a comparison against a single-model baseline."}]})
    elif "STAGE: revise" in system:
        text = ("# Demonstration design\n\nREVISION COMPLETE\n\n"
                "Use independent proposals, targeted review, and a bounded revision loop.\n\n"
                "Acceptance test: compare results blindly against a single-model baseline at equal spend.\n\n"
                "Assumption: this is a local CLI. Validate that assumption with users.\n\n"
                "This is canned demo output, not an answer generated for your question.")
    elif "STAGE: debate" in system:
        context = json.loads(prompt)
        thread = context["thread"]
        arguments = [
            "Use a single-model baseline to test whether the extra calls help.",
            "Equal call counts do not control cost; compare under equal spending limits.",
            "Blind the reviewers to avoid favoring the longer answer.",
            "I accept the cost objection. Report quality at equal spend and latency separately.",
            "Also track critical errors introduced during revision, not only preference.",
            "Use the blinded comparison, equal-spend baseline, and critical-error count together.",
        ]
        text = json.dumps({"position": arguments[min(len(thread), 5)],
                           "reply_to": [thread[-1]["id"]] if thread else [],
                           "argument": arguments[min(len(thread), 5)],
                           "evidence": [], "changes": [], "question": ""})
    elif "STAGE: assess" in system:
        context = json.loads(prompt)
        ready = len(context["thread"]) >= 6
        text = json.dumps({"status": "ready" if ready else "continue",
                           "progress_turn_ids": context["current_cycle_ids"][:8],
                           "rationale": "The exchange adds cost controls and independent quality checks.",
                           "resolution": "Use blinded equal-spend comparison and critical-error counts." if ready else "",
                           "question": ""})
    else:
        text = ("# Demonstration proposal\n\nUse a local CLI, provider adapters, "
                "independent proposals and a bounded review loop. This is canned demo output.")
    return Reply(text, len(prompt) // 4 + 20, len(text) // 4 + 1)
