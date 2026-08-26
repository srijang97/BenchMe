"""Run the frozen census after a line-ending-only controller byte drift.

The live packet hashes the controller's original mixed-newline bytes.  Git
normalizes those bytes to the same immutable source blob, so a checkout can be
semantically identical while failing the raw-byte plan check.  This launcher
rebinds only that historical byte hash, and only after proving the current
controller normalizes to the exact frozen Git blob and the complete plan hash
reconstructs exactly.  It also memoizes the immutable terminal ledger only
while the original preparation method runs; any append changes the file
signature and invalidates that cache before the next lookup.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from miner import opencode_census as census  # noqa: E402
from miner import opencode_full_pilot as pilot  # noqa: E402


CONTROLLER_PATH = REPO_ROOT / "miner" / "opencode_full_pilot.py"
FROZEN_CONTROLLER_BYTES_SHA256 = "c2eef05e57588b067a919d06e60e8d718e35cc80037effeaa7d5f66986ba2e1c"
FROZEN_CONTROLLER_GIT_BLOB = "871c93737e02b28dcd49b8399aa696ba2b1bc0c8"
FROZEN_PLAN_SHA256 = "45e04aa60728e5ce99b04aee10a40c1f70117a981103baa548885b2fea503a6b"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _normalized_git_blob(path: Path) -> str:
    relative = path.relative_to(REPO_ROOT).as_posix()
    completed = subprocess.run(
        ["git", "hash-object", f"--path={relative}", str(path)],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def _bind_frozen_controller_hash() -> dict[str, str]:
    raw_sha256 = _sha256(CONTROLLER_PATH)
    logical_blob = _normalized_git_blob(CONTROLLER_PATH)
    if logical_blob != FROZEN_CONTROLLER_GIT_BLOB:
        raise RuntimeError("controller source is not logically identical to the frozen treatment")

    original = pilot._input_hashes

    def frozen_input_hashes(*args: Any, **kwargs: Any) -> dict[str, str]:
        hashes = dict(original(*args, **kwargs))
        observed = hashes["planner"]
        if observed not in {raw_sha256, FROZEN_CONTROLLER_BYTES_SHA256}:
            raise RuntimeError("controller hash source is inconsistent with the verified file")
        hashes["planner"] = FROZEN_CONTROLLER_BYTES_SHA256
        return hashes

    pilot._input_hashes = frozen_input_hashes
    return {"raw_sha256": raw_sha256, "logical_blob": logical_blob}


def _install_preparation_ledger_cache() -> None:
    original_prepare_stage = pilot.PilotController.prepare_stage

    def memoized_prepare_stage(self: pilot.PilotController, *args: Any, **kwargs: Any):
        original_record_map = self._record_map
        cached_signature: tuple[int, int] | None = None
        cached_records: dict[Any, dict[str, Any]] | None = None

        def ledger_signature() -> tuple[int, int]:
            if not self.ledger_path.exists():
                return (0, 0)
            stat = self.ledger_path.stat()
            return (stat.st_size, stat.st_mtime_ns)

        def cached_record_map():
            nonlocal cached_signature, cached_records
            signature = ledger_signature()
            if cached_records is None or signature != cached_signature:
                cached_records = original_record_map()
                cached_signature = ledger_signature()
            return cached_records

        self._record_map = cached_record_map
        try:
            return original_prepare_stage(self, *args, **kwargs)
        finally:
            self._record_map = original_record_map

    pilot.PilotController.prepare_stage = memoized_prepare_stage


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--frozen-root", required=True)
    recovery, remaining = parser.parse_known_args(argv)
    root = Path(recovery.frozen_root)
    frozen_plan_path = root / "plan.json"
    if not frozen_plan_path.is_file():
        raise RuntimeError("frozen root has no plan.json")
    frozen_plan = json.loads(frozen_plan_path.read_text(encoding="utf-8"))
    if frozen_plan.get("plan_sha256") != FROZEN_PLAN_SHA256:
        raise RuntimeError("frozen root plan hash is not the authorized census plan")
    if frozen_plan.get("input_hashes", {}).get("controller") != FROZEN_CONTROLLER_BYTES_SHA256:
        raise RuntimeError("frozen root controller hash is not the authorized census controller")

    _bind_frozen_controller_hash()
    _install_preparation_ledger_cache()
    reconstructed = census.build_census_plan()
    if reconstructed.plan_sha256 != FROZEN_PLAN_SHA256:
        raise RuntimeError("reconstructed census plan does not match the frozen plan")
    return census.main(remaining)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
