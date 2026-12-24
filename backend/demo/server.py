"""Run the demo in a process of its own, for the browser tests and the screenshots."""

import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
START_TIMEOUT_S = 60


@contextmanager
def running_demo() -> Iterator[str]:
    """The address of a demo server that lives as long as the block."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    server = subprocess.Popen(  # noqa: S603 (our own module)
        [sys.executable, "-m", "demo", "--port", str(port)], cwd=BACKEND
    )
    try:
        deadline = time.monotonic() + START_TIMEOUT_S
        while not _healthy(url):
            if server.poll() is not None:
                raise RuntimeError("The demo did not start; see its output above")
            if time.monotonic() > deadline:
                raise RuntimeError(f"The demo did not answer within {START_TIMEOUT_S} s")
            time.sleep(0.2)
        yield url
    finally:
        server.terminate()
        server.wait(timeout=10)


def _healthy(url: str) -> bool:
    try:
        with urllib.request.urlopen(f"{url}/api/health", timeout=2) as response:  # noqa: S310
            return bool(response.status == 200)
    except OSError:
        return False
