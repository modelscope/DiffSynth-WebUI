import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class PathSettingsTests(unittest.TestCase):
    def test_custom_home_and_path_precedence(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder).resolve()
            env = dict(os.environ, DIFFSYNTH_WEBUI_HOME=str(home))
            env.pop("DIFFSYNTH_DATASETS_ROOT", None)
            env.pop("DIFFSYNTH_OUTPUTS_ROOT", None)
            script = """
import json
import os
from pathlib import Path
from diffsynth_webui.core import config, settings

def roots():
    values = settings.get_all()
    return [str(config.resolve_webui_path(values[key])) for key in ("MODEL_SAVE_ROOT", "DATASETS_ROOT")]

home = Path(os.environ["DIFFSYNTH_WEBUI_HOME"])
defaults = roots()
os.environ["DIFFSYNTH_OUTPUTS_ROOT"] = str(home / "custom")
override = roots()
settings.set_many({"MODEL_SAVE_ROOT": str(home / "saved")})
print(json.dumps([defaults, override, roots()]))
"""
            result = subprocess.check_output([sys.executable, "-c", script], env=env, text=True)
            defaults, override, saved = json.loads(result)
            self.assertEqual(defaults, [str(home / "outputs"), str(home / "datasets")])
            self.assertEqual(override, [str(home / "custom"), str(home / "datasets")])
            self.assertEqual(saved, [str(home / "saved"), str(home / "datasets")])
