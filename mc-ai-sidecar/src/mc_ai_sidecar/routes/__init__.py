"""Top-level FastAPI route modules for mc-ai-sidecar."""

from __future__ import annotations

from . import health, v1

__all__ = ["health", "v1"]
