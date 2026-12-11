import os
import sys

# Ensure project root is on sys.path so tests can import hasp.py
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# The developer's .env must not leak into the tests (hasp_settings reads it
# as defaults): every test sets what it needs.
os.environ["HASP_DOTENV"] = ""
os.environ.setdefault("HA_TOKEN", "test-token")

# HASP no longer configures itself on import (it does on startup): point it at the test environment once, so the tests
# find its HA clients and settings as before.
import hasp  # noqa: E402
import hasp_settings  # noqa: E402

hasp.configure(hasp_settings.load())
