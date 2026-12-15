# Ask My Docs

Upload a folder or ZIP of Markdown and text files, ask a question, and open the cited passages. The app uses MiniLM for semantic retrieval, Chroma for vector search, and Ollama for answers.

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

## Deploy on Streamlit Community Cloud

Connect this GitHub repository in [Streamlit Community Cloud](https://share.streamlit.io/), choose the branch containing the app, and set the entry point to `app.py`. Choose Python 3.12 under Advanced settings and add the following secrets for hosted answers.

```toml
ASK_DOCS_BACKEND = "cloud"
OLLAMA_MODEL = "gemma4:31b"
OLLAMA_API_KEY = "your Ollama Cloud key"
```

Set `ASK_DOCS_BACKEND = "cloud"` by itself to enable passage search without a generation key. Ollama Cloud receives the question and retrieved passages when generation is configured. Keep the key in Streamlit secrets or in the environment. [Ollama Cloud setup](https://docs.ollama.com/cloud)

If Ollama Cloud returns HTTP 402, document search still works. Expand **Retrieved passages** beneath the answer. To restore generated answers, check the selected model and the credits on the account that owns the key. [Ollama Cloud usage](https://docs.ollama.com/cloud/usage)
