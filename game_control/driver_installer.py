from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


class DriverInstallError(RuntimeError):
    """Raised when an approved official driver installation cannot complete."""


@dataclass(frozen=True, slots=True)
class DriverInstallResult:
    mode: str
    restart_required: bool


class DriverInstaller:
    """Runs bundled scripts that download and invoke only official driver installers."""

    _SCRIPTS = {
        "fakerinput": "install_fakerinput.ps1",
        "interception": "install_interception.ps1",
    }
    _PACKAGES = {
        "fakerinput": "FakerInput_Setup_0.1.1_x64.msi",
        "interception": "Interception.zip",
    }

    def install(self, mode: str) -> DriverInstallResult:
        if os.name != "nt":
            raise OSError("驱动安装仅支持 Windows")
        script = self._script_path(mode)
        package = self._package_path(mode)
        command = [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
            "-PackagePath",
            str(package),
        ]
        completed = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        output = "\n".join(value for value in (completed.stdout, completed.stderr) if value).strip()
        if completed.returncode != 0:
            detail = output[-1500:] if output else "未返回详细错误"
            raise DriverInstallError(f"安装脚本执行失败（退出码 {completed.returncode}）：\n{detail}")
        return DriverInstallResult(mode=mode, restart_required="RESTART_REQUIRED" in output)

    @classmethod
    def _script_path(cls, mode: str) -> Path:
        try:
            script_name = cls._SCRIPTS[mode]
        except KeyError as exc:
            raise ValueError(f"不支持的驱动安装模式：{mode}") from exc
        resource_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
        path = resource_root / "scripts" / script_name
        if not path.is_file():
            raise DriverInstallError(f"未找到内置安装脚本：{path}")
        return path

    @classmethod
    def _package_path(cls, mode: str) -> Path:
        try:
            package_name = cls._PACKAGES[mode]
        except KeyError as exc:
            raise ValueError(f"不支持的驱动安装模式：{mode}") from exc
        resource_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
        path = resource_root / "drivers" / "packages" / package_name
        if not path.is_file():
            raise DriverInstallError(f"未找到内置驱动安装包：{path}")
        return path
