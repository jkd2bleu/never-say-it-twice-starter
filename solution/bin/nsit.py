#!/usr/bin/env python3
"""nsit: keep the project's rules (why, who, where, until). See `nsit --help`."""
import os
import sys

# Print UTF-8 whatever the console's code page (cp1252 on Windows would fail on "—" or "·").
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from nsit.cli import main  # noqa: E402

sys.exit(main())
