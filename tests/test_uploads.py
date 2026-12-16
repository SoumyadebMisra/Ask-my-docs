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
