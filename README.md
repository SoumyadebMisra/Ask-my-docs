# Ask My Docs

Upload a folder or ZIP of Markdown and text files, ask a question, and open the cited passages. The app uses MiniLM for semantic retrieval, Chroma for vector search, and Ollama, OpenAI, or Gemini for answers.

## Run locally

Use Python 3.12. From the project root, with Ollama running:

```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
ollama pull llama3
.venv/bin/python -m streamlit run app.py
```

Try **Try sample documents**, then ask “How long do I have to send back an overseas order?” The first index loads the embedding model. The app accepts up to 100 UTF-8 documents per project, with 512 KiB of text for guests and 2 MiB for signed-in members. Each browser session has its own index and chat. **Clear documents** removes both from the session.

Run the tests with `.venv/bin/python -m unittest discover -s tests -v`.

## Versioned workspace preview

The React and FastAPI workspace is a separate entry point for comparing saved versions and editing from cited evidence. See the [workspace guide](docs/10-workspace.md) to run the preview and verify it against staging copies before switching the public app.

## Project workspace

From the home page, choose **Log in**, **Sign up**, or **Continue as guest**. Guests can upload a temporary folder and use cited search. Signed-in members can save up to five private projects, preview and approve edits, and export the revised folder as a ZIP. Saved projects expire 30 days after upload. Approved edits are saved as new versions. Open **Version history** to inspect, export, or restore an earlier snapshot.

For staging and hosted setup, follow [authentication](docs/04-auth.md), [Supabase storage and cleanup](docs/05-persistence.md), [guest and member permissions](docs/06-guest-permissions.md), [rate limiting](docs/07-rate-limits.md), and [version history and upload budgets](docs/08-versions.md). For a global public demo without hosted model calls, set `ASK_DOCS_BACKEND = "search"`.

## Choose an answer model

Use **Answer provider** and **Answer model** in the sidebar to switch for the next question. The MiniLM document index and chat history stay available when you switch.

Local Ollama offers `llama3`, `mistral`, and OpenAI’s open-weight `gpt-oss:20b` and `gpt-oss:120b`. Install the model you want in Ollama before selecting it. To show other models, set `OLLAMA_LOCAL_MODELS` to a comma-separated list of installed model names. An existing `OLLAMA_MODEL` setting still supplies the first local option when no list is set.

Cloud mode offers `glm-5.3-flash`, `gpt-oss:20b`, and `gemma4:31b`. Use `OLLAMA_CLOUD_MODELS` in the server environment or Streamlit secrets to choose which models appear. The first entry in either list is the default. Cloud availability depends on the account behind the API key.

### Run OpenAI's open-weight models locally

With Ollama running, install the smaller model with `ollama pull gpt-oss:20b`. Then choose **Local Ollama → gpt-oss:20b**. Local inference runs on the machine hosting Streamlit and uses no hosted API credits. The 20B model needs roughly 16 GB of memory, and the 120B model is intended for substantially larger hardware. The hosted Streamlit app uses its configured cloud provider. [OpenAI's gpt-oss release](https://openai.com/index/introducing-gpt-oss/) · [Download with Ollama](https://ollama.com/library/gpt-oss)

## Use OpenAI

Add these settings to your local `.streamlit/secrets.toml` or your Streamlit Cloud app's **Secrets**.

```toml
ASK_DOCS_BACKEND = "openai"
OPENAI_API_KEY = "your OpenAI API key"
```

The app sends the question and retrieved passages to OpenAI's Responses API. GPT-6 Luna is first in the model picker. Set `OPENAI_MODELS` to a comma-separated list to choose different models. The first entry is the default.

Run `.venv/bin/python -m generation --provider openai` to test the connection from the project root. The command uses the same OpenAI adapter as the app. [OpenAI API setup](https://developers.openai.com/api/docs/quickstart)

## Use Gemini on the free tier

Create an API key for an unbilled project in [Google AI Studio](https://aistudio.google.com/apikey). Add these settings to Streamlit Cloud's **Secrets** or your local `.streamlit/secrets.toml`.

```toml
ASK_DOCS_BACKEND = "gemini"
GEMINI_API_KEY = "your Gemini API key"
```

This setting offers only Gemini 3.1 Flash-Lite. Free-tier quota is shared by the Google project. If the quota is reached, visitors can still read retrieved passages. Google may use data sent through the free tier to improve its products, so use public or sample documents. [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.1-flash-lite) · [Rate limits](https://ai.google.dev/gemini-api/docs/rate-limits) · [Data terms](https://ai.google.dev/gemini-api/terms#data-use-unpaid)

Use the free Gemini mode for an eligible audience. Google's terms require paid service for API clients offered in the EEA, UK, or Switzerland, and restrict clients likely to be accessed by minors. This app has no geographic or age gating. For a public demo with no model calls or API credits, use `ASK_DOCS_BACKEND = "search"`. [Gemini API use restrictions](https://ai.google.dev/gemini-api/terms#use-restrictions)

To test the connection from the project root, run `.venv/bin/python -m generation --provider gemini`.

## Deploy on Streamlit Community Cloud

Connect this GitHub repository in [Streamlit Community Cloud](https://share.streamlit.io/), choose the branch containing the app, and set the entry point to `app.py`. Choose Python 3.12 under Advanced settings and add the following secrets for hosted answers.

```toml
ASK_DOCS_BACKEND = "cloud"
OLLAMA_API_KEY = "your Ollama Cloud key"
```

Cloud answers default to `glm-5.3-flash`. To verify the connection locally, set `OLLAMA_API_KEY` in the environment or the existing Streamlit secrets location and run `.venv/bin/python -m generation` from the project root. Add `--model MODEL_NAME` to test a specific cloud model.

Set `ASK_DOCS_BACKEND = "cloud"` by itself to enable passage search without a generation key. Ollama Cloud receives the question and retrieved passages when generation is configured. Keep the key in Streamlit secrets or in the environment. [Ollama Cloud setup](https://docs.ollama.com/cloud)

If Ollama Cloud returns HTTP 402, document search still works. Expand **Retrieved passages** beneath the answer. To restore generated answers, check the credits on the account that owns the key. [Ollama Cloud usage](https://docs.ollama.com/cloud/usage)
