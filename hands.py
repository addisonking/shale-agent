"""One mouse and one keyboard, and more than one agent that wants them: Shale's own, when you say something, and whoever came in through
mcp_server.py. Taking turns is a file lock, so it works between processes and lets go by itself when one of them dies."""
import fcntl
import os
import time
from contextlib import contextmanager
from typing import Iterator

LOCK = f"/tmp/shale-hands-{os.getuid()}.lock"


@contextmanager
def hold(patience: float = 0.0, voice: bool = False) -> Iterator[bool]:
    """Whether we got them. `voice`: this is what the user just said, and leaves a mark, so the other one knows the screen isn't as it saw it."""
    fd = os.open(LOCK, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        until, got = time.monotonic() + patience, False
        while not got:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                got = True
            except OSError:
                if time.monotonic() >= until:
                    break
                time.sleep(0.02)
        if voice:
            _mark(fd)
        try:
            yield got
        finally:
            if voice:
                _mark(fd)
    finally:
        os.close(fd)


def _mark(fd: int) -> None:
    os.pwrite(fd, f"{time.time():.6f}".ljust(20).encode(), 0)


def last_voice() -> float:
    """When a spoken command last began or ended. 0: never."""
    try:
        with open(LOCK) as f:
            return float(f.read(20) or 0)
    except (OSError, ValueError):
        return 0.0
