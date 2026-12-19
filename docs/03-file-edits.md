# 03 Manual and AI file edits

Manual and AI editing share a draft, a unified diff, and an explicit Apply button. The AI editor receives one file with an editor-specific prompt and must return replacement text in JSON. It has no file tools. Applying a valid draft updates one file and refreshes its search chunks. The ZIP export uses current workspace files.

For local development set `ASK_DOCS_DEV_EDIT=true`, run Streamlit on localhost, select a file, and choose **Edit file**. Select Local Ollama to try AI edits.
