"""Unit tests for the Python backend. Run with ``pnpm test`` or
``python3 -m unittest discover -s tests -t .`` from the repository root."""

import logging
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Decky Loader puts the plugin's py_modules folder on the import path; do the same here.
for path in (ROOT, os.path.join(ROOT, "py_modules")):
    if path not in sys.path:
        sys.path.insert(0, path)

# Keep expected warnings from the code under test out of the test output.
logging.getLogger().addHandler(logging.NullHandler())
