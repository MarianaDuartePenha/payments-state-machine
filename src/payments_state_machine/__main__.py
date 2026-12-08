"""Permite `python -m payments_state_machine`."""

from .interfaces.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
