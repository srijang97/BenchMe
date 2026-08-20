"""Bounded, deterministic inference-call dispatch."""

from collections import deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
from typing import Callable, Iterable, Optional

try:
    from .inference import LLMResult
except ImportError:  # pragma: no cover - supports miner/ script-style imports
    from inference import LLMResult  # type: ignore


@dataclass(frozen=True)
class CallJob:
    sequence: int
    capsule_sha: str
    family: str
    angle: Optional[str]
    sample_index: int
    prompt: str
    prompt_sha256: str
    schema_kind: str


@dataclass(frozen=True)
class CallOutcome:
    job: CallJob
    result: LLMResult


def _validate_max_workers(max_workers: int) -> None:
    if isinstance(max_workers, bool) or not isinstance(max_workers, int):
        raise ValueError("max_workers must be an integer between 1 and 64")
    if not 1 <= max_workers <= 64:
        raise ValueError("max_workers must be between 1 and 64")


def _validate_job(job: CallJob, previous_sequence: Optional[int], seen: set[int]) -> int:
    if not isinstance(job, CallJob):
        raise TypeError("jobs must contain CallJob instances")
    sequence = job.sequence
    if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 0:
        raise ValueError("job sequences must be non-negative integers")
    if sequence in seen:
        raise ValueError("job sequences must be unique")
    if previous_sequence is not None and sequence <= previous_sequence:
        raise ValueError("job sequences must be in strictly ascending order")
    seen.add(sequence)
    return sequence


def _normalized_worker_reason(error: Exception) -> str:
    message = " ".join(str(error).split())
    if len(message) > 200:
        message = message[:200]
    reason = f"worker_exception:{type(error).__name__}"
    return f"{reason}: {message}" if message else reason


def _invoke_safely(job: CallJob, invoke: Callable[[CallJob], LLMResult]) -> LLMResult:
    try:
        return invoke(job)
    except Exception as error:
        return LLMResult(
            text="",
            tool_events=0,
            cost_usd=0.0,
            elapsed_ms=0.0,
            num_turns=0,
            rc=0,
            ok=False,
            failure="error",
            reason=_normalized_worker_reason(error),
        )


def dispatch(
    jobs: Iterable[CallJob],
    invoke: Callable[[CallJob], LLMResult],
    max_workers: int,
):
    """Validate the dispatch contract immediately and return its iterator."""

    _validate_max_workers(max_workers)
    return _dispatch(jobs, invoke, max_workers)


def _dispatch(
    jobs: Iterable[CallJob],
    invoke: Callable[[CallJob], LLMResult],
    max_workers: int,
):
    """Run only ``invoke(job)`` in workers and yield outcomes in input order.

    The input must be strictly ordered by its unique, non-negative sequence.
    Only one bounded window is read from the iterable at a time; completed
    later results stay in memory until their earlier sequence is ready.
    """

    iterator = iter(jobs)
    seen: set[int] = set()
    previous_sequence: Optional[int] = None

    if max_workers == 1:
        for job in iterator:
            previous_sequence = _validate_job(job, previous_sequence, seen)
            yield CallOutcome(job, _invoke_safely(job, invoke))
        return

    pending = {}
    ready = {}
    submission_order = deque()

    with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="benchme-inference") as executor:
        def fill_window() -> None:
            nonlocal previous_sequence
            while len(pending) + len(ready) < max_workers:
                try:
                    job = next(iterator)
                except StopIteration:
                    return
                previous_sequence = _validate_job(job, previous_sequence, seen)
                future = executor.submit(_invoke_safely, job, invoke)
                pending[future] = job
                submission_order.append(job.sequence)

        fill_window()
        while pending:
            done, _ = wait(tuple(pending), return_when=FIRST_COMPLETED)
            for future in done:
                job = pending.pop(future)
                ready[job.sequence] = CallOutcome(job, future.result())
                fill_window()
            yielded_ready = False
            while submission_order and submission_order[0] in ready:
                sequence = submission_order.popleft()
                yielded_ready = True
                yield ready.pop(sequence)
            if yielded_ready:
                fill_window()


__all__ = ["CallJob", "CallOutcome", "dispatch"]
