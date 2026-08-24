"""Small command wrapper for the OpenCode Go full-pilot controller."""

from __future__ import annotations

import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from miner.opencode_full_pilot import main  # noqa: E402


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
