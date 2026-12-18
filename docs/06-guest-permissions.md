# 06 Guest and member actions

| Action | Guest | Signed-in member |
|---|---|---|
| Upload and browse Markdown or text | Temporary session | Saved when storage is configured |
| Ask about the current project | Yes | Yes |
| Open a saved project | No | Own projects |
| Draft, approve, and export edits | No | Own or temporary project |

Choose **Continue as guest** to use a temporary workspace or the sample. Sign out to release the active project and local state. The app checks the member identity in the action handlers as well as hiding edit and export controls.

Local AI edits work for signed-in members using Local Ollama on localhost. Hosted AI edits are off by default. Enable `ASK_DOCS_HOSTED_AI_EDITS=true` only for an eligible Gemini audience. The server sends the selected file to Gemini in this mode. Keep the public app in passage-search mode for a global no-cost demo. Manual edits remain available to members in passage-search mode.

Test a guest, a verified member, and another member in staging. Verify that guests cannot edit or download, the owner can apply a diff and export, and the other member cannot open an owner-only project.
