"""Gunicorn settings for the container image (any can be overridden on the command line)."""

import os

bind = f"0.0.0.0:{os.environ.get('PORT', '8000')}"
workers = int(os.environ.get("WEB_CONCURRENCY", "2"))
# Requests mostly wait on upstream APIs (routing, forecasts), so threads carry
# the concurrency; a plan can take several seconds, well inside the timeout.
worker_class = "gthread"
threads = int(os.environ.get("GUNICORN_THREADS", "8"))
timeout = 90
graceful_timeout = 20
keepalive = 5
accesslog = "-"
# Runtime management socket: not used in a container (and needs a home directory).
control_socket_disable = True
