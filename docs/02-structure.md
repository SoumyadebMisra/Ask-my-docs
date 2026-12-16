# 02 Package structure

`app.py` starts Streamlit. `askmydocs.ui` renders the app and coordinates requests. The other package modules handle the source workspace, ingestion, vector search, answer formatting, and model providers. The standalone retrieval demo remains at the root.

Run `.venv/bin/python -m unittest discover -s tests -v`. Provider smoke tests still start with `.venv/bin/python -m generation --help`.
