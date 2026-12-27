import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from diffsynth_webui import artifacts


class LossCsvTests(unittest.TestCase):
    def read(self, text):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            (output / "loss.csv").write_text(text, encoding="utf-8")
            with patch.object(artifacts, "_output_dir", return_value=output):
                return artifacts.read_loss("task")

    def test_bad_rows_do_not_hide_later_steps(self):
        data = (
            "key,step,value\n"
            "loss,1.0,3.25\n"
            "loss,1e999,4\n"
            "loss,-inf,5\n"
            "loss,2,nan\n"
            "learning_rate,2,1e-4\n"
            "loss,3\n"
            "loss,4,0\n"
        )
        self.assertEqual(self.read(data), [{"step": 1, "loss": 3.25}, {"step": 4, "loss": 0.0}])

    def test_byte_order_mark_is_not_part_of_the_first_field(self):
        self.assertEqual(self.read("\ufeffkey,step,value\nloss,3,0.25\n"), [{"step": 3, "loss": 0.25}])

    def test_incomplete_header(self):
        self.assertEqual(self.read("key,step\nloss,1\n"), [])
        self.assertEqual(self.read("key,value\nloss,3\n"), [])
