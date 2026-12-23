"""Permet ``python -m similarite`` en plus de ``python -m similarite.cli``."""

from __future__ import annotations

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
