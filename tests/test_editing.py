import unittest

from askmydocs.editing import ai_draft, check_draft, draft_edit
from askmydocs.workspace import Workspace


class EditingTests(unittest.TestCase):
    def setUp(self):
        self.workspace = Workspace([("notes/readme.md", b"Original\n")])
        self.addCleanup(self.workspace.close)

    def test_manual_draft_is_read_only_until_applied_and_stale_edits_fail(self):
        draft = draft_edit(self.workspace, "notes/readme.md", "Revised\n")
        self.assertIn("-Original\n+Revised", draft.diff())
        self.assertEqual(self.workspace.file(draft.source).read_text(), "Original\n")
        self.workspace.replace(draft.source, "Concurrent change\n")
        with self.assertRaisesRegex(ValueError, "out of date"):
            check_draft(self.workspace, draft)

    def test_ai_result_cannot_direct_an_edit_to_another_file(self):
        with self.assertRaisesRegex(ValueError, "valid edit"):
            ai_draft(self.workspace, "notes/readme.md", "Revise it",
                     lambda _: '{"file":"elsewhere.md","replacement":"Changed"}')
