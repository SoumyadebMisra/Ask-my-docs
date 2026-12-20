# 06 Guest and member actions

| Action | Guest | Signed-in member |
|---|---|---|
| Upload and browse Markdown or text | Temporary session | Saved when storage is configured |
| Ask about the current project | Yes | Yes |
| Open a saved project | No | Own projects |
| Add, replace, or remove files | No | Own projects |

Choose **Continue as guest** to import a temporary project. Sign out to release the active project and local state. The app checks the member identity in the action handlers as well as hiding or disabling file update controls.

Test a guest, a verified member, and another member in staging. Verify that guests can preview files, the owner can update a file and save a version, and the other member cannot open an owner-only project.
