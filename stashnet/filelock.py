"""An exclusive lock on an open file, the same on Linux, macOS and Windows. The lock is released when the file is closed."""
import os
import time


def lock(f, blocking=True):
    """Locks the open file f. With blocking=False, raises OSError at once when another holder has it."""
    if os.name != "nt":
        import fcntl
        fcntl.flock(f, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        return
    import msvcrt
    f.seek(0)
    while True:
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            return
        except OSError:
            if not blocking:
                raise
            time.sleep(0.05)
