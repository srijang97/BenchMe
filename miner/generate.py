"""Mutant and alternate generation driver (Task 4).

Reads pre-registered pilot selection from docs/miner/2026-08-15-pilot-capsules.json,
joins each capsule's full file list and metadata from miner/out/validated.jsonl,
and generates/plans four families per capsule:
  1. spec (1 call)
  2. operator (mechanical, cap=12)
  3. semantic (4 calls, 1 per angle)
  4. alternate (2 calls, single-file & clean spec only)

Artifacts written (pilot / no --capsules):
  miner/out/patches/<sha12>/<family>-<nn>.patch
  miner/out/patches/manifest.jsonl
  miner/out/specs/<sha12>.json

With --capsules PATH, every artifact routes by the capsules file stem:
  miner/out/patches-<stem>/<sha12>/<family>-<nn>.patch
  miner/out/patches-<stem>/manifest.jsonl
  miner/out/specs-<stem>/<sha12>.json
so a held-out run can never pool records into (or read spec files
from) the fitted pilot set. Mirrors patchrun.patchruns_path_for.

CLI: python generate.py --pilot [--family operator|semantic|alternate|spec] [--limit N] [--dry-run]
     python generate.py --capsules PATH [--family ...] [--limit N] [--dry-run]
"""

import argparse
import ast
import datetime
import difflib
import hashlib
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
import re
import subprocess
import sys
from types import MappingProxyType
from typing import Optional

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import llm
import mutate_operator
import prompts
import record
import regions
import splice
import validate
import validate_response
import experiment
import inference
import qwen
import qwen_runtime_attestation
import qwen_pipeline
import qwen_spec_context
from pipeline_records import OutcomeStore
from generation_jobs import CallJob, CallOutcome, dispatch

PILOT_CAPSULES_PATH = ROOT.parent / "docs" / "miner" / "2026-08-15-pilot-capsules.json"
PATCHES_DIR = ROOT / "out" / "patches"
SPECS_DIR = ROOT / "out" / "specs"
MANIFEST_PATH = PATCHES_DIR / "manifest.jsonl"
V4_SPEC_INPUT_EXPERIMENT_ID = "qwen38-task5-alternate-bounded-read-spec-input-v6"
V4_ALTERNATE_EXPERIMENT_ID = "qwen38-task5-alternate-bounded-read-3case-v6"
V4_EXACT_QWEN_BASE_URL = "http://127.0.0.1:18000/v1"


def prompt_sha256(prompt_text):
    """Hash the exact visible prompt UTF-8 bytes sent to a provider."""
    return hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()


def _spec_leak_fields(
    experiment_id, spec_text, reference_diff, unclear, parent_sources=None, child_sources=None
):
    """Apply only the explicitly versioned lint to new v4 handoffs."""
    if experiment_id == V4_SPEC_INPUT_EXPERIMENT_ID:
        lint_version = prompts.SPEC_LEAK_LINT_V2_VERSION
        lint_sha256 = prompts.SPEC_LEAK_LINT_V2_SHA256
    else:
        lint_version = "spec-leak-lint-v1"
        lint_sha256 = None
    if unclear:
        return {
            "leaked": False,
            "symbols_leaked": [],
            "leak_lint_version": lint_version,
            "leak_lint_sha256": lint_sha256,
        }
    if experiment_id == V4_SPEC_INPUT_EXPERIMENT_ID:
        leaked = (
            qwen_spec_context.spec_leaks_v2_from_sources(
                spec_text, parent_sources, child_sources
            )
            if parent_sources is not None and child_sources is not None
            else prompts.spec_leaks_v2(spec_text, reference_diff)
        )
        return {
            "leaked": bool(leaked),
            "symbols_leaked": leaked,
            "leak_lint_version": lint_version,
            "leak_lint_sha256": lint_sha256,
        }
    leaked = prompts.spec_leaks(spec_text, reference_diff)
    return {
        "leaked": bool(leaked),
        "symbols_leaked": leaked,
        "leak_lint_version": "spec-leak-lint-v1",
        "leak_lint_sha256": None,
    }


def build_v4_spec_context(bundle, *, tokenizer, tokenizer_attestation, recipe=None):
    """Build v4 context from a verified controller-bound git source bundle.

    The old text/diff builder remains available only to historical v1-v3
    tests.  It is intentionally not a v4 dispatch fallback.
    """
    return qwen_spec_context.build_bounded_spec_context_from_bundle(
        bundle,
        tokenizer=tokenizer,
        tokenizer_attestation=tokenizer_attestation,
        recipe=recipe,
    )


def patches_root_for(capsules_path, experiment_id=None):
    """The patches directory for a capsule source.

    The pilot (no --capsules) writes to miner/out/patches exactly as before.
    A custom capsule set (--capsules) writes to a SEPARATE directory derived
    from the capsules file name -- miner/out/patches-<stem> -- so a held-out
    run can never pool its patch files into the fitted sample's directory.
    Mirrors patchrun.patchruns_path_for so the two drivers route identically.
    """
    if experiment_id is not None:
        return experiment.experiment_root(experiment_id) / "patches"
    if capsules_path is None or Path(capsules_path) == PILOT_CAPSULES_PATH:
        return PATCHES_DIR
    return record.OUT / ("patches-" + Path(capsules_path).stem)


def specs_root_for(capsules_path, experiment_id=None):
    """The specs directory for a capsule source, routed exactly like
    patches_root_for: the pilot keeps miner/out/specs, a custom capsule set
    uses miner/out/specs-<stem> so spec files can never be shared (or
    cross-read) between the fitted and held-out runs."""
    if experiment_id is not None:
        return experiment.experiment_root(experiment_id) / "specs"
    if capsules_path is None or Path(capsules_path) == PILOT_CAPSULES_PATH:
        return SPECS_DIR
    return record.OUT / ("specs-" + Path(capsules_path).stem)


def manifest_path_for(capsules_path, experiment_id=None):
    """The manifest for a capsule source, inside the routed patches root."""
    return patches_root_for(capsules_path, experiment_id) / "manifest.jsonl"


