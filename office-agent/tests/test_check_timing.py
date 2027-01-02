"""Exercise check.sh with synthetic commands only, including cancellation on Linux."""

import re
import shutil
import signal
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check.sh"
pytestmark = pytest.mark.skipif(
    sys.platform != "linux" or not shutil.which("bash"), reason="Linux Bash timing"
)


@pytest.mark.parametrize(
    ("mode", "status", "phases"),
    [("full", 0, 4), ("fast", 0, 3), ("fail", 37, 2), ("cancel", -signal.SIGTERM, 2)],
)
def test_optional_check_timing(tmp_path: Path, mode: str, status: int, phases: int) -> None:
    script = tmp_path / "scripts" / "check.sh"
    script.parent.mkdir()
    (tmp_path / "frontend").mkdir()
    source = SCRIPT.read_text(encoding="utf-8")
    script.write_text(source, encoding="utf-8")
    bash = shutil.which("bash")
    dirname = shutil.which("dirname")
    assert bash and dirname
    (tmp_path / "dirname").symlink_to(dirname)
    commands = "npm npm npx ruff ruff mypy lint-imports python python python python pytest".split()
    for name in set(commands):
        stub = tmp_path / name
        stub.write_text(
            f"#!{bash}\n"
            'echo "step ${0##*/} $*"\n'
            'if [[ ${0##*/} == ruff ]]; then\n'
            '  case "$MODE" in\n'
            '    fail) exit 37 ;;\n'
            '    cancel) kill -TERM "$PPID" ;;\n'
            '  esac\n'
            'fi\n',
            encoding="utf-8",
        )
        stub.chmod(0o700)

    def run(**options: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [bash, str(script), *(["--fast"] if mode == "fast" else [])],
            cwd=tmp_path,
            env={"PATH": str(tmp_path), "MODE": mode, "COSCRIBE_COVERAGE": "1", **options},
            capture_output=True,
            text=True,
            timeout=15,
        )

    plain = run()
    timed = run(COSCRIBE_CHECK_TIMING="1")
    assert plain.returncode == timed.returncode == status
    assert plain.stdout == timed.stdout and not plain.stderr
    steps = re.findall(r"^step (\S+)", plain.stdout, re.MULTILINE)
    assert steps == (commands[:4] if status else commands[:11] if mode == "fast" else commands)
    assert ("All checks passed." in plain.stdout) == (status == 0)
    if mode == "full":
        expected = "step pytest -q -n 4 --reruns 1 --cov --cov-report=term --cov-report=xml"
        assert expected in plain.stdout
    if Path("/proc/uptime").is_file():
        assert re.fullmatch("".join(fr"{i} [0-9]+\n" for i in range(1, phases + 1)), timed.stderr)
    script.write_text(source.replace("/proc/uptime", "missing-clock"), encoding="utf-8")
    unavailable = run(COSCRIBE_CHECK_TIMING="1")
    assert unavailable.returncode == status
    assert unavailable.stdout == plain.stdout and not unavailable.stderr
