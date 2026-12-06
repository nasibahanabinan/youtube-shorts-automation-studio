import base64
import json
import os
import urllib.request
from google import genai
from google.genai import types
from agents.config import GEMINI_API_KEY, GEMINI_MODEL

OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
OPENROUTER_MODELS = [
    m for m in [
        os.environ.get("OPENROUTER_MODEL", ""),
        "google/gemma-4-31b-it:free",
        "google/gemma-4-26b-a4b-it:free",
        "google/gemini-2.5-flash-lite",
        "openai/gpt-4o-mini",
    ] if m
]


def _active_key() -> tuple[str, str]:
    """Return (provider, api_key) supporting both OpenRouter (sk-or-*) and Gemini."""
    if OPENROUTER_API_KEY:
        return "openrouter", OPENROUTER_API_KEY
    if GEMINI_API_KEY.startswith("sk-or-"):
        return "openrouter", GEMINI_API_KEY
    if GEMINI_API_KEY:
        return "gemini", GEMINI_API_KEY
    return "none", ""


def _call_openrouter(api_key: str, prompt: str, image_path: str | None = None, expect_json: bool = False) -> str:
    content: list[dict] = []
    if image_path and os.path.exists(image_path):
        with open(image_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("ascii")
        content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
    content.append({"type": "text", "text": prompt})

    referer = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    repo = os.environ.get("GITHUB_REPOSITORY", "youtube-shorts-automation-studio")

    last_err = None
    for model_id in OPENROUTER_MODELS:
        payload: dict = {
            "model": model_id,
            "messages": [{"role": "user", "content": content}],
        }
        if expect_json and ":free" not in model_id:
            payload["response_format"] = {"type": "json_object"}
        req = urllib.request.Request(
            "https://openrouter.ai/api/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": f"{referer}/{repo}",
                "X-Title": "YouTube Shorts Automation Studio",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return data["choices"][0]["message"]["content"]
        except Exception as e:
            last_err = e
            print(f"[AIClient] OpenRouter model {model_id} failed: {e}")
    raise RuntimeError(f"All OpenRouter models failed: {last_err}")


def _call_gemini(api_key: str, prompt: str, image_path: str | None = None, expect_json: bool = False) -> str:
    client = genai.Client(api_key=api_key)
    contents: list = []
    if image_path and os.path.exists(image_path):
        with open(image_path, "rb") as f:
            contents.append(types.Part.from_bytes(data=f.read(), mime_type="image/jpeg"))
    contents.append(prompt)
    cfg = types.GenerateContentConfig(response_mime_type="application/json") if expect_json else None
    resp = client.models.generate_content(model=GEMINI_MODEL, contents=contents, config=cfg)
    return resp.text or ""


def ask_text(prompt: str, image_path: str | None = None) -> str | None:
    provider, key = _active_key()
    if provider == "none":
        return None
    try:
        if provider == "openrouter":
            return _call_openrouter(key, prompt, image_path=image_path, expect_json=False)
        return _call_gemini(key, prompt, image_path=image_path, expect_json=False)
    except Exception as e:
        print(f"[AIClient] ask_text fallback ({e})")
        return None


def ask_json(prompt: str, image_path: str | None = None) -> dict | None:
    provider, key = _active_key()
    if provider == "none":
        return None
    try:
        raw = (
            _call_openrouter(key, prompt, image_path=image_path, expect_json=True)
            if provider == "openrouter"
            else _call_gemini(key, prompt, image_path=image_path, expect_json=True)
        )
        raw = raw.strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        return json.loads(raw)
    except Exception as e:
        print(f"[AIClient] ask_json fallback ({e})")
        return None
