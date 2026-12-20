"""Verify the public entry point and retrieval using a disposable guest session."""

import argparse
from http.cookiejar import CookieJar
from io import BytesIO
import json
from time import monotonic, sleep
from urllib.request import HTTPCookieProcessor, Request, build_opener
from zipfile import ZipFile


def smoke(origin: str):
    origin = origin.rstrip("/")
    client = build_opener(HTTPCookieProcessor(CookieJar()))

    def call(path, *, payload=None, raw=None, accept_json=True, timeout=60):
        headers = {"Origin": origin}
        if payload is not None:
            raw = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"
        with client.open(Request(origin + path, data=raw, headers=headers), timeout=timeout) as result:
            return json.load(result) if accept_json else result.read().decode()

    for attempt in range(90):
        try:
            assert call("/api/health", timeout=2)["ok"] is True
            break
        except OSError:
            if attempt == 89:
                raise
            sleep(1)

    page = call("/", accept_json=False)
    assert "Ask My Docs" in page and "/assets/" in page, "Missing React build"
    assert call("/api/session/guest", payload={})["member"] is False
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr("policies/returns.md", "# Returns\nInternational orders can be returned within 30 days.\n")
        archive.writestr("shipping.txt", "Standard delivery takes five business days.\n")
    project = call("/api/projects?name=Deployment%20smoke", raw=data.getvalue())
    path = f'/api/projects/{project["id"]}/conversation'
    picker = call(path + "/query", payload={"question": "How long do I have to send back an overseas order?"})
    assert picker["kind"] == "selection"
    start = monotonic()
    result = call(path + "/pending/" + picker["pending_id"], payload={"version_ids": picker["selected"]}, timeout=120)
    print(f"First query including model load: {monotonic() - start:.1f}s", flush=True)
    evidence = result["turn"]["evidence"][0]
    assert evidence["path"] == "policies/returns.md" and "30 days" in evidence["text"]
    assert evidence["version_label"] == "v1"
    start = monotonic()
    follow_up = call(path + "/query", payload={"question": "Does that apply to overseas orders?"})
    assert follow_up["kind"] == "answer"
    assert follow_up["turn"]["versions"][0]["label"] == "v1"
    print(f"Warm follow-up: {monotonic() - start:.1f}s", flush=True)
    call("/api/session/logout", payload={})
    print("React assets, guest upload, version confirmation and MiniLM retrieval passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin", help="The app's origin, such as http://localhost:8000")
    smoke(parser.parse_args().origin)
