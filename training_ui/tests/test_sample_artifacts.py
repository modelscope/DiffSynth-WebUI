from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from diffsynth_webui import artifacts


class SampleArtifactsTest(unittest.TestCase):
    def samples(self, names, prompts):
        with TemporaryDirectory() as output:
            folder = Path(output) / "final_samples"
            folder.mkdir()
            for name in names:
                (folder / name).touch()
            run = SimpleNamespace(config={"samples": [{"prompt": p} for p in prompts]})
            task = SimpleNamespace(output_path=output, latest_run=run)
            with patch.object(artifacts.task_core, "get_task", return_value=task):
                rows = artifacts.list_samples("test")
            return {row["name"]: row["prompt"] for row in rows}

    def test_missing_output_does_not_shift_prompts(self):
        names = ["sample_001.png", "sample_003.png", "sample_004.png"]
        prompts = self.samples(names, ["rain", "wind", "sun"])
        self.assertEqual(prompts, {names[0]: "rain", names[1]: "sun", names[2]: None})

    def test_empty_prompt_keeps_its_position(self):
        names = ["sample_001.wav", "sample_002.wav"]
        self.assertEqual(self.samples(names, [" ", " bell "]), {names[0]: None, names[1]: "bell"})

    def test_unnumbered_outputs_keep_their_existing_order(self):
        self.assertEqual(self.samples(["a.mp4", "b.mp4"], ["a", "b"]), {"a.mp4": "a", "b.mp4": "b"})
