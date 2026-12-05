#!/usr/bin/env python3
"""Runs one of the plugin's hooks: run.py <session-start|user-prompt|pre-tool|post-tool|post-failure|stop>."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from nsit.hooks import main  # noqa: E402

sys.exit(main())
