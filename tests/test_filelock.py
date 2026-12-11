"""Offline test of the file lock: a second holder is refused without waiting, and a blocking lock waits for the first.
Run: python3 tests/test_filelock.py"""
import os, sys, tempfile, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "stashnet"))
import filelock

def check(c, m): print(("PASS " if c else "FAIL ") + m); assert c, m

folder = tempfile.mkdtemp()
path = os.path.join(folder, "lock")

first = open(path, "a+")
filelock.lock(first)
second = open(path, "a+")
try:
    filelock.lock(second, blocking=False)
    refused = False
except OSError:
    refused = True
check(refused, "a second holder is refused without waiting")
second.close()

released = threading.Event()
def hold():
    time.sleep(0.3)
    first.close()
    released.set()
threading.Thread(target=hold).start()
started = time.monotonic()
filelock.lock(open(path, "a+"))
waited = time.monotonic() - started
check(released.is_set() and waited >= 0.2, f"a blocking lock waits for the holder ({waited:.2f}s)")
