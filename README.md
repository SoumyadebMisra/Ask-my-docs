# Ask My Docs

Upload a folder or ZIP of Markdown and text files, ask a question, and open the cited passages. The app uses MiniLM for semantic retrieval, Chroma for vector search, and Ollama or OpenAI for answers.

## Run locally

Use Python 3.12. From the project root, with Ollama running:

```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
ollama pull llama3
.venv/bin/python -m streamlit run app.py
```

Try **Try sample documents**, then ask “How long do I have to send back an overseas order?” The first index loads the embedding model. The app accepts up to 100 UTF-8 documents and 2 MB of text per upload. Each browser session has its own index and chat. **Clear documents** removes both from the session.

Run the unit tests with `.venv/bin/python -m unittest discover -s tests -v`.

## Choose an answer model

Use **Answer provider** and **Answer model** in the sidebar to switch for the next question. The MiniLM document index and chat history stay available when you switch.

Local Ollama offers `llama3` and `mistral` by default. Install the model you want in Ollama before selecting it. To show other models, set `OLLAMA_LOCAL_MODELS` to a comma-separated list of installed model names. An existing `OLLAMA_MODEL` setting still supplies the first local option when no list is set.

Cloud mode offers `glm-5.3-flash`, `gpt-oss:20b`, and `gemma4:31b`. Use `OLLAMA_CLOUD_MODELS` in the server environment or Streamlit secrets to choose which models appear. The first entry in either list is the default. Cloud availability depends on the account behind the API key.

## Use OpenAI

Add these settings to your local `.streamlit/secrets.toml` or your Streamlit Cloud app's **Secrets**.

```toml
ASK_DOCS_BACKEND = "openai"
OPENAI_API_KEY = "your OpenAI API key"
```

The app sends the question and retrieved passages to OpenAI's Responses API. GPT-6 Luna is first in the model picker. Set `OPENAI_MODELS` to a comma-separated list to choose different models. The first entry is the default.

Run `.venv/bin/python -m generation --provider openai` to test the connection from the project root. The command uses the same OpenAI adapter as the app. [OpenAI API setup](https://developers.openai.com/api/docs/quickstart)

## Deploy on Streamlit Community Cloud

Connect this GitHub repository in [Streamlit Community Cloud](https://share.streamlit.io/), choose the branch containing the app, and set the entry point to `app.py`. Choose Python 3.12 under Advanced settings and add the following secrets for hosted answers.

```toml
ASK_DOCS_BACKEND = "cloud"
OLLAMA_API_KEY = "your Ollama Cloud key"
```

Cloud answers default to `glm-5.3-flash`. To verify the connection locally, set `OLLAMA_API_KEY` in the environment or the existing Streamlit secrets location and run `.venv/bin/python -m generation` from the project root. Add `--model MODEL_NAME` to test a specific cloud model.

Set `ASK_DOCS_BACKEND = "cloud"` by itself to enable passage search without a generation key. Ollama Cloud receives the question and retrieved passages when generation is configured. Keep the key in Streamlit secrets or in the environment. [Ollama Cloud setup](https://docs.ollama.com/cloud)

If Ollama Cloud returns HTTP 402, document search still works. Expand **Retrieved passages** beneath the answer. To restore generated answers, check the credits on the account that owns the key. [Ollama Cloud usage](https://docs.ollama.com/cloud/usage)
