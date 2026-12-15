"""Small Ollama adapter shared by the local and hosted app."""

import requests


def generate_answer(prompt: str, *, model: str, cloud: bool, api_key: str = "") -> str:
    payload = {"model": model, "stream": False, "options": {"temperature": 0}}
    if cloud:
        url = "https://ollama.com/api/chat"
        headers = {"Authorization": f"Bearer {api_key}"}
        payload["messages"] = [{"role": "user", "content": prompt}]
    else:
        url = "http://127.0.0.1:11434/api/generate"
        headers = {}
        payload["prompt"] = prompt
        payload["options"]["num_predict"] = 160

    response = requests.post(url, headers=headers, json=payload, timeout=(5, 120))
    response.raise_for_status()
    result = response.json()
    return result["message"]["content"] if cloud else result["response"]
