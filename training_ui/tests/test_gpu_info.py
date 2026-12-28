import os
import sys
import unittest
from unittest.mock import patch

from diffsynth_webui.core import gpu_info


class GpuInfoTest(unittest.TestCase):
    def test_unavailable_sensor_does_not_hide_device(self):
        output = (
            "0, GPU-first, A, 1024, 128, 896, [N/A], 44\n"
            "1, GPU-second, B, 2048, 512, 1536, 0, [Not Supported]\n"
            "2, GPU-third, C, 1024, 0, 1024, 12, 33\n"
        )
        with patch.object(gpu_info.shutil, "which", return_value="nvidia-smi"), \
             patch.object(gpu_info, "_run", return_value=output), \
             patch.dict(sys.modules, {"torch": None}), \
             patch.dict(os.environ, CUDA_VISIBLE_DEVICES="1,0,2"):
            devices = gpu_info.get_gpus()

        self.assertEqual([gpu["name"] for gpu in devices], ["B", "A", "C"])
        self.assertEqual([gpu["index"] for gpu in devices], [0, 1, 2])
        self.assertEqual([gpu["temperature"] for gpu in devices], [None, 44, 33])
        self.assertEqual([gpu["utilization"] for gpu in devices], [0, None, 12])
        self.assertEqual(devices[0]["memory_free_mb"], 1536)

    def test_invalid_required_fields_are_still_rejected(self):
        output = "0, GPU-first, A, invalid, 0, 512, 0, 30"
        with patch.object(gpu_info.shutil, "which", return_value="nvidia-smi"), \
             patch.object(gpu_info, "_run", return_value=output):
            self.assertEqual(gpu_info._nvidia_gpus(), [])
