"""Server-side answer providers and a cloud smoke test."""

import argparse
import os

from httpx import TransportError
from ollama import Client, ResponseError
from openai import APIConnectionError, APIStatusError, OpenAI
import requests
from streamlit import secrets
from streamlit.errors import StreamlitSecretNotFoundError

CLOUD_MODELS = ("glm-5.3-flash", "gpt-oss:20b", "gemma4:31b")
LOCAL_MODELS = ("llama3", "mistral", "gpt-oss:20b", "gpt-oss:120b")
OPENAI_MODELS = ("gpt-6-luna", "gpt-6.2-sol")
GEMINI_MODELS = ("gemini-3.1-flash-lite",)
EDIT_FORMAT = {
    "type": "object",
    "properties": {"replacement": {"type": "string"}},
    "required": ["replacement"],
    "additionalProperties": False,
}


def setting(name: str, default: str = "") -> str:
    if name in os.environ:
        return os.environ[name]
    try:
        return secrets.get(name, default)
    except StreamlitSecretNotFoundError:
        return default


def model_choices(*, provider: str) -> tuple[str, ...]:
    if provider == "gemini":
        return GEMINI_MODELS
    name, defaults = {
        "local": ("OLLAMA_LOCAL_MODELS", LOCAL_MODELS),
        "cloud": ("OLLAMA_CLOUD_MODELS", CLOUD_MODELS),
        "openai": ("OPENAI_MODELS", OPENAI_MODELS),
    }[provider]
    configured = dict.fromkeys(model.strip() for model in setting(name).split(",") if model.strip())
    if configured:
        return tuple(configured)
    if provider == "local" and (default := setting("OLLAMA_MODEL").strip()):
        return tuple(dict.fromkeys((default, *defaults)))
    return defaults


def generate_answer(
    prompt: str, *, model: str, cloud: bool, api_key: str = "", editing: bool = False,
) -> str:
    if cloud:
        key = api_key.strip()
        if not key:
            raise ValueError("Set OLLAMA_API_KEY before calling Ollama Cloud.")
        client = Client(
            host="https://ollama.com",
            headers={"Authorization": f"Bearer {key}"},
            timeout=120,
        )
        response = client.chat(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            stream=False,
            options={"temperature": 0},
        )
        return response.message.content or ""

    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0, "num_predict": 160},
    }
    if model.partition(":")[0] == "gpt-oss":
        payload["think"] = "low"
        payload["options"]["num_predict"] = 768

    if editing:
        payload["format"] = EDIT_FORMAT
        payload["options"].update(num_predict=8_192, num_ctx=16_384)

    response = requests.post(
        "http://127.0.0.1:11434/api/generate",
        json=payload,
        timeout=(5, 120),
    )
    response.raise_for_status()
    return response.json()["response"]


def generate_openai_answer(prompt: str, *, model: str, api_key: str) -> str:
    key = api_key.strip()
    if not key:
        raise ValueError("Set OPENAI_API_KEY before calling OpenAI.")

    with OpenAI(api_key=key, base_url="https://api.openai.com/v1", timeout=120) as client:
        response = client.responses.create(
            model=model,
            input=prompt,
            max_output_tokens=768,
            store=False,
        )
        return response.output_text


def generate_gemini_answer(
    prompt: str, *, model: str, api_key: str, editing: bool = False,
) -> str:
    key = api_key.strip()
    if not key:
        raise ValueError("Set GEMINI_API_KEY before calling Gemini.")
    if model not in GEMINI_MODELS:
        raise ValueError("Select a Gemini model configured for this app.")

    config = {"maxOutputTokens": 512}
    if editing:
        config.update(
            maxOutputTokens=8_192, responseMimeType="application/json", responseJsonSchema=EDIT_FORMAT
        )

    response = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": key},
        json={
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": config,
        },
        timeout=(5, 60),
    )
    response.raise_for_status()
    candidates = response.json().get("candidates") or []
    parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
    return "".join(part.get("text", "") for part in parts if not part.get("thought"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Send one request through an answer provider.")
    parser.add_argument("--provider", choices=("ollama", "openai", "gemini"), default="ollama")
    parser.add_argument("--model", help="Model name for the selected provider")
    args = parser.parse_args()
    provider, label, key_name = {
        "ollama": ("cloud", "Ollama Cloud", "OLLAMA_API_KEY"),
        "openai": ("openai", "OpenAI", "OPENAI_API_KEY"),
        "gemini": ("gemini", "Gemini", "GEMINI_API_KEY"),
    }[args.provider]
    key = setting(key_name).strip()
    if not key:
        raise SystemExit(f"{key_name} is missing from the environment and Streamlit secrets.")
    models = model_choices(provider=provider)
    model = args.model or models[0]
    if provider == "gemini" and model not in models:
        parser.error("Gemini smoke tests use the configured Gemini model.")

    try:
        prompt = "Say hello in one sentence."
        if provider == "openai":
            reply = generate_openai_answer(prompt, model=model, api_key=key)
        elif provider == "gemini":
            reply = generate_gemini_answer(prompt, model=model, api_key=key)
        else:
            reply = generate_answer(prompt, model=model, cloud=True, api_key=key)
    except (ResponseError, APIStatusError, requests.HTTPError) as error:
        status = error.status_code if isinstance(error, (ResponseError, APIStatusError)) else (
            error.response.status_code if error.response is not None else None
        )
        reasons = {
            401: "Check the API key.",
            402: "Check the account's usage credits.",
            403: "Check project access.",
            404: f"Check availability of {model}.",
            429: "Check the account's quota and rate limits.",
        }
        reason = reasons.get(status, "The provider rejected the request.")
        raise SystemExit(f"{label} returned HTTP {status}. {reason}") from None
    except (APIConnectionError, ConnectionError, TransportError, requests.RequestException):
        raise SystemExit(f"Could not connect to {label}.") from None

    if not reply.strip():
        raise SystemExit("The provider returned no answer text.")
    print(reply)


if __name__ == "__main__":
    main()
