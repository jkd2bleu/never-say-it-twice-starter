#!/usr/bin/env python3
"""Runs one of the plugin's hooks: run.py <session-start|user-prompt|pre-tool|post-tool|post-failure|stop>."""
import os
import sys

# Print UTF-8 whatever the console's code page (cp1252 on Windows would fail on "—" or "·").
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from nsit.hooks import main  # noqa: E402

sys.exit(main())
