# Ask My Docs

Ask questions about saved document versions, open cited passages, compare snapshots, and save reviewed edits. The React workspace uses FastAPI, MiniLM, Chroma, Auth0 and Supabase.

## Run locally

Use Python 3.12 and Node.js 22.

```sh
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm --prefix web ci
cp -n .env.example .env
.venv/bin/python -m uvicorn askmydocs.service.api:app --env-file .env --host 127.0.0.1 --port 8000
```

Run `npm --prefix web run dev` in another terminal and open `http://localhost:5173`. Choose **Continue as guest**, import the `company-doc` folder, and ask “How long do I have to send back an overseas order?” Choose **v1** when prompted. The first query loads the embedding model.

For member access, configure [Auth0](docs/04-auth.md) and [private project storage](docs/05-persistence.md). The API also enforces the existing [usage limits](docs/07-rate-limits.md) and [version and upload budgets](docs/08-versions.md).

## Model providers

Set `ASK_DOCS_BACKEND=search` to use version comparisons and retrieved passages without hosted model requests. This is the staging default. To enable generated answers, configure the provider on the server.

| Provider | Server settings |
|---|---|
| Local Ollama | `ASK_DOCS_BACKEND=local`, run Ollama on port 11434 |
| Ollama Cloud | `ASK_DOCS_BACKEND=cloud`, `OLLAMA_API_KEY` |
| OpenAI | `ASK_DOCS_BACKEND=openai`, `OPENAI_API_KEY` |
| Gemini | `ASK_DOCS_BACKEND=gemini`, `GEMINI_API_KEY` |

The first configured model is used. Set `OLLAMA_LOCAL_MODELS`, `OLLAMA_CLOUD_MODELS`, or `OPENAI_MODELS` to change the corresponding model list. See [AI edit setup](docs/10-workspace.md#edit-requests-in-chat) for the separate editing controls.

## Verify and deploy

Run `.venv/bin/python -m unittest discover -s tests -v` and `npm --prefix web run build`. The [workspace guide](docs/10-workspace.md) explains version resolution and the citation-to-save path.

Follow the [deployment guide](docs/11-deployment.md) to start a staging service, configure Auth0 and Supabase, and verify the production container before switching the public link.
