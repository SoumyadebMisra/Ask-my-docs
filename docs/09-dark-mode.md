# Dark mode

Open the three-dot menu at the top right of Ask My Docs and choose **Dark**, **Light**, or **System**. System follows your device’s appearance preference.

`.streamlit/config.toml` defines both palettes. Light uses the original colors, and Dark uses deep green surfaces with light text, teal buttons, and mint links. Streamlit applies the selected palette to the application and its widgets.

To preview locally, run `.venv/bin/python -m streamlit run app.py`. Switch between Light and Dark with the sidebar open and check that the upload controls and main page stay readable.
