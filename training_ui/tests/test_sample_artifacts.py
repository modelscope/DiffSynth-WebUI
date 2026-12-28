from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from diffsynth_webui.training import artifacts


class SampleArtifactsTest(unittest.TestCase):
    def samples(self, names, prompts):
        with TemporaryDirectory() as output:
            folder = Path(output) / "final_samples"
            folder.mkdir()
            for name in names:
                (folder / name).touch()
            run = SimpleNamespace(config={"samples": [{"prompt": p} for p in prompts]})
            task = SimpleNamespace(output_path=output, latest_run=run)
            files = artifacts._files(task)
            for file in files:
                file["preview"] = artifacts.preview_kind(Path(file["name"]))
            rows = artifacts._samples(task, files)
            return {row["name"]: row["prompt"] for row in rows}

    def test_missing_output_does_not_shift_prompts(self):
        names = ["sample_001.png", "sample_003.png", "sample_004.png"]
        prompts = self.samples(names, ["rain", "wind", "sun"])
        self.assertEqual(prompts, {names[0]: "rain", names[1]: "sun", names[2]: None})

    def test_only_unmatched_numbered_output_has_no_prompt(self):
        self.assertEqual(self.samples(["sample_003.png"], ["rain"]), {"sample_003.png": None})

    def test_numbering_matches_filtered_sampling_requests(self):
        names = ["sample_001.wav", "sample_002.wav"]
        self.assertEqual(self.samples(names, [" ", " bell "]), {names[0]: "bell", names[1]: None})

    def test_unnumbered_outputs_keep_their_existing_order(self):
        self.assertEqual(self.samples(["a.mp4", "b.mp4"], ["a", "b"]), {"a.mp4": "a", "b.mp4": "b"})
