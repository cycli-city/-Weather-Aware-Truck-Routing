"""Settings for the automated test suite.

Loads the production settings module unchanged, after providing the few
environment values tests need, so tests exercise the real configuration.
"""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-not-a-secret")
os.environ.setdefault("CACHE_BACKEND", "locmem")
os.environ.setdefault("THROTTLE_PLAN_RATE", "1000/minute")
os.environ.setdefault("THROTTLE_CORRIDOR_RATE", "1000/minute")
os.environ.setdefault("THROTTLE_GEOCODE_RATE", "1000/minute")

from config.settings import *  # noqa: F403
