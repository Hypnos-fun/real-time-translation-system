import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine.transcriber import WhisperTranscriber


class _DummyDllHandle:
    def __init__(self, path: str):
        self.path = path

    def close(self):
        return None


class TestTranscriberCudaRuntimeDirs(unittest.TestCase):
    def test_registers_nvidia_bin_dirs_on_windows(self):
        if os.name != "nt":
            self.skipTest("Windows-only CUDA DLL registration")

        old_path = os.environ.get("PATH", "")
        old_registered = WhisperTranscriber._CUDA_DLL_DIRS_REGISTERED
        old_handles = list(WhisperTranscriber._CUDA_DLL_DIR_HANDLES)

        with tempfile.TemporaryDirectory() as tmp:
            site_root = Path(tmp) / "Lib" / "site-packages"
            cublas_bin = site_root / "nvidia" / "cublas" / "bin"
            cudnn_bin = site_root / "nvidia" / "cudnn" / "bin"
            cublas_bin.mkdir(parents=True)
            cudnn_bin.mkdir(parents=True)

            try:
                WhisperTranscriber._CUDA_DLL_DIRS_REGISTERED = False
                WhisperTranscriber._CUDA_DLL_DIR_HANDLES = []

                with (
                    patch("engine.transcriber.site.getsitepackages", return_value=[str(site_root)]),
                    patch("engine.transcriber.site.getusersitepackages", return_value=str(site_root)),
                    patch("engine.transcriber.sys.prefix", tmp),
                    patch(
                        "engine.transcriber.os.add_dll_directory",
                        side_effect=lambda path: _DummyDllHandle(path),
                    ) as add_dll_directory,
                ):
                    registered = WhisperTranscriber._register_windows_cuda_runtime_dirs()

                self.assertIn(str(cublas_bin.resolve()), registered)
                self.assertIn(str(cudnn_bin.resolve()), registered)
                self.assertGreaterEqual(add_dll_directory.call_count, 2)
                self.assertIn(str(cublas_bin.resolve()), os.environ["PATH"])
                self.assertIn(str(cudnn_bin.resolve()), os.environ["PATH"])
            finally:
                os.environ["PATH"] = old_path
                WhisperTranscriber._CUDA_DLL_DIRS_REGISTERED = old_registered
                WhisperTranscriber._CUDA_DLL_DIR_HANDLES = old_handles


if __name__ == "__main__":
    unittest.main()
