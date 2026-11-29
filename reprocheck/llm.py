"""Groq client with a model fallback chain and tolerant JSON parsing."""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request

BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_MODELS = ["qwen/qwen3.8-27b", "openai/gpt-oss-20b", "openai/gpt-oss-120b"]


class LLMError(RuntimeError):
    pass


def _read_key(api_key=None, api_key_file=None):
    if api_key:
        return api_key.strip()
    env = os.environ.get("GROQ_API_KEY")
    if env:
        return env.strip()
    path = api_key_file or os.environ.get("GROQ_API_KEY_FILE")
    if path and os.path.exists(path):
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read().strip()
    return None


def extract_json(text: str):
    """Pull the first JSON object out of a model reply, tolerating fences."""
    if not text:
        raise LLMError("empty reply")
    cleaned = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    while start != -1:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(cleaned)):
            ch = cleaned[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(cleaned[start:i + 1])
                    except json.JSONDecodeError:
                        break
        start = cleaned.find("{", start + 1)
    raise LLMError("no JSON object in reply")


class Groq:
    def __init__(self, api_key=None, api_key_file=None, models=None, timeout=180):
        self.key = _read_key(api_key, api_key_file)
        self.models = list(models or DEFAULT_MODELS)
        self.timeout = timeout
        self.last_model = None
        self.calls = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0

    @property
    def available(self) -> bool:
        return bool(self.key)

    def _post(self, model: str, payload: dict):
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{BASE_URL}/chat/completions",
            data=body,
            headers={
                "Authorization": f"Bearer {self.key}",
                "Content-Type": "application/json",
                "User-Agent": "ReproCheck/1.0",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def chat(self, messages, temperature=0.0, max_tokens=6000, json_mode=False):
        if not self.key:
            raise LLMError("No Groq API key configured.")
        errors = []
        for model in self.models:
            for attempt in range(2):
                payload = {
                    "model": model,
                    "messages": messages,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                    "seed": 7,
                    "top_p": 1,
                }
                if json_mode:
                    payload["response_format"] = {"type": "json_object"}
                if model.startswith("openai/gpt-oss"):
                    payload["reasoning_effort"] = "low"
                try:
                    data = self._post(model, payload)
                    usage = data.get("usage") or {}
                    self.prompt_tokens += usage.get("prompt_tokens", 0) or 0
                    self.completion_tokens += usage.get("completion_tokens", 0) or 0
                    self.calls += 1
                    self.last_model = model
                    return (data["choices"][0]["message"].get("content") or "").strip()
                except urllib.error.HTTPError as exc:
                    detail = ""
                    try:
                        detail = exc.read().decode("utf-8", "ignore")[:300]
                    except Exception:
                        pass
                    errors.append(f"{model}: HTTP {exc.code} {detail}")
                    if exc.code == 400 and any(k in detail for k in ("seed", "top_p", "reasoning_effort", "unsupported")):
                        # the model rejected an optional sampling parameter: retry plain
                        payload.pop("seed", None)
                        payload.pop("top_p", None)
                        payload.pop("reasoning_effort", None)
                        continue
                    if exc.code in (400, 401, 403, 404, 429) and "json_validate" not in detail:
                        break  # model or key level problem: move to the next model
                except Exception as exc:
                    errors.append(f"{model}: {exc}")
                time.sleep(1.2 * (attempt + 1))
        raise LLMError("; ".join(errors[-3:]) or "model call failed")

    def chat_json(self, messages, max_tokens=6000, temperature=0.0):
        text = self.chat(messages, max_tokens=max_tokens, temperature=temperature)
        try:
            return extract_json(text), text
        except LLMError:
            repair = messages + [
                {"role": "assistant", "content": text[:4000]},
                {"role": "user", "content": "That was not valid JSON. Reply again with only the JSON object, no prose and no code fences."},
            ]
            text2 = self.chat(repair, max_tokens=max_tokens, temperature=0.0)
            return extract_json(text2), text2
