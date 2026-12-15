from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CommandResult:
    ok: bool
    stdout: str
    stderr: str
    exit_code: int


class DockerController:
    def __init__(self, compose_file: Path, container_name: str) -> None:
        self._compose_file = compose_file
        self._container_name = container_name

    def _run(self, args: list[str]) -> CommandResult:
        try:
            completed = subprocess.run(
                args,
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return CommandResult(False, "", str(exc), -1)
        return CommandResult(
            ok=completed.returncode == 0,
            stdout=completed.stdout or "",
            stderr=completed.stderr or "",
            exit_code=completed.returncode,
        )

    def is_running(self) -> bool:
        result = self._run(
            [
                "docker",
                "inspect",
                "--format",
                "{{.State.Running}}",
                self._container_name,
            ]
        )
        return result.ok and result.stdout.strip() == "true"

    def recreate(self) -> CommandResult:
        return self._run(
            [
                "docker",
                "compose",
                "-f",
                str(self._compose_file),
                "up",
                "-d",
                "--force-recreate",
                "cloudflared",
            ]
        )
