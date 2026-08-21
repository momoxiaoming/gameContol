import subprocess
import unittest
from unittest.mock import patch

from game_control import driver_installer as module
from game_control.driver_installer import DriverInstaller


class DriverInstallerTests(unittest.TestCase):
    def test_source_install_scripts_are_available(self) -> None:
        self.assertTrue(DriverInstaller._script_path("fakerinput").is_file())
        self.assertTrue(DriverInstaller._script_path("interception").is_file())
        self.assertTrue(DriverInstaller._package_path("fakerinput").is_file())
        self.assertTrue(DriverInstaller._package_path("interception").is_file())

    def test_rejects_unknown_mode(self) -> None:
        with self.assertRaisesRegex(ValueError, "不支持"):
            DriverInstaller._script_path("unknown")

    def test_install_reports_restart_requested_by_script(self) -> None:
        completed = subprocess.CompletedProcess([], 0, "INSTALL_COMPLETED\nRESTART_REQUIRED\n", "")
        with patch.object(module.subprocess, "run", return_value=completed) as run:
            result = DriverInstaller().install("fakerinput")

        self.assertEqual(result.mode, "fakerinput")
        self.assertTrue(result.restart_required)
        command = run.call_args.args[0]
        self.assertTrue(any("install_fakerinput.ps1" in value for value in command))
        self.assertIn("-PackagePath", command)
        self.assertTrue(any("FakerInput_Setup_0.1.1_x64.msi" in value for value in command))


if __name__ == "__main__":
    unittest.main()
