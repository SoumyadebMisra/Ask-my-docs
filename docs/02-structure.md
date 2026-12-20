# 02 Package structure

`web/src` contains the React workspace. `askmydocs/service/api.py` starts FastAPI and serves the compiled frontend. The service modules handle identity, version selection, retrieval, comparison, and editing. The shared Python modules handle source files, Chroma, model adapters, and private snapshot storage.

Run `.venv/bin/python -m unittest discover -s tests -v`. The standalone retrieval demo and provider smoke test remain at the repository root.
