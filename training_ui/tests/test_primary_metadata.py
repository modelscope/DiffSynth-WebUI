import tempfile
import unittest
from pathlib import Path

from diffsynth_webui.core import config
from diffsynth_webui.datasets import editing, storage


class PrimaryMetadataTest(unittest.TestCase):
    def test_first_primary_skips_field_attachments(self):
        row = {"image": ["_fields/a/ref/b.png", "a.png", "b.png"], "prompt": "example"}
        self.assertEqual(storage.primary_media(row, "image"), "a.png")
        self.assertEqual(list(storage.primary_files(row, "image")), ["a.png", "b.png"])

    def test_windows_and_posix_paths_cannot_name_the_same_target_twice(self):
        rows = [{"video": [r"clips\a.mp4"]}, {"video": "clips/a.mp4"}]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            storage.validate_unique_targets(rows, "video")

    def test_deleting_a_target_keeps_a_secondary_reference(self):
        with tempfile.TemporaryDirectory() as folder, config.dataset_scope(Path(folder)):
            root = Path(folder) / "example"
            root.mkdir()
            target = root / "shared.png"
            target.write_bytes(b"shared")
            rows = [
                {"image": ["shared.png"], "prompt": "remove"},
                {"image": "cover.png", "input_image": "shared.png", "prompt": "keep"},
            ]
            storage.write_metadata("example", rows)
            editing.patch_samples("example", {"revision": storage.revision("example"), "remove": [0]})
            self.assertEqual(storage.read_metadata("example"), rows[1:])
            self.assertEqual(target.read_bytes(), b"shared")
