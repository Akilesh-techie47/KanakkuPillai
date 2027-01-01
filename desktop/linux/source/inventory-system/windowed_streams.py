"""Provide usable standard streams for third-party code in windowed builds."""
import os
import sys
from constants import CANDIDATE_DATA_DIR

if sys.stdout is None or sys.stderr is None:
    log_dir = os.path.join(
        os.environ.get("APPDATA", os.path.expanduser("~")), CANDIDATE_DATA_DIR
    )
    os.makedirs(log_dir, exist_ok=True)
    stream = open(os.path.join(log_dir, "startup.log"), "a", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream
