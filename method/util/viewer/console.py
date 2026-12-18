# Terminal output: POS marks and colours, and commands echoed as they run. While the TUI holds
# the screen, each line goes to it instead, so nothing is drawn over the view.

import os
import subprocess
import sys
from collections.abc import Callable

GREEN, YELLOW, RED, CYAN = "32", "33", "31", "36"  # ANSI colour codes

# Set by the TUI while it holds the screen: called with each line and its colour code.
SINK: Callable[[str, str], None] | None = None


def run(cmd: str, **kwargs) -> subprocess.CompletedProcess:
    echo_command(cmd)
    return subprocess.run(f"set -o pipefail && {cmd}", shell=True, executable="/bin/bash", **kwargs)


def echo_command(cmd: str) -> None:
    emit(f"$ {cmd}", CYAN, sys.stdout)


def say(text: str) -> None:
    emit(text, "", sys.stdout)


def success(text: str) -> None:
    emit(f"✓ {text}", GREEN, sys.stdout)


def warn(text: str) -> None:
    emit(f"⚠ {text}", YELLOW, sys.stdout)


def error(text: str) -> None:
    emit(f"✗ {text}", RED, sys.stderr)


# Flushed at once, so a line reaches a log even when the viewer is killed.
def emit(text: str, code: str, stream) -> None:
    if SINK:
        SINK(text, code)
    else:
        print(styled(text, code, stream), file=stream, flush=True)


def styled(text: str, code: str, stream) -> str:
    if code and stream.isatty() and "NO_COLOR" not in os.environ:
        return f"\033[{code}m{text}\033[0m"
    return text