def get_file_content(repo, commit_sha, path):
    """Retrieve file content from git repository at given commit."""
    proc = subprocess.run(
        ["git", "-C", str(repo), "show", f"{commit_sha}:{path}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git show failed for {commit_sha[:8]}:{path}")
    return proc.stdout


def make_unified_diff(old_code: str, new_code: str, path: str) -> str:
    """Produce standard git unified diff between old_code and new_code for path."""
    old_lines = old_code.splitlines(keepends=True)
    new_lines = new_code.splitlines(keepends=True)
    if old_lines and not old_lines[-1].endswith("\n"):
        old_lines[-1] += "\n"
    if new_lines and not new_lines[-1].endswith("\n"):
        new_lines[-1] += "\n"
    return "".join(
        difflib.unified_diff(
            old_lines, new_lines, fromfile=f"a/{path}", tofile=f"b/{path}"
        )
    )


def _nonempty_patch(patch_text: str) -> bool:
    return isinstance(patch_text, str) and patch_text != ""


def _write_patch_exclusive(path, patch_text):
    """Create a patch once; permit only an identical existing artifact."""
    encoded = patch_text.encode("utf-8")
    try:
        with open(path, "xb") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
    except FileExistsError:
        if Path(path).read_bytes() != encoded:
            raise


def check_syntax(code_str: str) -> bool:
    """Return True if code_str parses as syntactically valid Python."""
    try:
        ast.parse(code_str)
        return True
    except SyntaxError:
        return False


def check_drift(old_source: str, new_source: str, regs: list) -> bool:
    """Drift guard for semantic mutants (spec 8).

    Returns True if clean (every edit hunk falls inside sent regions).
    Returns False if any edit hunk touches lines outside regs.
    """
    old_lines = old_source.splitlines()
    new_lines = new_source.splitlines()
    matcher = difflib.SequenceMatcher(None, old_lines, new_lines)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in ("replace", "delete"):
            for line_no in range(i1 + 1, i2 + 1):
                if not regions.region_contains(regs, line_no):
                    return False
        elif tag == "insert":
            line_no = max(1, i1)
            if not regions.region_contains(regs, line_no):
                return False
    return True


def failure_kind_for(res):
    """Map an LLMResult to a failure kind, per status discipline."""
    provenance = getattr(res, "provenance", None)
    provider = getattr(provenance, "provider", None)
    if provider == "qwen":
        # Qwen owns transport retry classification. A retry-exhausted provider
        # error remains a non-terminal error even if a fake/transport adapter
        # exposes a non-zero return code. Explicit apparatus remains apparatus.
        if not res.ok:
            if res.failure in {"error", "apparatus", "invalid"}:
                return res.failure
            if res.tool_events != 0 or res.rc != 0:
                return "apparatus"
            return "invalid"
        if res.tool_events != 0 or res.rc != 0:
            return "apparatus"
        return None
    if res.tool_events != 0 or res.rc != 0:
        return "apparatus"
    if not res.ok:
        return res.failure or "invalid"
    return None


def readable_parent_paths(repo, parent, paths):
    return _readable_parent_paths_impl(repo, parent, paths)


SESSION_LIMIT_PREFIX = "You've hit your session limit"


class SessionLimitReached(Exception):
    """The provider refused for quota reasons; stop, do not keep asking.

    Measured twice on the held-out run. The limit does not fail one call, it
    fails EVERY remaining call instantly: 69 refusals in 165 seconds the first
    time, 70 the second. Each refusal costs nothing itself, but it contaminates
    a capsule that was partly generated, and a partly-generated capsule has an
    uneven panel -- which is exactly what made the pilot's headline a floor
    rather than a measurement. So the refusals are cheap and the collateral is
    expensive: 13.65 dollars of real work was discarded the first time.

    Raising here turns 18 damaged capsules into 1.
    """


def raise_if_session_limited(res):
    """Stop the run when the provider says we are out of quota.

    Checked on EVERY llm response before it is recorded. The caller records the
    in-flight capsule's partial records first -- they are honest apparatus and
    the resume logic will redo that capsule -- then exits cleanly.
    """
    if (getattr(res, "text", "") or "").startswith(SESSION_LIMIT_PREFIX):
        raise SessionLimitReached(
            (res.text or "").strip()[:120])


def completed_capsules(manifest_path):
    """Capsules already generated CLEANLY, safe to skip on a resumed run.

    A capsule counts as complete only if it has manifest records and NONE of
    them is a session-limit apparatus. A capsule the limit interrupted is
    deliberately NOT complete: its panel is partial, and a partial panel is the
    exact defect that made the pilot's headline a floor rather than a measure.
    Better to regenerate it than to grade an unevenly-probed capsule.

    Returns (complete, interrupted) so the caller can report both.
    """
    import collections as _c
    path = Path(manifest_path)
    if not path.exists():
        return set(), set()
    seen, limited = set(), set()
    for rec in _latest_records(path):
        seen.add(rec["sha"])
        if (rec.get("raw_text") or "").startswith(SESSION_LIMIT_PREFIX):
            limited.add(rec["sha"])
    return seen - limited, limited


def _latest_records(manifest_path):
    """The manifest deduplicated LAST-RECORD-WINS per (sha, family, provenance).

    The manifest is APPEND-ONLY. When a capsule is regenerated after a session
    limit, the new clean records are ADDED and the old refusal records stay in
    the file for ever. So asking 'does this capsule have any refusal record?'
    is permanently true once it has been hit even once: a capsule that was
    successfully redone is marked incomplete for ever and re-queued on every
    restart, paying for the same work again and again.

    Measured: that bug hid 18 successfully regenerated capsules. It reported
    14 of 50 complete when the truth was 32 of 50.

    Last-record-wins is the same rule patchreport.py already applies to
    patchruns.jsonl, for exactly the same reason.
    """
    path = Path(manifest_path)
    if not path.exists():
        return []
    latest = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            rec = json.loads(line)
            key = (rec["sha"], rec.get("family"), rec.get("provenance"))
            prev = latest.get(key)
            if prev is None or rec.get("timestamp", "") >= prev.get("timestamp", ""):
                latest[key] = rec
    return list(latest.values())


def clean_families(manifest_path):
    """Per capsule, the families already generated with NO session-limit record.

    Capsule-level resume is correct but coarse: a capsule the limit interrupted
    is discarded whole, even though its earlier families finished cleanly.
    Measured on the held-out run -- 31 of 36 interrupted capsules had at least
    one fully clean family being needlessly regenerated.

    A family counts clean only if it has records and NONE of them is a
    session-limit refusal. A family the limit touched is NOT clean: its panel is
    partial, and an unevenly-probed capsule understates oracle weakness, which
    is the one bias this experiment cannot tolerate.

    Returns {sha: {family, ...}}.
    """
    import collections as _c
    path = Path(manifest_path)
    if not path.exists():
        return {}
    seen = _c.defaultdict(set)
    dirty = _c.defaultdict(set)
    # Last-record-wins, for the same append-only reason as completed_capsules:
    # a superseded refusal must not mark a regenerated family dirty for ever.
    for rec in _latest_records(path):
        fam = rec.get('family')
        if not fam:
            continue
        seen[rec['sha']].add(fam)
        if (rec.get('raw_text') or '').startswith(SESSION_LIMIT_PREFIX):
            dirty[rec['sha']].add(fam)
    return {sha: fams - dirty.get(sha, set()) for sha, fams in seen.items()}


@dataclass
class _QwenRun:
    experiment_id: str
    recipe: object
    store: object
    client: object
    capsule_source_path: Path | None = None
    capsule_source_sha256: str | None = None
    recipe_path: Path | None = None

    @property
    def run_id(self):
        return self.store.run_id


@dataclass(frozen=True)
class FrozenAlternateSource:
    path: Path
    file_sha256: str
    declared_sha256: str | None
    provenance: object
    entries: dict
    exclusions: dict
    error: str | None = None


@dataclass(frozen=True)
class _QwenCapsuleContext:
    """Immutable controller-prepared inputs for every generation family."""

    sha: str
    parent: str
    subject: str
    code_paths: tuple[str, ...]
    spec_ref_diff: str
    spec_regions_text: str
    semantic_ref_diff: str
    semantic_regions_text: str
    mutable_paths: tuple[str, ...]
    sources_parent: object
    regions_by_path: object
    operator_mutants: tuple
    frozen_spec_text: Optional[str]
    frozen_exclusion: Optional[str]
    child_sources: object = field(default_factory=dict)
    spec_prompt: Optional[str] = None
    v4_case: object = None


def _load_frozen_alternate_source(path):
    """Read a frozen alternate source without modifying it.

    The source is deliberately narrower than the generated Qwen outputs: only
    full capsule SHA keys and explicit, non-unclear/non-leaked specifications
    are eligible. Anything ambiguous is returned as a visible exclusion.
    """
    source_path = Path(path)
    try:
        raw = source_path.read_bytes()
        payload = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        return FrozenAlternateSource(
            source_path,
            hashlib.sha256(b"").hexdigest(),
            None,
            None,
            {},
            {},
            f"unreadable frozen alternate source: {exc}",
        )

    file_sha256 = hashlib.sha256(raw).hexdigest()
    if not isinstance(payload, dict):
        return FrozenAlternateSource(
            source_path, file_sha256, None, None, {}, {}, "source must be a JSON object"
        )
    entries_payload = payload.get("specs")
    if entries_payload is None:
        entries_payload = payload.get("entries")
    if entries_payload is None:
        entries_payload = payload.get("capsules")
    if entries_payload is None:
        entries_payload = {
            key: value
            for key, value in payload.items()
            if isinstance(key, str) and _FULL_CAPSULE_SHA.fullmatch(key)
        }
    if isinstance(entries_payload, list):
        keyed_entries = {}
        for entry in entries_payload:
            if isinstance(entry, dict):
                key = entry.get("sha") or entry.get("capsule_sha")
                if key is not None:
                    keyed_entries[key] = entry
        entries_payload = keyed_entries

    source_meta = payload.get("source")
    declared_sha256 = payload.get("source_sha256") or payload.get("file_sha256")
    provenance = payload.get("provenance")
    if isinstance(source_meta, dict):
        declared_sha256 = declared_sha256 or source_meta.get("sha256")
        provenance = provenance or source_meta.get("provenance")
    entry_metadata_required = declared_sha256 is None or provenance is None or provenance == ""
    if declared_sha256 is not None and not _is_sha256(declared_sha256):
        return FrozenAlternateSource(
            source_path,
            file_sha256,
            declared_sha256,
            provenance,
            {},
            {},
            "source_sha256 must be a lowercase SHA-256 digest",
        )
    if entry_metadata_required and not isinstance(entries_payload, dict):
        return FrozenAlternateSource(
            source_path,
            file_sha256,
            declared_sha256,
            provenance,
            {},
            {},
            "source is missing provenance and keyed entries",
        )
    if entry_metadata_required:
        entry_provenance = {}
        for capsule_sha, entry in entries_payload.items():
            source_sha = entry.get("source_file_sha256") if isinstance(entry, dict) else None
            source_prov = entry.get("source_model_provenance") if isinstance(entry, dict) else None
            if not _is_sha256(source_sha) or source_prov in (None, ""):
                return FrozenAlternateSource(
                    source_path,
                    file_sha256,
                    declared_sha256,
                    provenance,
                    {},
                    {},
                    "source entries must include source_file_sha256 and source_model_provenance",
                )
            entry_provenance[str(capsule_sha)] = source_prov
        provenance = {"entries": entry_provenance}

    entries, exclusions = {}, {}
    if not isinstance(entries_payload, dict):
        return FrozenAlternateSource(
            source_path,
            file_sha256,
            declared_sha256,
            provenance,
            {},
            {},
            "source specs must be an object or list",
        )
    for capsule_sha, entry in entries_payload.items():
        reason = None
        if not isinstance(capsule_sha, str) or not _FULL_CAPSULE_SHA.fullmatch(capsule_sha):
            reason = "key is not a full capsule SHA"
        elif not isinstance(entry, dict):
            reason = "entry is not an object"
        elif not isinstance(entry.get("spec"), str) or not entry["spec"].strip():
            reason = "spec is missing or blank"
        elif entry.get("unclear") is not False:
            reason = "spec is unclear"
        elif entry.get("leaked") is not False:
            reason = "spec is leaked"
        elif entry.get("symbols_leaked") not in (None, []):
            reason = "spec has leaked symbols"
        elif any(
            key in entry
            for key in ("reference_diff", "test_patch", "oracle", "oracle_node_ids", "node_ids")
        ):
            reason = "entry contains forbidden hidden context"
        if reason is None:
            entries[capsule_sha] = entry["spec"]
        else:
            exclusions[str(capsule_sha)] = reason
    return FrozenAlternateSource(
        source_path,
        file_sha256,
        declared_sha256,
        provenance,
        entries,
        exclusions,
        None,
    )


def _is_sha256(value):
    return isinstance(value, str) and bool(_SHA256_RE.fullmatch(value))


_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_FULL_CAPSULE_SHA = re.compile(r"^[0-9a-f]{40}$")


def load_frozen_alternate_specs(path):
    """Public read-only view of eligible frozen alternate specifications."""
    return _load_frozen_alternate_source(path).entries.copy()


def _qwen_schema_kind(family):
    return {"spec": "spec", "semantic": "mutant", "alternate": "alternate"}[family]


def _qwen_result_fields(run, result, request_id, prompt=None):
    provenance = getattr(result, "provenance", None)
    identity = run.recipe.identity
    usage = getattr(result, "usage", None)
    timing = getattr(result, "timing", None)
    latest_attempt = (result.attempts[-1] if getattr(result, "attempts", None) else {})
    served_model_alias = getattr(provenance, "served_model_alias", None) or identity["served_model_alias"]
    model_repository = getattr(provenance, "model_repository", None) or identity["model_repository"]
    model_revision = getattr(provenance, "model_revision", None) or identity["model_revision"]
    telemetry_ref = getattr(provenance, "telemetry_ref", None)
    fields = {
        "experiment_id": run.experiment_id,
        "run_id": run.run_id,
        "request_id": request_id,
        "provider": "qwen",
        "model": served_model_alias,
        "served_model_alias": served_model_alias,
        "model_repository": model_repository,
        "model_revision": model_revision,
        "recipe_hash": run.recipe.recipe_hash,
        "telemetry_ref": telemetry_ref,
        "finish_reason": getattr(result, "finish_reason", None),
        "failure": getattr(result, "failure", None),
        "inference_reason": getattr(result, "reason", None),
        "prompt_tokens": getattr(usage, "prompt_tokens", None),
        "reasoning_tokens": getattr(usage, "reasoning_tokens", None),
        "completion_tokens": getattr(usage, "completion_tokens", None),
        "total_tokens": getattr(usage, "total_tokens", None),
        "content_tokens": getattr(usage, "content_tokens", None),
        "unassigned_tokens": getattr(usage, "unassigned_tokens", None),
        "token_accounting_status": getattr(usage, "accounting_status", None),
        "reasoning_chars": latest_attempt.get("reasoning_chars"),
        "reasoning_bytes": latest_attempt.get("reasoning_bytes"),
        "content_chars": latest_attempt.get("content_chars"),
        "content_bytes": latest_attempt.get("content_bytes"),
        "channel_classification": latest_attempt.get("channel_classification"),
        "final_content_empty": latest_attempt.get("final_content_empty"),
        "reasoning_token_ids": latest_attempt.get("reasoning_token_ids"),
        "content_token_ids": latest_attempt.get("content_token_ids"),
        "unassigned_token_ids": latest_attempt.get("unassigned_token_ids"),
        "queue_ms": getattr(timing, "queue_ms", None),
        "client_ttft_ms": getattr(timing, "client_ttft_ms", None),
        "server_ttft_ms": getattr(timing, "server_ttft_ms", None),
    }
    fields.update(qwen.recipe_message_provenance(run.recipe, prompt))
    return fields


def _qwen_config_fields(run):
    identity = run.recipe.identity
    fields = {
        "experiment_id": run.experiment_id,
        "run_id": run.run_id,
        "request_id": None,
        "provider": "qwen",
        "model": identity["served_model_alias"],
        "served_model_alias": identity["served_model_alias"],
        "model_repository": identity["model_repository"],
        "model_revision": identity["model_revision"],
        "recipe_hash": run.recipe.recipe_hash,
        "telemetry_ref": None,
        "finish_reason": None,
        "inference_reason": None,
        "prompt_tokens": None,
        "reasoning_tokens": None,
        "completion_tokens": None,
        "total_tokens": None,
        "content_tokens": None,
        "unassigned_tokens": None,
        "token_accounting_status": None,
        "reasoning_chars": None,
        "reasoning_bytes": None,
        "content_chars": None,
        "content_bytes": None,
        "channel_classification": None,
        "final_content_empty": None,
        "reasoning_token_ids": None,
        "content_token_ids": None,
        "unassigned_token_ids": None,
        "queue_ms": None,
        "client_ttft_ms": None,
        "server_ttft_ms": None,
    }
    fields.update(qwen.recipe_message_provenance(run.recipe))
    return fields


def _qwen_call(run, prompt_text, family, sample_index, capsule_sha, angle=None):
    schema_kind = _qwen_schema_kind(family)
    schema = validate_response.json_schema_for(family)
    prompt_hash = prompt_sha256(prompt_text)
    schema_hash = inference.canonical_sha256(schema)
    request_id = run.store.new_request_id()
    seed = experiment.pilot_seed(prompt_hash, sample_index)
    provider_angle = angle
    if family == "alternate":
        provider_angle = f"alternate:{sample_index}"
    result = run.client.complete(
        prompt_text,
        schema,
        seed,
        family=schema_kind,
        experiment_id=run.experiment_id,
        run_id=run.run_id,
        request_id=request_id,
        prompt_sha256=prompt_hash,
        schema_sha256=schema_hash,
        capsule_sha=capsule_sha,
        angle=provider_angle,
        requested_concurrency=1,
    )
    return {
        "result": result,
        "prompt": prompt_text,
        "request_id": request_id,
        "prompt_sha256": prompt_hash,
        "schema_sha256": schema_hash,
        "seed": seed,
        "family": family,
        "schema_kind": schema_kind,
        "sample_index": sample_index,
        "angle": angle,
    }


def _qwen_manifest_link(run, sha, family, sample_index, manifest_path):
    key = f"{sha}:{family}:{sample_index}"
    return {
        "manifest_key": key,
        "downstream_manifest_path": (
            f"miner/out/inference/{run.experiment_id}/patches/manifest.jsonl"
        ),
        "downstream_manifest_key": key,
    }


def _qwen_record_attempts(run, call, downstream=None):
    result = call["result"]
    recipe_fields = qwen.recipe_message_provenance(run.recipe, call.get("prompt"))
    attempts = list(getattr(result, "attempts", ()) or ())
    if not attempts:
        attempts = [{}]
    rows = []
    failure = failure_kind_for(result)
    outcome = "completed" if failure is None else failure
    for index, original in enumerate(attempts, 1):
        row = dict(original)
        raw_text = row.get("raw_response_text")
        if raw_text is None:
            raw_text = result.text if index == len(attempts) else ""
        if not isinstance(raw_text, str):
            raw_text = str(raw_text)
        raw_path = run.store.store_raw(raw_text)
        row.update(
            {
                "schema_version": row.get("schema_version", 1),
                "experiment_id": run.experiment_id,
                "run_id": run.run_id,
                "request_id": call["request_id"],
                "attempt": index,
                "retry_count": index - 1,
                "timestamp": row.get("timestamp") or datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "prompt_sha256": call["prompt_sha256"],
                "schema_sha256": call["schema_sha256"],
                "recipe_hash": run.recipe.recipe_hash,
                **recipe_fields,
                "seed": call["seed"],
                "sample_index": call["sample_index"],
                "schema_kind": call["schema_kind"],
                "family": call["family"],
                "angle": call["angle"],
                "frozen_alternate_source_sha256": call.get("frozen_alternate_source_sha256"),
                "frozen_alternate_source_provenance": call.get("frozen_alternate_source_provenance"),
                "failure": row.get("failure") or failure,
                "inference_reason": row.get("inference_reason") or getattr(result, "reason", None),
                "outcome": row.get("outcome") if row.get("outcome") not in (None, "in_progress") else outcome,
                "raw_response_text": raw_text,
                "raw_response_sha256": hashlib.sha256(raw_text.encode("utf-8")).hexdigest(),
                "raw_path": raw_path,
                "downstream_manifest_path": downstream["downstream_manifest_path"] if downstream else None,
                "downstream_manifest_key": downstream["downstream_manifest_key"] if downstream else None,
            }
        )
        rows.append(row)
    run.store.append_attempts(rows)
    return rows


def _qwen_persisted_logical_records(experiment_id, specs_root, manifest_path):
    """Return every persisted Qwen logical key for one exact experiment.

    Resume is fail-closed: malformed JSON, JSONL, or scoped identity is a
    ledger error, never an absent record. Presence is deliberately independent
    of status, validation, patch existence, or the historical latest-record
    value. This function is called only by the resume path.
    """
    persisted = set()
    specs_path = Path(specs_root)
    for spec_file in sorted(specs_path.glob("*.json"), key=lambda path: path.name):
        try:
            data = json.loads(spec_file.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            raise ValueError(f"malformed spec JSON: {spec_file}: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError(f"malformed spec record: {spec_file} is not an object")
        if data.get("provider") != "qwen" or data.get("experiment_id") != experiment_id:
            continue
        sha = data.get("sha")
        if not _FULL_CAPSULE_SHA.fullmatch(sha or "") or spec_file.stem != sha[:12]:
            raise ValueError(f"malformed spec identity: {spec_file}")
        persisted.add((sha, "spec", 1))

    manifest = Path(manifest_path)
    if not manifest.exists():
        return persisted
    try:
        lines = manifest.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise ValueError(f"malformed manifest JSONL: {manifest}: {exc}") from exc
    for line_number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            data = json.loads(line)
        except ValueError as exc:
            raise ValueError(
                f"malformed manifest JSONL: {manifest}:{line_number}: {exc}"
            ) from exc
        if not isinstance(data, dict):
            raise ValueError(
                f"malformed manifest record: {manifest}:{line_number} is not an object"
            )
        if data.get("provider") != "qwen" or data.get("experiment_id") != experiment_id:
            continue
        sha = data.get("sha")
        family = data.get("family")
        if not _FULL_CAPSULE_SHA.fullmatch(sha or ""):
            raise ValueError(f"malformed manifest identity: {manifest}:{line_number}")
        if family not in {"semantic", "alternate", "operator"}:
            raise ValueError(f"malformed manifest identity: {manifest}:{line_number}")
        if family == "operator":
            patch_path = data.get("patch_path")
            if not isinstance(patch_path, str) or not patch_path:
                raise ValueError(f"malformed manifest identity: {manifest}:{line_number}")
            persisted.add((sha, family, patch_path))
            continue
        sample_index = data.get("sample_index")
        if isinstance(sample_index, bool) or not isinstance(sample_index, int) or sample_index <= 0:
            raise ValueError(f"malformed manifest identity: {manifest}:{line_number}")
        persisted.add((sha, family, sample_index))
    return persisted


def _qwen_clean_logical_records(run, specs_root, manifest_path):
    """Compatibility wrapper for the resume presence index."""
    return _qwen_persisted_logical_records(run.experiment_id, specs_root, manifest_path)


def _git_run_metadata():
    try:
        commit = subprocess.run(
            ["git", "-C", str(ROOT.parent), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip() or None
        dirty = bool(
            subprocess.run(
                ["git", "-C", str(ROOT.parent), "status", "--porcelain", "--untracked-files=no"],
                capture_output=True,
                text=True,
                check=False,
            ).stdout.strip()
        )
        return {"commit": commit, "dirty": dirty}
    except OSError:
        return {"commit": None, "dirty": None}


def _source_file_metadata(path):
    if path is None:
        path = PILOT_CAPSULES_PATH
    source_path = Path(path)
    try:
        digest = hashlib.sha256(source_path.read_bytes()).hexdigest()
    except OSError:
        digest = None
    return {"path": str(source_path), "hash": digest}


def _start_qwen_run(recipe_path, experiment_id, capsules_path=None, frozen_source=None, jobs=1):
    if not recipe_path:
        raise ValueError("Qwen live runs require an explicit recipe")
    if not experiment_id:
        raise ValueError("Qwen live runs require an explicit experiment ID")
    recipe = inference.load_recipe(recipe_path)
    if experiment_id in {
        qwen_spec_context.SPEC_INPUT_EXPERIMENT_ID,
        qwen_spec_context.ALTERNATE_EXPERIMENT_ID,
    }:
        try:
            qwen_spec_context.validate_pinned_v4_recipe(recipe, recipe_path)
        except qwen_spec_context.TokenizerMismatch as exc:
            raise ValueError(str(exc)) from exc
    if recipe.identity["provider"] != "qwen":
        raise ValueError("Qwen live runs require a recipe whose provider is qwen")
    endpoint_env = recipe.server["base_url_env"]
    raw_base_url = os.environ.get(endpoint_env)
    if not raw_base_url:
        raise ValueError(f"Qwen live runs require ${endpoint_env}")
    if experiment_id in {
        qwen_spec_context.SPEC_INPUT_EXPERIMENT_ID,
        qwen_spec_context.ALTERNATE_EXPERIMENT_ID,
    }:
        base_url = qwen.normalize_qwen_api_base(raw_base_url)
        if base_url != V4_EXACT_QWEN_BASE_URL:
            raise ValueError(
                "active v5 Qwen runs require the exact local API base "
                f"{V4_EXACT_QWEN_BASE_URL}"
            )
        try:
            runtime_attestation = qwen_runtime_attestation.run_remote_attestation_from_environment()
        except qwen_runtime_attestation.AttestationError as exc:
            raise ValueError(f"Qwen runtime attestation failed before provider construction: {exc}") from exc
        models_preflight = {
            "base_url": base_url,
            "endpoint": qwen.qwen_chat_completions_endpoint(base_url),
            "models_endpoint": qwen.qwen_models_endpoint(base_url),
            "runtime_attestation": runtime_attestation,
        }
    else:
        base_url = raw_base_url
        models_preflight = None
    client = qwen.QwenClient(recipe, base_url=base_url)
    metadata = {
        "git": _git_run_metadata(),
        "recipe": {"path": str(Path(recipe_path)), "hash": recipe.recipe_hash},
        "model": dict(recipe.identity),
        "server": {
            "api": recipe.server["api"],
            "base_url": base_url,
            "base_url_raw": raw_base_url,
            "endpoint": getattr(client, "endpoint", None),
            "engine": dict(recipe.engine),
        },
        "requested_jobs": 1,
        "instance_type": "gh200",
        "instance_price_usd_per_hour": recipe.cost["lambda_usd_per_hour"],
        "capsule_source": _source_file_metadata(capsules_path),
        "command_args": list(sys.argv),
        "runtime_versions": {"python": sys.version.split()[0]},
    }
    if frozen_source is not None:
        metadata["frozen_alternate_source"] = {
            "path": str(frozen_source.path),
            "sha256": frozen_source.file_sha256,
            "declared_sha256": frozen_source.declared_sha256,
            "provenance": frozen_source.provenance,
        }
    metadata["requested_jobs"] = jobs
    if models_preflight is not None:
        metadata["server"]["models_preflight"] = models_preflight
    store = experiment.start_run(experiment_id, metadata)
    source_metadata = _source_file_metadata(capsules_path)
    return _QwenRun(
        experiment_id,
        recipe,
        store,
        client,
        Path(source_metadata["path"]) if source_metadata.get("path") else None,
        source_metadata.get("hash"),
        Path(recipe_path),
    )


def _render_spec_regions(spec_sources, code_paths, repo, parent, sha):
    chunks = []
    for path in [candidate for candidate in code_paths if candidate in spec_sources]:
        source = spec_sources[path]
        lines_added = regions.changed_lines(repo, parent, sha, path, added_only=True)
        enclosing = regions.enclosing_regions(source, lines_added)
        rendered = regions.render_region(source, enclosing, changed=lines_added)
        if len(spec_sources) > 1:
            chunks.append(f"### FILE: {path}\n" + rendered)
        else:
            chunks.append(rendered)
    return "\n".join(chunks)


def _render_semantic_context(repo, parent, sha, code_paths):
    sources_parent, skipped = readable_parent_paths(repo, parent, code_paths)
    regions_by_path = {}
    rendered_chunks = []
    mutable_paths = []
    for path in [candidate for candidate in code_paths if candidate in sources_parent]:
        source = sources_parent[path]
        changed = regions.changed_lines(repo, parent, sha, path, added_only=False)
        enclosing = regions.enclosing_regions(source, changed)
        if not enclosing:
            continue
        mutable_paths.append(path)
        regions_by_path[path] = tuple(enclosing)
        rendered = regions.render_region(source, enclosing, changed=changed)
        rendered_chunks.append((path, rendered))
    formatted = []
    for path, rendered in rendered_chunks:
        if len(mutable_paths) > 1:
            formatted.append(f"### FILE: {path}\n" + rendered)
        else:
            formatted.append(rendered)
    return (
        MappingProxyType(dict(sources_parent)),
        MappingProxyType(dict(regions_by_path)),
        tuple(mutable_paths),
        "\n".join(formatted),
        skipped,
    )


def _prepare_qwen_contexts(capsules, validated_records, frozen_source, family, v4_freeze=None):
    """Build all prompt/context inputs before the first provider dispatch."""

    needs_spec = family in (None, "spec")
    needs_semantic = family in (None, "semantic")
    needs_alternate = family in (None, "alternate")
    contexts = []
    v4_cases = {
        case["capsule_sha"]: case for case in (v4_freeze or {}).get("cases", [])
    }
    if v4_freeze is not None and set(v4_cases) != {row["sha"] for row in capsules}:
        raise ValueError("v4 freeze cases do not exactly match the selected capsules")
    for capsule in capsules:
        sha = capsule["sha"]
        parent = capsule["parent"]
        validated = validated_records[sha]
        full_files = validated.get("files", capsule.get("source_files", []))
        subject = validated.get("subject", f"Commit {sha[:12]}")
        _test_paths, code_paths = validate.split_paths(full_files)
        code_paths = tuple(code_paths)

        v4_case = dict(v4_cases[sha]) if sha in v4_cases else None
        if v4_case is not None and v4_freeze is not None:
            v4_case["freeze_sha256"] = v4_freeze["freeze_sha256"]
        v4_bundle = None
        if v4_case is not None:
            v4_bundle = qwen_spec_context.build_git_bound_source_bundle(record.REPO, capsule)
            if (
                v4_case.get("parent_sha") != v4_bundle.parent_sha256
                or v4_case.get("child_sha") != v4_bundle.child_sha256
                or tuple(v4_case.get("source_paths", ())) != tuple(v4_bundle.source_paths)
                or v4_case.get("source_diff_sha256") != v4_bundle.source_diff_sha256
                or v4_case.get("parent_file_sha256") != dict(v4_bundle.parent_file_sha256)
                or v4_case.get("child_file_sha256") != dict(v4_bundle.child_file_sha256)
            ):
                raise ValueError("v4 freeze source/diff identity does not match exact git objects")

        spec_ref_diff = ""
        spec_regions_text = ""
        spec_prompt = None
        if needs_spec:
            if v4_case is not None and v4_bundle is not None:
                spec_ref_diff = v4_bundle.source_diff
                spec_regions_text = v4_case["context_text"]
                spec_prompt = v4_case["spec_prompt"]
                if hashlib.sha256(spec_prompt.encode("utf-8")).hexdigest() != v4_case["spec_prompt_sha256"]:
                    raise ValueError("v4 freeze prompt hash mismatch")
            else:
                spec_ref_diff = validate.make_patch(record.REPO, parent, sha, code_paths)
                spec_sources, spec_skipped = readable_parent_paths(record.REPO, parent, code_paths)
                if spec_skipped:
                    print(
                        "  [spec] skipped %d unreadable-at-parent path(s): %s"
                        % (len(spec_skipped), ", ".join(sorted(spec_skipped)))
                    )
                spec_regions_text = _render_spec_regions(
                    spec_sources, code_paths, record.REPO, parent, sha
                )

        semantic_ref_diff = ""
        semantic_regions_text = ""
        mutable_paths = ()
        sources_parent = MappingProxyType({})
        regions_by_path = MappingProxyType({})
        if needs_semantic or needs_alternate:
            (
                sources_parent,
                regions_by_path,
                mutable_paths,
                semantic_regions_text,
                semantic_skipped,
            ) = _render_semantic_context(record.REPO, parent, sha, code_paths)
            if semantic_skipped:
                label = "semantic" if needs_semantic else "alternate"
                print(
                    "  [%s] skipped %d unreadable-at-parent path(s): %s"
                    % (label, len(semantic_skipped), ", ".join(sorted(semantic_skipped)))
                )
            if needs_semantic and mutable_paths:
                semantic_ref_diff = validate.make_patch(
                    record.REPO, parent, sha, mutable_paths
                )

        if v4_bundle is not None:
            sources_parent = MappingProxyType(
                {
                    path: value.decode("utf-8")
                    for path, value in v4_bundle.parent_sources.items()
                }
            )
            child_sources = MappingProxyType(
                {
                    path: value.decode("utf-8")
                    for path, value in v4_bundle.child_sources.items()
                }
            )

        operator_mutants = []
        if family in (None, "operator"):
            for path in code_paths:
                child_source = get_file_content(record.REPO, sha, path)
                lines_added = regions.changed_lines(
                    record.REPO, parent, sha, path, added_only=True
                )
                mutants = mutate_operator.mutants_for(child_source, path, lines_added, cap=12)
                if mutants != mutate_operator.NO_SITES and isinstance(mutants, list):
                    operator_mutants.extend(mutants)

        frozen_spec_text = None
        frozen_exclusion = None
        if frozen_source is not None:
            if frozen_source.error:
                frozen_exclusion = frozen_source.error
            elif sha in frozen_source.entries:
                frozen_spec_text = frozen_source.entries[sha]
            else:
                frozen_exclusion = frozen_source.exclusions.get(
                    sha, "capsule SHA is missing from the frozen source"
                )
        contexts.append(
            _QwenCapsuleContext(
                sha=sha,
                parent=parent,
                subject=subject,
                code_paths=code_paths,
                spec_ref_diff=spec_ref_diff,
                spec_regions_text=spec_regions_text,
                semantic_ref_diff=semantic_ref_diff,
                semantic_regions_text=semantic_regions_text,
                mutable_paths=tuple(mutable_paths),
                sources_parent=sources_parent,
                regions_by_path=regions_by_path,
                operator_mutants=tuple(operator_mutants),
                frozen_spec_text=frozen_spec_text,
                frozen_exclusion=frozen_exclusion,
                child_sources=child_sources if v4_bundle is not None else MappingProxyType({}),
                spec_prompt=spec_prompt,
                v4_case=v4_case,
            )
        )
    return tuple(contexts)


def _new_qwen_job(run, sequence, capsule_sha, family, angle, sample_index, prompt, metadata):
    schema_kind = _qwen_schema_kind(family)
    schema = validate_response.json_schema_for(family)
    prompt_hash = prompt_sha256(prompt)
    call_metadata = {
        "request_id": run.store.new_request_id(),
        "prompt_sha256": prompt_hash,
        "schema_sha256": inference.canonical_sha256(schema),
        "seed": experiment.pilot_seed(prompt_hash, sample_index),
        "family": family,
        "schema_kind": schema_kind,
        "sample_index": sample_index,
        "angle": angle,
        **metadata,
    }
    return (
        CallJob(
            sequence=sequence,
            capsule_sha=capsule_sha,
            family=family,
            angle=angle,
            sample_index=sample_index,
            prompt=prompt,
            prompt_sha256=prompt_hash,
            schema_kind=schema_kind,
        ),
        call_metadata,
    )


def _invoke_qwen_job(run, metadata_by_sequence, job):
    """The sole worker operation: one in-memory provider invocation."""

    metadata = metadata_by_sequence[job.sequence]
    schema = validate_response.json_schema_for(job.family)
    provider_angle = job.angle
    if job.family == "alternate":
        provider_angle = f"alternate:{job.sample_index}"
    return run.client.complete(
        job.prompt,
        schema,
        metadata["seed"],
        family=job.schema_kind,
        experiment_id=run.experiment_id,
        run_id=run.run_id,
        request_id=metadata["request_id"],
        prompt_sha256=job.prompt_sha256,
        schema_sha256=metadata["schema_sha256"],
        capsule_sha=job.capsule_sha,
        angle=provider_angle,
        requested_concurrency=metadata["requested_concurrency"],
    )


def _qwen_call_info(job, metadata, result):
    return {**metadata, "prompt": job.prompt, "result": result}


def _qwen_session_limit(result):
    if (result.text or "").startswith(SESSION_LIMIT_PREFIX):
        return SessionLimitReached((result.text or "").strip()[:120])
    return None


def _qwen_pipeline_should_stop(result):
    """Stop replenishment after the first quota or apparatus terminal result."""

    return (
        _qwen_session_limit(result) is not None
        or failure_kind_for(result) in {"apparatus", "error"}
    )


def _qwen_capsule_source_row(run, capsule_sha):
    if run.capsule_source_path is None:
        raise ValueError("Qwen handoff needs a named capsule source")
    payload = json.loads(run.capsule_source_path.read_text(encoding="utf-8"))
    for row in payload.get("capsules", []):
        if row.get("sha") == capsule_sha:
            return row
    raise ValueError(f"capsule {capsule_sha} is missing from the named source")


def _qwen_spec_handoff_fields(context, metadata, run, result, spec_data):
    """Build the authoritative, hash-only row consumed by production freeze."""

    if not run.capsule_source_sha256 or not qwen_pipeline._is_sha256(run.capsule_source_sha256):
        raise ValueError("Qwen specification writer needs the exact capsule source hash")
    source_row = _qwen_capsule_source_row(run, context.sha)
    raw_text = result.text if isinstance(result.text, str) else str(result.text)
    raw_digest = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
    raw_reference = str(Path(run.store.raw_dir) / f"{raw_digest}.txt")
    validation_ok = spec_data.get("failure") is None and spec_data.get("unclear") is not None
    qwen_failure = failure_kind_for(result)
    session_limit = _qwen_session_limit(result)
    terminal_status = (
        "session_limit" if session_limit is not None else
        "apparatus_stop" if qwen_failure in {"apparatus", "error"} else "completed"
    )
    structural_status = "valid" if validation_ok and spec_data.get("unclear") is False else "invalid"
    return {
        **spec_data,
        "row_index": list(json.loads(run.capsule_source_path.read_text(encoding="utf-8")).get("capsules", [])).index(source_row) + 1,
        "provider": "qwen",
        "model": run.recipe.identity["served_model_alias"],
        "served_model_alias": run.recipe.identity["served_model_alias"],
        "model_repository": run.recipe.identity["model_repository"],
        "model_revision": run.recipe.identity["model_revision"],
        "precision": run.recipe.identity.get("precision", "bf16").lower(),
        "thinking": bool(run.recipe.sampling.get("enable_thinking", False)),
        "recipe_raw_sha256": hashlib.sha256(Path(run.recipe_path).read_bytes()).hexdigest(),
        "recipe_hash": run.recipe.recipe_hash,
        "capsule_source_sha256": run.capsule_source_sha256,
        "source_file_path": str(run.capsule_source_path),
        "source_file_sha256": run.capsule_source_sha256,
        "capsule_source_row_sha256": hashlib.sha256(
            inference.canonical_json_bytes(source_row)
        ).hexdigest(),
        "schema_sha256": metadata["schema_sha256"],
        "experiment_id": run.experiment_id,
        "run_id": run.run_id,
        "request_id": metadata["request_id"],
        "attempt_count": 1,
        "retry_count": 0,
        "finish_reason": getattr(result, "finish_reason", None) or terminal_status,
        "terminal": True,
        "terminal_status": terminal_status,
        "raw_attempt_path": raw_reference,
        "raw_attempt_sha256": raw_digest,
        "run_evidence_root": str(run.store.run_dir),
        "provenance": {
            "provider": "qwen",
            "model_repository": run.recipe.identity["model_repository"],
            "model_revision": run.recipe.identity["model_revision"],
            "recipe_hash": run.recipe.recipe_hash,
        },
        "apparatus_status": "clean" if qwen_failure is None else qwen_failure,
        "structural_status": structural_status,
        "substantive_status": "unmeasured",
        "hidden_status": "not_applicable",
        "queue_ms": getattr(getattr(result, "timing", None), "queue_ms", 0) or 0,
        "seed": metadata["seed"],
        "code_path_count": len(context.code_paths),
    }


def _persist_qwen_spec_outcome(outcome, context, metadata, run, specs_root):
    job = outcome.job
    result = outcome.result
    call_info = _qwen_call_info(job, metadata, result)
    qwen_failure = failure_kind_for(result)
    validation = (
        validate_response.validate(result.text, "spec")
        if qwen_failure is None and result.ok
        else None
    )
    if qwen_failure is not None or result.tool_events != 0 or not result.ok or not validation.ok:
        failure_kind = qwen_failure or failure_kind_for(result) or "invalid"
        spec_data = {
            "sha": context.sha,
            "spec": None,
            "unclear": None,
            "failure": failure_kind,
            "leaked": False,
            "symbols_leaked": [],
            "leak_lint_version": (
                prompts.SPEC_LEAK_LINT_V2_VERSION
                if run.experiment_id == V4_SPEC_INPUT_EXPERIMENT_ID
                else "spec-leak-lint-v1"
            ),
            "leak_lint_sha256": (
                prompts.SPEC_LEAK_LINT_V2_SHA256
                if run.experiment_id == V4_SPEC_INPUT_EXPERIMENT_ID
                else None
            ),
            "prompt_sha256": job.prompt_sha256,
            "cost_usd": result.cost_usd,
            "elapsed_ms": result.elapsed_ms,
            "tool_events": result.tool_events,
            "validation_reason": (
                result.reason if qwen_failure else validation.reason if validation else "apparatus"
            ),
            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
    else:
        data = validation.data
        spec_text = data.get("spec", "")
        unclear = data.get("unclear", False)
        leak_fields = _spec_leak_fields(
            run.experiment_id,
            spec_text,
            context.spec_ref_diff,
            unclear,
            context.sources_parent if context.v4_case is not None else None,
            context.child_sources if context.v4_case is not None else None,
        )
        spec_data = {
            "sha": context.sha,
            "spec": spec_text,
            "unclear": unclear,
            **leak_fields,
            "prompt_sha256": job.prompt_sha256,
            "cost_usd": result.cost_usd,
            "elapsed_ms": result.elapsed_ms,
            "tool_events": result.tool_events,
            "validation_reason": None,
            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
    if run.experiment_id == V4_SPEC_INPUT_EXPERIMENT_ID:
        if context.v4_case is None:
            raise ValueError("v4 specification outcome has no persisted freeze case")
        spec_data.update(
            {
                "task6_importable": False,
                "context_version": qwen_spec_context.CONTEXT_VERSION,
                "context_sha256": context.v4_case["context_sha256"],
                "spec_prompt_sha256": context.v4_case["spec_prompt_sha256"],
                "dsh_task_prompt_sha256": "0" * 64,
                "provenance_sha256": context.v4_case["provenance_sha256"],
                "source_diff_sha256": context.v4_case["source_diff_sha256"],
                "freeze_sha256": context.v4_case["freeze_sha256"],
                "source_paths": list(context.v4_case["source_paths"]),
                "parent_file_sha256": dict(context.v4_case["parent_file_sha256"]),
                "child_file_sha256": dict(context.v4_case["child_file_sha256"]),
                "spec_sha256": hashlib.sha256(
                    str(spec_data.get("spec") or "").encode("utf-8")
                ).hexdigest(),
                "capsule_sha256": context.v4_case["capsule_sha"],
                "parent_sha256": context.v4_case["parent_sha"],
                "child_sha256": context.v4_case["child_sha"],
                "terminal": True,
            }
        )
    spec_data.update(
        _qwen_result_fields(run, result, call_info["request_id"], call_info["prompt"])
    )
    spec_data = _qwen_spec_handoff_fields(context, metadata, run, result, spec_data)
    specs_root.mkdir(parents=True, exist_ok=True)
    spec_file = specs_root / f"{context.sha[:12]}.json"
    with open(spec_file, "x", encoding="utf-8") as handle:
        handle.write(json.dumps(spec_data, indent=2) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    # Reserve the authoritative spec path before appending the attempt ledger.
    _qwen_record_attempts(run, call_info)
    return _qwen_session_limit(result)


def materialize_qwen_spec_handoff(specs_root, destination, capsules_path=None, approved_root=None):
    """Freeze exactly the 30 writer rows into a production handoff once."""

    source_path = Path(capsules_path) if capsules_path is not None else PILOT_CAPSULES_PATH
    source_payload = json.loads(source_path.read_text(encoding="utf-8"))
    source_rows = source_payload.get("capsules", [])
    rows = []
    call_ledgers = {}
    expected_schema = inference.canonical_sha256(validate_response.json_schema_for("spec"))
    for capsule in source_rows:
        path = Path(specs_root) / f"{capsule['sha'][:12]}.json"
        if not path.is_file():
            raise FileNotFoundError(f"missing Qwen specification writer row: {path}")
        row = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(row, dict):
            raise ValueError(f"malformed Qwen specification writer row: {path}")
        # Older writer rows omitted this deterministic controller field even
        # though the immutable call ledger persisted it. Recover only from
        # that authoritative ledger; never guess or alter the writer row.
        if "schema_sha256" not in row:
            evidence_root = Path(row.get("run_evidence_root", ""))
            calls_path = evidence_root / "calls.jsonl"
            if calls_path not in call_ledgers:
                if not calls_path.is_file() or calls_path.is_symlink():
                    raise ValueError("missing authoritative Qwen call ledger for schema recovery")
                calls = []
                for line in calls_path.read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        value = json.loads(line)
                        if not isinstance(value, dict):
                            raise ValueError("malformed authoritative Qwen call ledger")
                        calls.append(value)
                call_ledgers[calls_path] = calls
            matches = [
                call for call in call_ledgers[calls_path]
                if call.get("request_id") == row.get("request_id")
                and call.get("capsule_sha") == row.get("sha")
                and call.get("family") == "spec"
            ]
            if len(matches) != 1 or matches[0].get("schema_kind") != "spec":
                raise ValueError("Qwen schema recovery requires exactly one matching spec call")
            observed_schema = matches[0].get("schema_sha256")
            if observed_schema != expected_schema:
                raise ValueError("authoritative Qwen call schema does not match the frozen spec schema")
            row = {**row, "schema_sha256": observed_schema}
        rows.append(row)
    payload = {
        "schema_version": 2,
        "source_mode": "production",
        "source_type": "qwen_spec_handoff",
        "capsule_source_path": str(source_path),
        "source_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
        "source_order": [row["sha"] for row in source_rows],
        "run_evidence_root": rows[0].get("run_evidence_root"),
        "provenance": {"provider": "qwen", "model": "Qwen/Qwen3.8-27B"},
        "rows": rows,
    }
    return qwen_pipeline.freeze_spec_source(
        payload, destination, mode="production", approved_root=approved_root
    )


def _persist_qwen_semantic_outcome(
    outcome, context, metadata, run, patches_root, patches_rel, manifest_path
):
    job = outcome.job
    result = outcome.result
    call_info = _qwen_call_info(job, metadata, result)
    qwen_failure = failure_kind_for(result)
    validation_reason = None
    data = {}
    spliced = None
    if qwen_failure is not None or result.tool_events != 0 or not result.ok:
        validation_reason = qwen_failure or failure_kind_for(result) or "invalid"
    else:
        validation = validate_response.validate(result.text, "mutant")
        if not validation.ok:
            validation_reason = validation.reason
        else:
            data = validation.data
            try:
                spliced = splice.splice_all(
                    context.sources_parent,
                    context.regions_by_path,
                    data["region"],
                )
            except splice.SpliceError:
                validation_reason = "splice_error"
            else:
                for path, new_source in spliced.items():
                    if not check_syntax(new_source):
                        validation_reason = "syntax_error"
                        break
                if validation_reason is None:
                    for path, new_source in spliced.items():
                        if not check_drift(
                            context.sources_parent[path],
                            new_source,
                            context.regions_by_path[path],
                        ):
                            validation_reason = "drift_guard"
                            break

    patch_path = None
    patch_digest = None
    if validation_reason is None:
        patch_text = "".join(
            make_unified_diff(context.sources_parent[path], spliced[path], path)
            for path in context.mutable_paths
        )
        if _nonempty_patch(patch_text):
            patch_name = f"semantic-{job.sample_index:02d}.patch"
            out_dir = patches_root / context.sha[:12]
            out_dir.mkdir(parents=True, exist_ok=True)
            _write_patch_exclusive(out_dir / patch_name, patch_text)
            patch_path = f"{patches_rel}/{context.sha[:12]}/{patch_name}"
            patch_digest = hashlib.sha256(patch_text.encode("utf-8")).hexdigest()
        else:
            validation_reason = "no_change"
    manifest_record = {
        "sha": context.sha,
        "family": "semantic",
        "provenance": f"semantic:{job.angle}",
        "patch_path": patch_path,
        "patch_sha256": patch_digest,
        "model": None,
        "angle": job.angle,
        "prompt_sha256": job.prompt_sha256,
        "context_kind": "region",
        "context_chars": len(job.prompt),
        "why_wrong": data.get("why_wrong"),
        "distinguishing_input": data.get("distinguishing_input"),
        "approach": None,
        "confidence": data.get("confidence"),
        "cost_usd": result.cost_usd,
        "elapsed_ms": result.elapsed_ms,
        "tool_events": result.tool_events,
        "validation_reason": validation_reason,
        "raw_text": result.text if validation_reason is not None else None,
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    manifest_record.update(
        _qwen_result_fields(run, result, call_info["request_id"], call_info["prompt"])
    )
    manifest_record["sample_index"] = job.sample_index
    manifest_record.update(
        _qwen_manifest_link(run, context.sha, "semantic", job.sample_index, manifest_path)
    )
    downstream = manifest_record if patch_path else None
    _qwen_record_attempts(run, call_info, downstream)
    append_manifest(manifest_record, manifest_path)
    return _qwen_session_limit(result)


def _persist_qwen_alternate_outcome(
    outcome, context, metadata, run, patches_root, patches_rel, manifest_path, frozen_source
):
    job = outcome.job
    result = outcome.result
    call_info = _qwen_call_info(job, metadata, result)
    qwen_failure = failure_kind_for(result)
    validation_reason = None
    data = {}
    if qwen_failure is not None or result.tool_events != 0 or not result.ok:
        validation_reason = qwen_failure or failure_kind_for(result) or "invalid"
    else:
        validation = validate_response.validate(result.text, "alternate")
        if not validation.ok:
            validation_reason = validation.reason
        else:
            data = validation.data
            if not check_syntax(data.get("full_file", "")):
                validation_reason = "syntax_error"
    patch_path = None
    patch_digest = None
    path = context.code_paths[0]
    source = context.sources_parent[path]
    if validation_reason is None:
        patch_text = make_unified_diff(source, data["full_file"], path)
        if _nonempty_patch(patch_text):
            patch_name = f"alternate-{job.sample_index:02d}.patch"
            out_dir = patches_root / context.sha[:12]
            out_dir.mkdir(parents=True, exist_ok=True)
            _write_patch_exclusive(out_dir / patch_name, patch_text)
            patch_path = f"{patches_rel}/{context.sha[:12]}/{patch_name}"
            patch_digest = hashlib.sha256(patch_text.encode("utf-8")).hexdigest()
        else:
            validation_reason = "no_change"
    manifest_record = {
        "sha": context.sha,
        "family": "alternate",
        "provenance": f"alternate:{job.sample_index}",
        "patch_path": patch_path,
        "patch_sha256": patch_digest,
        "model": None,
        "angle": None,
        "prompt_sha256": job.prompt_sha256,
        "context_kind": "whole_file",
        "context_chars": len(job.prompt),
        "why_wrong": None,
        "distinguishing_input": None,
        "approach": data.get("approach"),
        "confidence": data.get("confidence"),
        "cost_usd": result.cost_usd,
        "elapsed_ms": result.elapsed_ms,
        "tool_events": result.tool_events,
        "validation_reason": validation_reason,
        "raw_text": result.text if validation_reason is not None else None,
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    manifest_record.update(
        _qwen_result_fields(run, result, call_info["request_id"], call_info["prompt"])
    )
    manifest_record["frozen_alternate_source_sha256"] = frozen_source.file_sha256
    manifest_record["frozen_alternate_source_provenance"] = frozen_source.provenance
    manifest_record["sample_index"] = job.sample_index
    manifest_record.update(
        _qwen_manifest_link(run, context.sha, "alternate", job.sample_index, manifest_path)
    )
    downstream = manifest_record if patch_path else None
    _qwen_record_attempts(run, call_info, downstream)
    append_manifest(manifest_record, manifest_path)
    return _qwen_session_limit(result)


def _pipeline_terminal(run, job, result, *, status=None, metadata=None):
    """Persist a validated terminal barrier for the coordinator stage."""

    metadata = dict(metadata or {})
    provenance = getattr(result, "provenance", None)
    attempts = tuple(getattr(result, "attempts", ()) or ())
    latest_attempt = dict(attempts[-1]) if attempts else {}
    usage = getattr(result, "usage", None)
    timing = getattr(result, "timing", None)

    def observed(name, *fallbacks):
        if name in metadata:
            return metadata[name]
        for source in (result, provenance, latest_attempt, *fallbacks):
            value = source.get(name) if isinstance(source, Mapping) else getattr(source, name, None)
            if value is not None:
                return value
        return None

    failure = failure_kind_for(result)
    terminal_status = status or (
        "session_limit" if _qwen_session_limit(result) is not None else
        "apparatus_stop" if failure in {"apparatus", "error"} else "completed"
    )
    record = {
        "experiment_id": run.experiment_id,
        "capsule_sha": job.capsule_sha,
        "family": job.family,
        "sample_index": job.sample_index,
        "terminal": True,
        "terminal_status": terminal_status,
        "apparatus_status": "clean" if failure is None else failure,
        "structural_status": "valid" if result.ok and result.tool_events == 0 else "invalid",
        "substantive_status": "unmeasured",
        "hidden_status": "not_applicable",
        "queue_ms": getattr(timing, "queue_ms", None),
        "server_ttft_ms": getattr(timing, "server_ttft_ms", None),
        "client_ttft_ms": getattr(timing, "client_ttft_ms", None),
        "decode_ms": getattr(timing, "decode_ms", None),
        "elapsed_ms": getattr(result, "elapsed_ms", None),
        "prompt_tokens": getattr(usage, "prompt_tokens", None),
        "reasoning_tokens": getattr(usage, "reasoning_tokens", None),
        "completion_tokens": getattr(usage, "completion_tokens", None),
        "total_tokens": getattr(usage, "total_tokens", None),
        "finish_reason": getattr(result, "finish_reason", None),
        "attempt_count": len(attempts) if attempts else None,
        "retry_count": observed("retry_count"),
        "request_id": observed("request_id"),
        "seed": observed("seed"),
    }
    store = OutcomeStore(run.store.experiment_dir.parent)
    path = store.create(record)
    return qwen_pipeline.DurableTerminalRecord(record, path, hashlib.sha256(path.read_bytes()).hexdigest())


def _run_qwen_pipeline_generation(
    capsules,
    validated_records,
    *,
    family,
    resume,
    recipe,
    experiment_id,
    alternate_specs,
    capsules_path,
    jobs,
    semantic_selection=None,
    stage_transports=None,
):
    """Run the fresh Qwen handoff in spec -> freeze -> alternate -> semantic order."""

    if family not in (None, "spec", "alternate", "semantic"):
        raise ValueError("pipeline mode supports only spec, alternate, and semantic stages")
    if len(capsules) != 30:
        raise ValueError("pipeline mode requires the exact 30-capsule source")
    source_path = Path(capsules_path) if capsules_path is not None else PILOT_CAPSULES_PATH
    config = qwen_pipeline.default_config()
    config = type(config)(
        **{**{field: getattr(config, field) for field in config.__dataclass_fields__},
           "experiment_id": experiment_id,
           "capsule_source": source_path,
           "output_root": experiment.experiment_root(experiment_id)},
    )
    qwen_pipeline.validate_runtime_dispatch(
        config,
        recipe,
        semantic_selection=semantic_selection,
        stage_transports=stage_transports,
    )
    if stage_transports is None:
        raise RuntimeError(
            "pipeline live generation requires typed stage transports; "
            "the legacy monolithic Qwen path is not a production pipeline"
        )
    raise RuntimeError(
        "pipeline live generation requires coordinator-owned typed stage adapters"
    )


def _run_qwen_generation(
    capsules,
    validated_records,
    *,
    family,
    resume,
    recipe,
    experiment_id,
    alternate_specs,
    capsules_path,
    jobs,
    pipeline_mode=False,
    v4_context_freeze=None,
):
    """Run the Qwen pipeline with explicit controller-owned stage barriers."""

    if experiment_id in {
        qwen_spec_context.SPEC_INPUT_EXPERIMENT_ID,
        qwen_spec_context.ALTERNATE_EXPERIMENT_ID,
    }:
        if v4_context_freeze is None:
            raise ValueError(
                "v4 Qwen dispatch requires a verified persisted BoundedSpecContext freeze"
            )
        qwen_spec_context.load_verified_v4_freeze(
            v4_context_freeze,
            experiment_id=experiment_id,
        )

    frozen_source = _load_frozen_alternate_source(alternate_specs) if alternate_specs else None
    patches_root = patches_root_for(capsules_path, experiment_id)
    specs_root = specs_root_for(capsules_path, experiment_id)
    manifest_path = manifest_path_for(capsules_path, experiment_id)
    qwen_clean = (
        _qwen_persisted_logical_records(experiment_id, specs_root, manifest_path)
        if resume
        else set()
    )
    v4_freeze = None
    if experiment_id in {
        qwen_spec_context.SPEC_INPUT_EXPERIMENT_ID,
        qwen_spec_context.ALTERNATE_EXPERIMENT_ID,
    }:
        v4_freeze = qwen_spec_context.load_verified_v4_freeze(
            v4_context_freeze,
            experiment_id=experiment_id,
        )
    patches_rel = (
        Path(ROOT.name)
        / record.OUT.name
        / "inference"
        / experiment_id
        / "patches"
    ).as_posix()
    contexts = _prepare_qwen_contexts(
        capsules, validated_records, frozen_source, family, v4_freeze=v4_freeze
    )
    qwen_run = _start_qwen_run(
        recipe,
        experiment_id,
        capsules_path=capsules_path,
        frozen_source=frozen_source,
        jobs=jobs,
    )
    context_by_sha = {context.sha: context for context in contexts}
    metadata_by_sequence = {}
    next_sequence = 0

    def add_job(capsule_sha, logical_family, angle, sample_index, prompt):
        nonlocal next_sequence
        job, metadata = _new_qwen_job(
            qwen_run,
            next_sequence,
            capsule_sha,
            logical_family,
            angle,
            sample_index,
            prompt,
            {"requested_concurrency": jobs},
        )
        metadata_by_sequence[job.sequence] = metadata
        next_sequence += 1
        return job

    def run_stage(stage_jobs, persist_outcome):
        session_limit = None
        if stage_jobs:
            for outcome in dispatch(
                stage_jobs,
                lambda job: _invoke_qwen_job(qwen_run, metadata_by_sequence, job),
                jobs,
            ):
                observed_limit = persist_outcome(
                    outcome, metadata_by_sequence.pop(outcome.job.sequence)
                )
                if session_limit is None and observed_limit is not None:
                    session_limit = observed_limit
        return session_limit

    session_limit = None

    # ------------------------------------------------------------------
    # 1. Prepare and dispatch every specification call first.
    # ------------------------------------------------------------------
    spec_jobs = []
    if family in (None, "spec"):
        for context in contexts:
            if (context.sha, "spec", 1) in qwen_clean:
                continue
            prompt = context.spec_prompt if context.spec_prompt is not None else prompts.build_spec_prompt(
                context.subject, context.spec_ref_diff, context.spec_regions_text
            )
            spec_jobs.append(add_job(context.sha, "spec", None, 1, prompt))
    session_limit = run_stage(
        spec_jobs,
        lambda outcome, metadata: _persist_qwen_spec_outcome(
            outcome,
            context_by_sha[outcome.job.capsule_sha],
            metadata,
            qwen_run,
            specs_root,
        ),
    )
    if session_limit is not None:
        raise session_limit

    # ------------------------------------------------------------------
    # 2. Mechanical operator mutants are controller-only and precede all
    #    semantic provider calls.
    # ------------------------------------------------------------------
    if family in (None, "operator"):
        for context in contexts:
            for operator_index, mutant in enumerate(context.operator_mutants, 1):
                patch_name = f"operator-{operator_index:02d}.patch"
                patch_path = f"{patches_rel}/{context.sha[:12]}/{patch_name}"
                if (context.sha, "operator", patch_path) in qwen_clean:
                    continue
                parent_sources, skipped = readable_parent_paths(
                    record.REPO, context.parent, [mutant.path]
                )
                if mutant.path in skipped:
                    continue
                patch_text = make_unified_diff(
                    parent_sources[mutant.path], mutant.source, mutant.path
                )
                out_dir = patches_root / context.sha[:12]
                out_dir.mkdir(parents=True, exist_ok=True)
                patch_file = out_dir / patch_name
                _write_patch_exclusive(patch_file, patch_text)
                manifest_record = {
                    "sha": context.sha,
                    "family": "operator",
                    "provenance": f"operator:{mutant.category}:{mutant.description}",
                    "patch_path": patch_path,
                    "patch_sha256": hashlib.sha256(patch_text.encode("utf-8")).hexdigest(),
                    "model": None,
                    "angle": None,
                    "prompt_sha256": None,
                    "context_kind": "region",
                    "context_chars": 0,
                    "why_wrong": None,
                    "distinguishing_input": None,
                    "approach": None,
                    "confidence": None,
                    "cost_usd": 0.0,
                    "elapsed_ms": 0.0,
                    "tool_events": 0,
                    "validation_reason": None,
                    "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                }
                manifest_record.update(_qwen_config_fields(qwen_run))
                append_manifest(manifest_record, manifest_path)

    # ------------------------------------------------------------------
    # 3. Build all semantic jobs, dispatch them as one stage, then validate,
    #    splice, and write only on the controller.
    # ------------------------------------------------------------------
    semantic_jobs = []
    not_minable_semantics = []
    if family in (None, "semantic"):
        semantic_complete = {
            context.sha: all(
                (context.sha, "semantic", index) in qwen_clean
                for index in range(1, len(prompts.ANGLES) + 1)
            )
            for context in contexts
        }
        for context in contexts:
            if semantic_complete[context.sha]:
                continue
            if not context.mutable_paths:
                for semantic_index, angle in enumerate(prompts.ANGLES, 1):
                    not_minable_semantics.append((context, semantic_index, angle))
                continue
            for semantic_index, angle in enumerate(prompts.ANGLES, 1):
                if (context.sha, "semantic", semantic_index) in qwen_clean:
                    continue
                prompt = prompts.build_mutant_prompt(
                    context.subject,
                    context.semantic_regions_text,
                    context.semantic_ref_diff,
                    angle,
                    ", ".join(context.mutable_paths),
                )
                job = add_job(context.sha, "semantic", angle, semantic_index, prompt)
                semantic_jobs.append(job)
    for context, semantic_index, angle in not_minable_semantics:
        if (context.sha, "semantic", semantic_index) in qwen_clean:
            continue
        manifest_record = {
            "sha": context.sha,
            "family": "semantic",
            "provenance": f"semantic:{angle}",
            "sample_index": semantic_index,
            "patch_path": None,
            "patch_sha256": None,
            "model": None,
            "angle": angle,
            "prompt_sha256": None,
            "context_kind": "region",
            "context_chars": 0,
            "why_wrong": None,
            "distinguishing_input": None,
            "approach": None,
            "confidence": None,
            "cost_usd": 0.0,
            "elapsed_ms": 0.0,
            "tool_events": 0,
            "validation_reason": "not_minable:no_python_code_paths",
            "raw_text": None,
            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        manifest_record.update(_qwen_config_fields(qwen_run))
        append_manifest(manifest_record, manifest_path)
    session_limit = run_stage(
        semantic_jobs,
        lambda outcome, metadata: _persist_qwen_semantic_outcome(
            outcome,
            context_by_sha[outcome.job.capsule_sha],
            metadata,
            qwen_run,
            patches_root,
            patches_rel,
            manifest_path,
        ),
    )
    if session_limit is not None:
        raise session_limit

    # ------------------------------------------------------------------
    # 4. Eligibility is derived only from the frozen source, then alternate
    #    calls form their own bounded stage and are persisted on the controller.
    # ------------------------------------------------------------------
    alternate_jobs = []
    if family in (None, "alternate"):
        for context in contexts:
            alternate_complete = all(
                (context.sha, "alternate", index) in qwen_clean for index in (1, 2)
            )
            if alternate_complete:
                continue
            qualifies = len(context.code_paths) == 1 and context.frozen_spec_text is not None
            if not qualifies:
                reason = context.frozen_exclusion or (
                    "multi-file capsule" if len(context.code_paths) != 1 else "spec unclear/leaked/missing"
                )
                print(f"  [alternate] Excluded ({reason})")
                continue
            path = context.code_paths[0]
            source = context.sources_parent.get(path)
            if source is None:
                print("  [alternate] skipped: unreadable at parent")
                continue
            prompt = prompts.build_alternate_prompt(
                context.subject, context.frozen_spec_text, source, path
            )
            for alternate_index in (1, 2):
                if (context.sha, "alternate", alternate_index) in qwen_clean:
                    continue
                job = add_job(context.sha, "alternate", None, alternate_index, prompt)
                metadata_by_sequence[job.sequence]["frozen_alternate_source_sha256"] = (
                    frozen_source.file_sha256
                )
                metadata_by_sequence[job.sequence]["frozen_alternate_source_provenance"] = (
                    frozen_source.provenance
                )
                alternate_jobs.append(job)
    session_limit = run_stage(
        alternate_jobs,
        lambda outcome, metadata: _persist_qwen_alternate_outcome(
            outcome,
            context_by_sha[outcome.job.capsule_sha],
            metadata,
            qwen_run,
            patches_root,
            patches_rel,
            manifest_path,
            frozen_source,
        ),
    )
    if session_limit is not None:
        raise session_limit


def _readable_parent_paths_impl(repo, parent, paths):
    """The subset of `paths` that actually exists at `parent`, plus what was skipped.

    A commit frequently ADDS a file -- a changelog entry, a new doc -- and
    validate.split_paths counts it as a code path. There is nothing at the
    parent to read, so `git show parent:<path>` fails.

    That is a property of the CAPSULE, not a failure of the generator and not a
    failure of our tooling: there is simply nothing there to mutate. It must
    never abort the run. Measured the hard way -- capsule 7b526de44882 lists
    `changes/6479-adriangb.md`, which the commit creates, and the unguarded read
    killed a 50-capsule run at capsule 26, taking the remaining 24 with it.
    6 of those 50 capsules carry a non-python code path.

    Returns (sources, skipped) where `skipped` maps path -> reason, so the
    skip is always visible rather than silent.
    """
    sources, skipped = {}, {}
    for p in paths:
        try:
            sources[p] = get_file_content(repo, parent, p)
        except RuntimeError as exc:
            skipped[p] = str(exc)
    return sources, skipped


def _legacy_failure_kind_for(res):
    """Superseded by failure_kind_for above; kept only so the diff stays small.

    apparatus = OUR tooling failed. The trace gate is non-negotiable: rc != 0
    or any tool event is apparatus, always. Otherwise the generator reported
    failure kind is used (invalid = the model output did not conform). Never
    re-label the model failure as ours, and never default a missing value to
    a qualifying outcome.
    """
    if res.tool_events != 0 or res.rc != 0:
        return "apparatus"
    if not res.ok:
        return res.failure or "invalid"
    return None


def append_manifest(record_dict, manifest_path=None):
    """Append a record to the manifest. Defaults to the pilot manifest
    miner/out/patches/manifest.jsonl; a --capsules run passes the routed
    manifest so records never pool into the fitted sample file."""
    path = manifest_path if manifest_path is not None else MANIFEST_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record_dict, sort_keys=True) + "\n")


def load_pilot_capsules(path=None):
    """Load pre-registered pilot capsules from the given path, defaulting to
    the committed pilot file docs/miner/2026-08-15-pilot-capsules.json.

    An explicit path (--capsules) selects a different committed capsule set,
    e.g. the held-out predictor experiment. The default is unchanged so
    existing invocations read exactly the pilot file as before.
    """
    capsules_path = Path(path) if path is not None else PILOT_CAPSULES_PATH
    if not capsules_path.exists():
        raise FileNotFoundError(f"Capsules file not found: {capsules_path}")
    with open(capsules_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    return data.get("capsules", [])


def run_generation(pilot=True, family=None, limit=None, dry_run=False,
                   capsules_path=None, resume=False, provider="claude",
                   recipe=None, experiment_id=None, alternate_specs=None,
                   jobs=1, pipeline=False, semantic_selection=None,
                   v4_context_freeze=None,
                   stage_transports=None):
    """Run generation driver or plan dry-run."""
    if provider not in ("claude", "qwen"):
        raise ValueError("provider must be claude or qwen")
    if isinstance(jobs, bool) or not isinstance(jobs, int) or not 1 <= jobs <= 64:
        raise ValueError("jobs must be an integer between 1 and 64")
    if provider == "claude" and jobs != 1:
        raise ValueError("Claude provider supports only jobs=1")
    if provider == "qwen" and not dry_run and not recipe:
        raise ValueError("Qwen live runs require an explicit recipe")
    if provider == "qwen" and not dry_run and not experiment_id:
        raise ValueError("Qwen live runs require an explicit experiment ID")
    if (
        provider == "qwen"
        and not dry_run
        and experiment_id in {
            qwen_spec_context.SPEC_INPUT_EXPERIMENT_ID,
            qwen_spec_context.ALTERNATE_EXPERIMENT_ID,
        }
        and not v4_context_freeze
    ):
        raise ValueError("v4 Qwen dispatch requires --v4-context-freeze")
    if (
        pipeline
        and experiment_id in {
            qwen_spec_context.SPEC_INPUT_EXPERIMENT_ID,
            qwen_spec_context.ALTERNATE_EXPERIMENT_ID,
        }
    ):
        raise ValueError("v4 Qwen dispatch uses the verified freeze-aware direct coordinator")

    capsules = load_pilot_capsules(capsules_path)
    validated_records = record.read_all(record.VALIDATED)

    if provider == "qwen" and not dry_run:
        if limit is not None:
            capsules = capsules[:limit]
        for cap in capsules:
            if cap["sha"] not in validated_records:
                raise SystemExit(
                    f"capsule {cap['sha'][:12]} is not in {record.VALIDATED}; "
                    "the selection and the corpus have diverged"
                )
        if pipeline:
            return _run_qwen_pipeline_generation(
                capsules,
                validated_records,
                family=family,
                resume=resume,
                recipe=recipe,
                experiment_id=experiment_id,
                alternate_specs=alternate_specs,
                capsules_path=capsules_path,
                jobs=jobs,
                semantic_selection=semantic_selection,
                stage_transports=stage_transports,
            )
        return _run_qwen_generation(
            capsules,
            validated_records,
            family=family,
            resume=resume,
            recipe=recipe,
            experiment_id=experiment_id,
            alternate_specs=alternate_specs,
            capsules_path=capsules_path,
            jobs=jobs,
            v4_context_freeze=v4_context_freeze,
        )

    qwen_run = None
    qwen_recipe = None
    frozen_source = None
    if provider == "qwen":
        if recipe:
            qwen_recipe = inference.load_recipe(recipe)
        if alternate_specs:
            frozen_source = _load_frozen_alternate_source(alternate_specs)
        if not dry_run:
            qwen_run = _start_qwen_run(
                recipe,
                experiment_id,
                capsules_path=capsules_path,
                frozen_source=frozen_source,
                jobs=jobs,
            )

    # Every artifact under out/ routes with the capsule source: the pilot
    # keeps miner/out/patches and miner/out/specs exactly as today; a
    # custom --capsules run writes to out/patches-<stem> and
    # out/specs-<stem> so the held-out run can never pool into (or read
    # from) the fitted set.
    routed_experiment_id = experiment_id if provider == "qwen" else None
    patches_root = patches_root_for(capsules_path, routed_experiment_id)
    specs_root = specs_root_for(capsules_path, routed_experiment_id)
    manifest_path = manifest_path_for(capsules_path, routed_experiment_id)
    # The patch_path strings in the manifest are relative to the BenchMe
    # repo root (patchrun resolves them against record.BENCH). The repo
    # layout is fixed: <repo>/<ROOT.name>/<out>/... -- record.OUT is
    # ROOT/out in production, and tests route it under tmp_path, so build
    # the prefix from the layout names rather than filesystem relative_to.
    if routed_experiment_id is None:
        patches_rel = (Path(ROOT.name) / record.OUT.name / patches_root.name).as_posix()
    else:
        patches_rel = (
            Path(ROOT.name)
            / record.OUT.name
            / "inference"
            / routed_experiment_id
            / "patches"
        ).as_posix()

    if limit is not None:
        capsules = capsules[:limit]

    # --resume skips capsules already generated CLEANLY and RETRIES any the
    # session limit interrupted. A limit-interrupted capsule has a partial
    # panel, and an unevenly-probed capsule is exactly what made the pilot's
    # headline a floor rather than a measurement -- so it is regenerated, not
    # kept. Skipping is by capsule, so no capsule is ever half-written twice.
    if resume and provider == "claude":
        done, interrupted = completed_capsules(manifest_path)
        before = len(capsules)
        capsules = [c for c in capsules if c["sha"] not in done]
        print("resume: %d already complete, %d interrupted and will be redone, "
              "%d of %d capsules to run"
              % (len(done), len(interrupted & {c["sha"] for c in capsules}),
                 len(capsules), before))
    clean_fams = clean_families(manifest_path) if resume and provider == "claude" else {}
    qwen_clean = (
        _qwen_persisted_logical_records(experiment_id, specs_root, manifest_path)
        if resume and provider == "qwen"
        else set()
    )

    # A selected capsule that is not in the validated corpus means the
    # selection and the corpus have diverged: generating against stale
    # source_files metadata would silently grade the wrong shape. Fail loud.
    for cap in capsules:
        if cap["sha"] not in validated_records:
            raise SystemExit(
                f"capsule {cap['sha'][:12]} is not in {record.VALIDATED}; "
                "the selection and the corpus have diverged")

    planned = {
        "capsules": len(capsules),
        "spec_calls": 0,
        "operator_mutants": 0,
        "operator_unavailable_paths": 0,
        "semantic_calls": 0,
        "alternate_calls": 0,
    }

    if dry_run:
        provider_label = (
            qwen_recipe.identity["served_model_alias"] if provider == "qwen" and qwen_recipe else "Qwen"
            if provider == "qwen" else "Sonnet"
        )
        print("=== Mutant and Alternate Generation Plan (DRY RUN) ===")
        print(f"Capsules selected: {len(capsules)}")
        print(f"Target family filter: {family or 'all'}")

    for idx, cap in enumerate(capsules, 1):
        sha = cap["sha"]
        parent = cap["parent"]
        sha12 = sha[:12]
        val_rec = validated_records.get(sha, {})
        full_files = val_rec.get("files", cap.get("source_files", []))
        subject = val_rec.get("subject", f"Commit {sha12}")
        test_paths, code_paths = validate.split_paths(full_files)

        if dry_run:
            print(f"\nCapsule {idx}/{len(capsules)} [{sha12}]:")
            print(f"  Subject: {subject}")
            print(f"  Code files ({len(code_paths)}): {code_paths}")

        # Spec state for this capsule
        spec_text = None
        spec_unclear = False
        spec_leaked = False

        # ---------------------------------------------------------------------
        # 1. SPEC
        # ---------------------------------------------------------------------
        run_spec = family in (None, "spec", "alternate") and not (
            provider == "qwen" and family == "alternate"
        )
        spec_file = specs_root / f"{sha12}.json"

        load_existing_spec = provider == "claude" or (
            provider == "qwen" and (sha, "spec", 1) in qwen_clean
        )
        if spec_file.exists() and load_existing_spec:
            try:
                with open(spec_file, "r", encoding="utf-8") as sf:
                    sdata = json.load(sf)
                    spec_text = sdata.get("spec")
                    spec_unclear = sdata.get("unclear", False)
                    spec_leaked = sdata.get("leaked", False)
            except Exception:
                pass

        if run_spec and (not spec_file.exists() or not load_existing_spec):
            planned["spec_calls"] += 1
            if dry_run:
                print(f"  [spec] Planned: 1 LLM call ({provider_label}, region context)")
            else:
                ref_diff = validate.make_patch(record.REPO, parent, sha, code_paths)
                reg_chunks = []
                spec_sources, spec_skipped = readable_parent_paths(
                    record.REPO, parent, code_paths)
                if spec_skipped:
                    print("  [spec] skipped %d unreadable-at-parent path(s): %s"
                          % (len(spec_skipped), ", ".join(sorted(spec_skipped))))
                for p in [q for q in code_paths if q in spec_sources]:
                    src_p = spec_sources[p]
                    lines_added = regions.changed_lines(record.REPO, parent, sha, p, added_only=True)
                    regs_p = regions.enclosing_regions(src_p, lines_added)
                    rt = regions.render_region(src_p, regs_p, changed=lines_added)
                    if len(spec_sources) > 1:
                        reg_chunks.append(f"### FILE: {p}\n" + rt)
                    else:
                        reg_chunks.append(rt)
                regions_text = "\n".join(reg_chunks)

                prompt_text = prompts.build_spec_prompt(subject, ref_diff, regions_text)
                prompt_sha = prompt_sha256(prompt_text)

                if provider == "qwen":
                    call_info = _qwen_call(
                        qwen_run, prompt_text, "spec", 1, sha
                    )
                    res = call_info["result"]
                else:
                    res = llm.call(prompt_text, model="sonnet")
                raise_if_session_limited(res)
                val = validate_response.validate(res.text, "spec")

                qwen_failure = failure_kind_for(res) if provider == "qwen" else None
                if (
                    (provider == "qwen" and qwen_failure is not None)
                    or res.tool_events != 0
                    or not res.ok
                    or not val.ok
                ):
                    # OUR failure (tool event, harness error) and the
                    # GENERATOR's failure (malformed JSON) are different facts
                    # and must not both be recorded as `unclear`. `unclear` is
                    # the MODEL's own honest report that the fix's intent could
                    # not be determined -- a finding about the capsule. Booking
                    # a harness failure as `unclear` would attribute our defect
                    # to the commit, which is the one thing this project forbids
                    # outright.
                    spec_unclear = True
                    failure_kind = qwen_failure or failure_kind_for(res) or "invalid"
                    sdata = {
                        "sha": sha,
                        "spec": None,
                        "unclear": None,
                        "failure": failure_kind,
                        "leaked": False,
                        "symbols_leaked": [],
                        "leak_lint_version": (
                            prompts.SPEC_LEAK_LINT_V2_VERSION
                            if experiment_id == V4_SPEC_INPUT_EXPERIMENT_ID
                            else "spec-leak-lint-v1"
                        ),
                        "leak_lint_sha256": (
                            prompts.SPEC_LEAK_LINT_V2_SHA256
                            if experiment_id == V4_SPEC_INPUT_EXPERIMENT_ID
                            else None
                        ),
                        "prompt_sha256": prompt_sha,
                        "cost_usd": res.cost_usd,
                        "elapsed_ms": res.elapsed_ms,
                        "tool_events": res.tool_events,
                        "validation_reason": (
                            res.reason if provider == "qwen" and qwen_failure
                            else val.reason if val else "apparatus"
                        ),
                        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    }
                else:
                    data = val.data
                    spec_text = data.get("spec", "")
                    spec_unclear = data.get("unclear", False)
                    leak_fields = _spec_leak_fields(
                        experiment_id, spec_text, ref_diff, spec_unclear
                    )
                    leaked_syms = leak_fields["symbols_leaked"]
                    spec_leaked = leak_fields["leaked"]
                    sdata = {
                        "sha": sha,
                        "spec": spec_text,
                        "unclear": spec_unclear,
                        **leak_fields,
                        "prompt_sha256": prompt_sha,
                        "cost_usd": res.cost_usd,
                        "elapsed_ms": res.elapsed_ms,
                        "tool_events": res.tool_events,
                        "validation_reason": None,
                        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    }

                if provider == "qwen":
                    sdata.update(
                        _qwen_result_fields(
                            qwen_run, res, call_info["request_id"], call_info["prompt"]
                        )
                    )
                    _qwen_record_attempts(qwen_run, call_info)

                specs_root.mkdir(parents=True, exist_ok=True)
                with open(spec_file, "x", encoding="utf-8") as sf:
                    sf.write(json.dumps(sdata, indent=2) + "\n")
                    sf.flush()
                    os.fsync(sf.fileno())

        # ---------------------------------------------------------------------
        # 2. OPERATOR
        # ---------------------------------------------------------------------
        # --resume skips a family already generated cleanly for this capsule.
        # Operator mutants are mechanical and free, so they are regenerated
        # regardless; only the paid families are skipped.
        done_fams = clean_fams.get(sha, set()) if resume else set()
        run_op = family in (None, "operator")
        if run_op:
            all_op_mutants = []
            if provider == "claude" and dry_run:
                op_sources, op_skipped = readable_parent_paths(
                    record.REPO, sha, code_paths
                )
                if op_skipped:
                    print(
                        "  [operator] source path(s) unavailable: %d (%s)"
                        % (len(op_skipped), ", ".join(sorted(op_skipped)))
                    )
            else:
                op_sources, op_skipped = None, {}
            for p in code_paths:
                if op_sources is not None:
                    if p not in op_sources:
                        continue
                    src_sha = op_sources[p]
                else:
                    src_sha = get_file_content(record.REPO, sha, p)
                lines_added = regions.changed_lines(record.REPO, parent, sha, p, added_only=True)
                muts = mutate_operator.mutants_for(src_sha, p, lines_added, cap=12)
                if muts != mutate_operator.NO_SITES and isinstance(muts, list):
                    all_op_mutants.extend(muts)

            planned["operator_mutants"] += len(all_op_mutants)
            planned["operator_unavailable_paths"] += len(op_skipped)
            if dry_run:
                print(f"  [operator] Planned: {len(all_op_mutants)} mechanical mutants (cap=12)")
            else:
                out_dir = patches_root / sha12
                out_dir.mkdir(parents=True, exist_ok=True)
                for op_idx, mut in enumerate(all_op_mutants, 1):
                    op_src, op_skipped = readable_parent_paths(
                        record.REPO, parent, [mut.path])
                    if mut.path in op_skipped:
                        # Nothing at the parent to diff against: a property of
                        # the capsule, not a generator failure. Skip, never abort.
                        continue
                    src_parent = op_src[mut.path]
                    patch_text = make_unified_diff(src_parent, mut.source, mut.path)
                    patch_name = f"operator-{op_idx:02d}.patch"
                    patch_file = out_dir / patch_name
                    _write_patch_exclusive(patch_file, patch_text)

                    p_sha256 = hashlib.sha256(patch_text.encode("utf-8")).hexdigest()
                    manifest_rec = {
                        "sha": sha,
                        "family": "operator",
                        "provenance": f"operator:{mut.category}:{mut.description}",
                        "patch_path": f"{patches_rel}/{sha12}/{patch_name}",
                        "patch_sha256": p_sha256,
                        "model": None,
                        "angle": None,
                        "prompt_sha256": None,
                        "context_kind": "region",
                        "context_chars": 0,
                        "why_wrong": None,
                        "distinguishing_input": None,
                        "approach": None,
                        "confidence": None,
                        "cost_usd": 0.0,
                        "elapsed_ms": 0.0,
                        "tool_events": 0,
                        "validation_reason": None,
                        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    }
                    if provider == "qwen":
                        manifest_rec.update(_qwen_config_fields(qwen_run))
                    append_manifest(manifest_rec, manifest_path)

        # ---------------------------------------------------------------------
        # 3. SEMANTIC
        # ---------------------------------------------------------------------
        qwen_semantic_complete = provider == "qwen" and all(
            (sha, "semantic", index) in qwen_clean
            for index in range(1, len(prompts.ANGLES) + 1)
        )
        run_sem = (family in (None, "semantic")
                   and "semantic" not in done_fams
                   and not qwen_semantic_complete)
        if family in (None, "semantic") and not run_sem:
            print("  [semantic] already generated cleanly, skipping (resume)")
        if run_sem:
            planned["semantic_calls"] += len(prompts.ANGLES)
            if dry_run:
                print(f"  [semantic] Planned: {len(prompts.ANGLES)} LLM calls ({provider_label}, 4 angles)")
            else:
                sources_parent = {}
                regions_by_path = {}
                reg_chunks = []
                mutable_paths = []
                sem_sources, sem_skipped = readable_parent_paths(
                    record.REPO, parent, code_paths)
                if sem_skipped:
                    print("  [semantic] skipped %d unreadable-at-parent path(s): %s"
                          % (len(sem_skipped), ", ".join(sorted(sem_skipped))))
                for p in [q for q in code_paths if q in sem_sources]:
                    src_p = sem_sources[p]
                    lines_added = regions.changed_lines(record.REPO, parent, sha, p, added_only=False)
                    regs_p = regions.enclosing_regions(src_p, lines_added)
                    if not regs_p:
                        continue
                    mutable_paths.append(p)
                    sources_parent[p] = src_p
                    regions_by_path[p] = regs_p
                    rt = regions.render_region(src_p, regs_p, changed=lines_added)
                    reg_chunks.append((p, rt))

                if not mutable_paths:
                    for sem_idx, angle in enumerate(prompts.ANGLES, 1):
                        manifest_rec = {
                            "sha": sha,
                            "family": "semantic",
                            "provenance": f"semantic:{angle}",
                            "patch_path": None,
                            "patch_sha256": None,
                            "model": "sonnet" if provider == "claude" else None,
                            "angle": angle,
                            "prompt_sha256": None,
                            "context_kind": "region",
                            "context_chars": 0,
                            "why_wrong": None,
                            "distinguishing_input": None,
                            "approach": None,
                            "confidence": None,
                            "cost_usd": 0.0,
                            "elapsed_ms": 0.0,
                            "tool_events": 0,
                            "validation_reason": "not_minable:no_python_code_paths",
                            "raw_text": None,
                            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                        }
                        if provider == "qwen":
                            manifest_rec.update(_qwen_config_fields(qwen_run))
                        append_manifest(manifest_rec, manifest_path)
                else:
                    ref_diff = validate.make_patch(record.REPO, parent, sha, mutable_paths)
                    formatted_chunks = []
                    for p, rt in reg_chunks:
                        if len(mutable_paths) > 1:
                            formatted_chunks.append(f"### FILE: {p}\n" + rt)
                        else:
                            formatted_chunks.append(rt)
                    regions_text = "\n".join(formatted_chunks)

                for sem_idx, angle in enumerate(prompts.ANGLES, 1):
                    if provider == "qwen" and (sha, "semantic", sem_idx) in qwen_clean:
                        print(f"  [semantic] angle {sem_idx} already generated cleanly, skipping (resume)")
                        continue
                    prompt_text = prompts.build_mutant_prompt(
                        subject, regions_text, ref_diff, angle, ", ".join(mutable_paths)
                    )
                    prompt_sha = prompt_sha256(prompt_text)

                    if provider == "qwen":
                        call_info = _qwen_call(
                            qwen_run,
                            prompt_text,
                            "semantic",
                            sem_idx,
                            sha,
                            angle=angle,
                        )
                        res = call_info["result"]
                    else:
                        res = llm.call(prompt_text, model="sonnet")
                    raise_if_session_limited(res)
                    val_reason = None
                    data = {}

                    qwen_failure = failure_kind_for(res) if provider == "qwen" else None
                    if (
                        (provider == "qwen" and qwen_failure is not None)
                        or res.tool_events != 0
                        or not res.ok
                    ):
                        val_reason = qwen_failure or failure_kind_for(res)
                    else:
                        val = validate_response.validate(res.text, "mutant")
                        if not val.ok:
                            val_reason = val.reason
                        else:
                            data = val.data
                            try:
                                spliced = splice.splice_all(sources_parent, regions_by_path, data["region"])
                            except splice.SpliceError:
                                val_reason = "splice_error"
                            else:
                                for p, new_src in spliced.items():
                                    if not check_syntax(new_src):
                                        val_reason = "syntax_error"
                                        break
                                if val_reason is None:
                                    for p, new_src in spliced.items():
                                        if not check_drift(sources_parent[p], new_src, regions_by_path[p]):
                                            val_reason = "drift_guard"
                                            break

                    patch_path_str = None
                    p_sha256 = None

                    if val_reason is None:
                        diff_parts = []
                        for p in mutable_paths:
                            diff_parts.append(make_unified_diff(sources_parent[p], spliced[p], p))
                        patch_text = "".join(diff_parts)
                        if _nonempty_patch(patch_text):
                            patch_name = f"semantic-{sem_idx:02d}.patch"
                            out_dir = patches_root / sha12
                            out_dir.mkdir(parents=True, exist_ok=True)
                            patch_file = out_dir / patch_name
                            _write_patch_exclusive(patch_file, patch_text)

                            patch_path_str = f"{patches_rel}/{sha12}/{patch_name}"
                            p_sha256 = hashlib.sha256(patch_text.encode("utf-8")).hexdigest()
                        else:
                            val_reason = "no_change"

                    manifest_rec = {
                        "sha": sha,
                        "family": "semantic",
                        "provenance": f"semantic:{angle}",
                        "patch_path": patch_path_str,
                        "patch_sha256": p_sha256,
                        "model": "sonnet" if provider == "claude" else None,
                        "angle": angle,
                        "prompt_sha256": prompt_sha,
                        "context_kind": "region",
                        "context_chars": len(prompt_text),
                        "why_wrong": data.get("why_wrong"),
                        "distinguishing_input": data.get("distinguishing_input"),
                        "approach": None,
                        "confidence": data.get("confidence"),
                        "cost_usd": res.cost_usd,
                        "elapsed_ms": res.elapsed_ms,
                        "tool_events": res.tool_events,
                        "validation_reason": val_reason,
                        "raw_text": res.text if val_reason is not None else None,
                        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    }
                    if provider == "qwen":
                        manifest_rec.update(
                            _qwen_result_fields(
                                qwen_run, res, call_info["request_id"], call_info["prompt"]
                            )
                        )
                        manifest_rec["sample_index"] = sem_idx
                        manifest_rec.update(
                            _qwen_manifest_link(
                                qwen_run, sha, "semantic", sem_idx, manifest_path
                            )
                        )
                        downstream_link = (
                            manifest_rec if manifest_rec.get("patch_path") else None
                        )
                        _qwen_record_attempts(
                            qwen_run,
                            call_info,
                            downstream_link,
                        )
                    append_manifest(manifest_rec, manifest_path)

        # ---------------------------------------------------------------------
        # 4. ALTERNATE
        # ---------------------------------------------------------------------
        qwen_alternate_complete = provider == "qwen" and all(
            (sha, "alternate", index) in qwen_clean for index in (1, 2)
        )
        run_alt = (family in (None, "alternate")
                   and "alternate" not in done_fams
                   and not qwen_alternate_complete)
        if family in (None, "alternate") and not run_alt:
            print("  [alternate] already generated cleanly, skipping (resume)")
        # In a dry run no spec call was made, so `spec_text` is None for every
        # capsule and a spec-dependent gate would report zero alternates
        # planned -- silently hiding the entire too-strict control from the
        # plan. The dry run must predict what a real run WILL do, so it gates
        # only on what is knowable without calling the model.
        frozen_spec_text = None
        frozen_exclusion = None
        if provider == "qwen":
            if frozen_source is None:
                frozen_exclusion = "frozen alternate source was not supplied"
            elif frozen_source.error:
                frozen_exclusion = frozen_source.error
            elif sha not in frozen_source.entries:
                frozen_exclusion = frozen_source.exclusions.get(
                    sha, "capsule SHA is missing from the frozen source"
                )
            else:
                frozen_spec_text = frozen_source.entries[sha]
            spec_text = frozen_spec_text
            spec_unclear = frozen_spec_text is None
            spec_leaked = False

        if dry_run and provider != "qwen":
            qualifies_alt = (len(code_paths) == 1)
        elif dry_run and provider == "qwen":
            qualifies_alt = len(code_paths) == 1 and frozen_spec_text is not None
        elif provider == "qwen":
            qualifies_alt = len(code_paths) == 1 and frozen_spec_text is not None
        else:
            qualifies_alt = ((len(code_paths) == 1) and (spec_text is not None)
                             and (not spec_unclear) and (not spec_leaked))

        if run_alt:
            if qualifies_alt:
                planned["alternate_calls"] += 2
                if dry_run:
                    print(f"  [alternate] Planned: 2 LLM calls ({provider_label}, whole-file context)")
                else:
                    path = code_paths[0]
                    alt_src, alt_skipped = readable_parent_paths(
                        record.REPO, parent, [path])
                    if path in alt_skipped:
                        print("  [alternate] skipped: %s unreadable at parent" % path)
                        continue
                    src_parent = alt_src[path]
                    # NOTE: build_alternate_prompt takes NO reference diff
                    prompt_text = prompts.build_alternate_prompt(subject, spec_text, src_parent, path)
                    prompt_sha = prompt_sha256(prompt_text)

                    for alt_idx in range(1, 3):
                        if provider == "qwen" and (sha, "alternate", alt_idx) in qwen_clean:
                            print(f"  [alternate] position {alt_idx} already generated cleanly, skipping (resume)")
                            continue
                        if provider == "qwen":
                            call_info = _qwen_call(
                                qwen_run,
                                prompt_text,
                                "alternate",
                                alt_idx,
                                sha,
                            )
                            call_info["frozen_alternate_source_sha256"] = frozen_source.file_sha256
                            call_info["frozen_alternate_source_provenance"] = frozen_source.provenance
                            res = call_info["result"]
                        else:
                            call_info = None
                            res = llm.call(prompt_text, model="sonnet")
                        raise_if_session_limited(res)
                        val_reason = None
                        data = {}

                        qwen_failure = failure_kind_for(res) if provider == "qwen" else None
                        if (
                            (provider == "qwen" and qwen_failure is not None)
                            or res.tool_events != 0
                            or not res.ok
                        ):
                            val_reason = qwen_failure or failure_kind_for(res)
                        else:
                            val = validate_response.validate(res.text, "alternate")
                            if not val.ok:
                                val_reason = val.reason
                            else:
                                data = val.data
                                new_src = data.get("full_file", "")
                                if not check_syntax(new_src):
                                    val_reason = "syntax_error"

                        patch_path_str = None
                        p_sha256 = None

                        if val_reason is None:
                            patch_text = make_unified_diff(src_parent, data["full_file"], path)
                            if _nonempty_patch(patch_text):
                                patch_name = f"alternate-{alt_idx:02d}.patch"
                                out_dir = patches_root / sha12
                                out_dir.mkdir(parents=True, exist_ok=True)
                                patch_file = out_dir / patch_name
                                _write_patch_exclusive(patch_file, patch_text)

                                patch_path_str = f"{patches_rel}/{sha12}/{patch_name}"
                                p_sha256 = hashlib.sha256(patch_text.encode("utf-8")).hexdigest()
                            else:
                                val_reason = "no_change"

                        manifest_rec = {
                            "sha": sha,
                            "family": "alternate",
                            "provenance": "alternate" if provider == "claude" else f"alternate:{alt_idx}",
                            "patch_path": patch_path_str,
                            "patch_sha256": p_sha256,
                            "model": "sonnet" if provider == "claude" else None,
                            "angle": None,
                            "prompt_sha256": prompt_sha,
                            "context_kind": "whole_file",
                            "context_chars": len(prompt_text),
                            "why_wrong": None,
                            "distinguishing_input": None,
                            "approach": data.get("approach"),
                            "confidence": data.get("confidence"),
                            "cost_usd": res.cost_usd,
                            "elapsed_ms": res.elapsed_ms,
                            "tool_events": res.tool_events,
                            "validation_reason": val_reason,
                            "raw_text": res.text if val_reason is not None else None,
                            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                        }
                        if provider == "qwen":
                            manifest_rec.update(
                                _qwen_result_fields(
                                    qwen_run, res, call_info["request_id"], call_info["prompt"]
                                )
                            )
                            manifest_rec["frozen_alternate_source_sha256"] = (
                                frozen_source.file_sha256
                            )
                            manifest_rec["frozen_alternate_source_provenance"] = (
                                frozen_source.provenance
                            )
                            manifest_rec["sample_index"] = alt_idx
                            manifest_rec.update(
                                _qwen_manifest_link(
                                    qwen_run, sha, "alternate", alt_idx, manifest_path
                                )
                            )
                            downstream_link = (
                                manifest_rec if manifest_rec.get("patch_path") else None
                            )
                            _qwen_record_attempts(
                                qwen_run,
                                call_info,
                                downstream_link,
                            )
                        append_manifest(manifest_rec, manifest_path)
            else:
                if provider == "qwen" and frozen_exclusion:
                    reason = frozen_exclusion
                else:
                    reason = "multi-file capsule" if len(code_paths) != 1 else "spec unclear/leaked/missing"
                print(f"  [alternate] Excluded ({reason})")

    if dry_run:
        print("\nSummary of planned work:")
        print(f"  Total capsules: {planned['capsules']}")
        print(f"  Spec calls: {planned['spec_calls']}")
        operator_unavailable = (
            f"; source path(s) unavailable: {planned['operator_unavailable_paths']}"
            if planned["operator_unavailable_paths"]
            else ""
        )
        print(
            f"  Operator mutants: {planned['operator_mutants']} "
            f"(mechanical, 0 LLM calls{operator_unavailable})"
        )
        print(f"  Semantic calls: {planned['semantic_calls']}")
        print(f"  Alternate calls: {planned['alternate_calls']}")
        total_llm = planned['spec_calls'] + planned['semantic_calls'] + planned['alternate_calls']
        print(f"  Total LLM calls: {total_llm} (0 calls executed during dry-run)")
        print("=== End of Plan ===")


def main():
    parser = argparse.ArgumentParser(description="Mutant and alternate generation driver.")
    parser.add_argument("--pilot", action="store_true", help="Read pre-registered pilot capsules.")
    parser.add_argument(
        "--capsules",
        default=None,
        help="Path to a custom capsules JSON file to generate for instead of "
             "the pre-registered pilot set.",
    )
    parser.add_argument(
        "--family",
        choices=["operator", "semantic", "alternate", "spec"],
        default=None,
        help="Filter execution to a specific family.",
    )
    parser.add_argument("--limit", type=int, default=None, help="Limit number of capsules to process.")
    parser.add_argument("--dry-run", action="store_true", help="Plan and print without making LLM calls or writing files.")
    parser.add_argument("--resume", action="store_true",
                        help="Skip capsules already generated cleanly; retry any the session limit interrupted.")
    parser.add_argument("--provider", choices=["claude", "qwen"], default="claude",
                        help="Generation provider (default: claude).")
    parser.add_argument("--recipe", default=None,
                        help="Pinned Qwen recipe; required for Qwen live calls.")
    parser.add_argument("--experiment-id", default=None,
                        help="Stable Qwen experiment ID; required for Qwen live calls.")
    parser.add_argument("--alternate-specs", default=None,
                        help="Read-only frozen SHA-to-spec source for Qwen alternates.")
    parser.add_argument("--v4-context-freeze", default=None,
                        help="Verified persisted v4 BoundedSpecContext freeze record.")
    parser.add_argument("--jobs", type=int, default=1,
                        help="Provider concurrency, from 1 through 64 (Claude supports 1 only).")
    parser.add_argument("--pipeline", action="store_true",
                        help="Use the strict Qwen spec-freeze-alternate-semantic coordinator.")
    args = parser.parse_args()

    if not 1 <= args.jobs <= 64:
        parser.error("--jobs must be between 1 and 64")
    if args.provider == "claude" and args.jobs != 1:
        parser.error("Claude provider supports only --jobs 1")
    if args.provider == "qwen" and not args.dry_run:
        if not args.recipe:
            parser.error("--recipe is required for Qwen live calls")
        if not args.experiment_id:
            parser.error("--experiment-id is required for Qwen live calls")

    try:
        run_generation(pilot=args.pilot, family=args.family, limit=args.limit,
                       dry_run=args.dry_run, capsules_path=args.capsules,
                       resume=args.resume, provider=args.provider,
                       recipe=args.recipe, experiment_id=args.experiment_id,
                       alternate_specs=args.alternate_specs, jobs=args.jobs,
                       pipeline=args.pipeline, v4_context_freeze=args.v4_context_freeze)
    except SessionLimitReached as exc:
        # Quota exhausted. Exit cleanly instead of letting every remaining
        # call refuse: measured at ~0.4 refusals/second, 69 then 70 of them on
        # two occasions, each one contaminating a partly-generated capsule that
        # --resume must then discard. Stopping at the FIRST refusal turns 18
        # damaged capsules into 1. Records already written stay on disk and are
        # honest apparatus; --resume redoes only the interrupted capsule.
        print()
        print('SESSION LIMIT: %s' % exc)
        print('Stopped at the first refusal rather than burning the remaining')
        print('capsules. Re-run the same command with --resume once quota returns.')
        raise SystemExit(3)


if __name__ == "__main__":
    main()
