"""Server-side Ollama adapter and cloud smoke test."""

import argparse
import os

from httpx import TransportError
from ollama import Client, ResponseError
import requests
from streamlit import secrets
from streamlit.errors import StreamlitSecretNotFoundError

CLOUD_MODELS = ("glm-5.3-flash", "gpt-oss:20b", "gemma4:31b")
LOCAL_MODELS = ("llama3", "mistral")


def setting(name: str, default: str = "") -> str:
    if name in os.environ:
        return os.environ[name]
    try:
        return secrets.get(name, default)
    except StreamlitSecretNotFoundError:
        return default


def model_choices(*, cloud: bool) -> tuple[str, ...]:
    defaults = CLOUD_MODELS if cloud else LOCAL_MODELS
    name = "OLLAMA_CLOUD_MODELS" if cloud else "OLLAMA_LOCAL_MODELS"
    configured = dict.fromkeys(model.strip() for model in setting(name).split(",") if model.strip())
    if configured:
        return tuple(configured)
    if not cloud and (default := setting("OLLAMA_MODEL").strip()):
        return tuple(dict.fromkeys((default, *defaults)))
    return defaults


def generate_answer(prompt: str, *, model: str, cloud: bool, api_key: str = "") -> str:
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

    response = requests.post(
        "http://127.0.0.1:11434/api/generate",
        json={
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0, "num_predict": 160},
        },
        timeout=(5, 120),
    )
    response.raise_for_status()
    return response.json()["response"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Send one request through the Ollama Cloud adapter.")
    parser.add_argument("--model", default=model_choices(cloud=True)[0], help="Ollama Cloud model name")
    args = parser.parse_args()
    key = setting("OLLAMA_API_KEY").strip()
    if not key:
        raise SystemExit("OLLAMA_API_KEY is missing from the environment and Streamlit secrets.")

    try:
        reply = generate_answer(
            "Say hello in one sentence.", model=args.model, cloud=True, api_key=key
        )
    except ResponseError as error:
        reasons = {
            401: "The API key is missing or invalid.",
            402: "Add usage credits to your Ollama account before retrying.",
            404: f"Ollama could not find {args.model}.",
            429: "The Ollama usage limit was reached. Wait for it to reset before retrying.",
        }
        reason = reasons.get(error.status_code, "Ollama rejected the request.")
        raise SystemExit(f"Ollama Cloud returned HTTP {error.status_code}. {reason}") from None
    except (ConnectionError, TransportError):
        raise SystemExit("Could not connect to https://ollama.com.") from None

    if not reply.strip():
        raise SystemExit("Ollama replied without answer text.")
    print(reply)


if __name__ == "__main__":
    main()
