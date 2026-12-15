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
LOCAL_MODELS = ("llama3", "mistral")
OPENAI_MODELS = ("gpt-6-luna", "gpt-6.2-sol")


def setting(name: str, default: str = "") -> str:
    if name in os.environ:
        return os.environ[name]
    try:
        return secrets.get(name, default)
    except StreamlitSecretNotFoundError:
        return default


def model_choices(*, provider: str) -> tuple[str, ...]:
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Send one request through an answer provider.")
    parser.add_argument("--provider", choices=("ollama", "openai"), default="ollama")
    parser.add_argument("--model", help="Model name for the selected provider")
    args = parser.parse_args()
    use_openai = args.provider == "openai"
    key_name = "OPENAI_API_KEY" if use_openai else "OLLAMA_API_KEY"
    key = setting(key_name).strip()
    if not key:
        raise SystemExit(f"{key_name} is missing from the environment and Streamlit secrets.")
    provider = "openai" if use_openai else "cloud"
    label = "OpenAI" if use_openai else "Ollama Cloud"
    model = args.model or model_choices(provider=provider)[0]

    try:
        prompt = "Say hello in one sentence."
        if use_openai:
            reply = generate_openai_answer(prompt, model=model, api_key=key)
        else:
            reply = generate_answer(prompt, model=model, cloud=True, api_key=key)
    except (ResponseError, APIStatusError) as error:
        reasons = {
            401: "Check the API key.",
            402: "Check the account's usage credits.",
            403: "Check project access.",
            404: f"Check availability of {model}.",
            429: "Check the account's quota and rate limits.",
        }
        reason = reasons.get(error.status_code, "The provider rejected the request.")
        raise SystemExit(f"{label} returned HTTP {error.status_code}. {reason}") from None
    except (APIConnectionError, ConnectionError, TransportError):
        raise SystemExit(f"Could not connect to {label}.") from None

    if not reply.strip():
        raise SystemExit("The provider returned no answer text.")
    print(reply)


if __name__ == "__main__":
    main()
