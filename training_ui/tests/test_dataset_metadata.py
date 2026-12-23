import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from diffsynth_webui import config, datasets


class DatasetMetadataTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        (root / "example").mkdir()
        patcher = patch.object(config, "DATASETS_ROOT", root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_edit_preserves_prompts_containing_unicode_line_separators(self):
        rows = [
            {"image": "first.png", "prompt": "sky\u2028sea\u2029land\u0085sun"},
            {"image": "second.png", "prompt": "old"},
        ]
        datasets.write_metadata("example", rows)
        datasets.upsert_item("example", "second.png", "new")
        self.assertEqual(datasets.read_metadata("example"), [rows[0], {**rows[1], "prompt": "new"}])

    def test_utf8_signature_and_invalid_lines(self):
        path = datasets.metadata_path("example")
        path.write_bytes(b'\xef\xbb\xbf{"image":"a.png"}\r\ninvalid\r\n\r\n{"image":"b.png"}')
        self.assertEqual(datasets.read_metadata("example"), [{"image": "a.png"}, {"image": "b.png"}])
