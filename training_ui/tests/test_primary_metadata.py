import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from diffsynth_webui import config, datasets


class PrimaryMetadataTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        (root / "example").mkdir()
        patcher = patch.object(config, "DATASETS_ROOT", root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_edit_matches_the_primary_path_inside_a_list(self):
        row = {"image": ["_fields/a/ref/b.png", "a.png"], "prompt": "old", "weight": 2}
        datasets.write_metadata("example", [row])
        datasets.upsert_item("example", "a.png", "new")
        self.assertEqual(datasets.read_metadata("example"), [dict(row, prompt="new")])

    def test_remove_only_matches_the_primary_media(self):
        target = {"video": ["clips/a.mp4"], "prompt": "target"}
        other = {"image": "cover.png", "video": "clips/a.mp4", "prompt": "keep"}
        datasets.write_metadata("example", [target, other])
        datasets.remove_item("example", "clips/a.mp4")
        self.assertEqual(datasets.read_metadata("example"), [other])

    def test_windows_and_posix_separators_refer_to_the_same_item(self):
        datasets.upsert_item("example", r"clips\a.mp4", "first")
        datasets.upsert_item("example", "clips/a.mp4", "second")
        self.assertEqual(datasets.read_metadata("example"), [{"video": "clips/a.mp4", "prompt": "second"}])
        datasets.remove_item("example", r"clips\a.mp4")
        self.assertEqual(datasets.read_metadata("example"), [])
