import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from askmydocs.uploads import save_documents, zipped_documents


class UploadTests(unittest.TestCase):
    def test_zip_preserves_nested_document_paths(self):
        data = BytesIO()
        with ZipFile(data, "w") as archive:
            archive.writestr("folder/policies/returns.md", "30 days.")
            archive.writestr("folder/ignore.pdf", "ignored")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            count = save_documents(zipped_documents(data.getvalue()), root)
            self.assertEqual(count, 1)
            self.assertEqual((root / "folder/policies/returns.md").read_text(), "30 days.")
            self.assertFalse((root / "folder/ignore.pdf").exists())

    def test_zip_rejects_paths_outside_workspace(self):
        data = BytesIO()
        with ZipFile(data, "w") as archive:
            archive.writestr("../outside.md", "blocked")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaisesRegex(ValueError, "unsafe file path"):
                save_documents(zipped_documents(data.getvalue()), root / "workspace")
            self.assertFalse((root / "outside.md").exists())

    def test_guest_budget_applies_to_expanded_zip_and_folder_totals(self):
        from zipfile import ZIP_DEFLATED

        from askmydocs.uploads import GUEST_MAX_BYTES, MAX_BYTES, upload_budget

        self.assertEqual(upload_budget(member=False), GUEST_MAX_BYTES)
        self.assertEqual(upload_budget(member=True), MAX_BYTES)
        documents = [("a.txt", b"a" * GUEST_MAX_BYTES), ("b.txt", b"b")]
        data = BytesIO()
        with ZipFile(data, "w", compression=ZIP_DEFLATED) as archive:
            for name, content in documents:
                archive.writestr(name, content)
        self.assertLess(len(data.getvalue()), GUEST_MAX_BYTES)

        with self.assertRaisesRegex(ValueError, "512 KiB"):
            list(zipped_documents(data.getvalue(), max_bytes=GUEST_MAX_BYTES))
        with TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "512 KiB"):
                save_documents(documents, Path(directory), max_bytes=GUEST_MAX_BYTES)
        self.assertEqual(len(list(zipped_documents(data.getvalue(), max_bytes=MAX_BYTES))), 2)
