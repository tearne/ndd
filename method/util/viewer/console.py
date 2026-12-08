# Terminal output: POS marks and colours, and commands echoed as they run.

import os
import subprocess
import sys

GREEN, YELLOW, RED, CYAN = "32", "33", "31", "36"  # ANSI colour codes


def run(cmd: str, **kwargs) -> subprocess.CompletedProcess:
    echo_command(cmd)
    return subprocess.run(f"set -o pipefail && {cmd}", shell=True, executable="/bin/bash", **kwargs)


def echo_command(cmd: str) -> None:
    print(styled(f"$ {cmd}", CYAN, sys.stdout))


def success(text: str) -> None:
    print(styled(f"✓ {text}", GREEN, sys.stdout))


def warn(text: str) -> None:
    print(styled(f"⚠ {text}", YELLOW, sys.stdout))


def error(text: str) -> None:
    print(styled(f"✗ {text}", RED, sys.stderr), file=sys.stderr)


def styled(text: str, code: str, stream) -> str:
    if stream.isatty() and "NO_COLOR" not in os.environ:
        return f"\033[{code}m{text}\033[0m"
    return text


