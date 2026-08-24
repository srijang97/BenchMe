"""Command wrapper for the guarded OpenCode Go synthetic live gates."""

from __future__ import annotations

import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from miner.opencode_synthetic_gates import main  # noqa: E402


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
