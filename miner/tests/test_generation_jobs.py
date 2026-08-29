"""High-signal tests for bounded, deterministic inference dispatch."""

from dataclasses import fields, is_dataclass
from threading import Event, Lock, Thread, get_ident
import time

import pytest

import generation_jobs
import inference


def _job(sequence: int) -> generation_jobs.CallJob:
    return generation_jobs.CallJob(
        sequence=sequence,
        capsule_sha=f"{sequence:040x}",
        family="semantic",
        angle=f"angle-{sequence}",
        sample_index=sequence + 1,
        prompt=f"prompt-{sequence}",
        prompt_sha256=f"{sequence:064x}",
        schema_kind="mutant",
    )


def _result(text: str, *, failure=None, reason=None) -> inference.LLMResult:
    return inference.LLMResult(
        text=text,
        tool_events=0,
        cost_usd=0.0,
        elapsed_ms=1.0,
        num_turns=1,
        rc=0,
        ok=failure is None,
        failure=failure,
        reason=reason,
    )


def test_call_shapes_are_frozen_and_exact():
    assert is_dataclass(generation_jobs.CallJob)
    assert is_dataclass(generation_jobs.CallOutcome)
    assert generation_jobs.CallJob.__dataclass_params__.frozen is True
    assert generation_jobs.CallOutcome.__dataclass_params__.frozen is True
    assert [field.name for field in fields(generation_jobs.CallJob)] == [
        "sequence",
        "capsule_sha",
        "family",
        "angle",
        "sample_index",
        "prompt",
        "prompt_sha256",
        "schema_kind",
    ]
    assert [field.name for field in fields(generation_jobs.CallOutcome)] == [
        "job",
        "result",
    ]


@pytest.mark.parametrize("workers", [0, 65, True, False, 1.0, "2"])
def test_dispatch_rejects_invalid_worker_bounds_and_bool(workers):
    with pytest.raises(ValueError, match="max_workers"):
        list(generation_jobs.dispatch([], lambda job: _result(job.prompt), workers))


@pytest.mark.parametrize(
    "jobs, message",
    [([_job(-1)], "non-negative"), ([_job(0), _job(0)], "unique"), ([_job(1), _job(0)], "ascending")],
)
def test_dispatch_rejects_unsafe_sequence_order(jobs, message):
    with pytest.raises(ValueError, match=message):
        list(generation_jobs.dispatch(jobs, lambda job: _result(job.prompt), 2))


def test_jobs_one_is_inline_and_preserves_input_sequence(monkeypatch):
    main_thread = get_ident()
    invoke_threads = []

    def forbidden_executor(*args, **kwargs):
        raise AssertionError("jobs=1 must not construct an executor")

    monkeypatch.setattr(generation_jobs, "ThreadPoolExecutor", forbidden_executor)

    def invoke(job):
        invoke_threads.append(get_ident())
        return _result(job.prompt)

    outcomes = list(generation_jobs.dispatch([_job(0), _job(1), _job(2)], invoke, 1))
    assert [outcome.job.sequence for outcome in outcomes] == [0, 1, 2]
    assert [outcome.result.text for outcome in outcomes] == ["prompt-0", "prompt-1", "prompt-2"]
    assert invoke_threads == [main_thread, main_thread, main_thread]


def test_dispatch_uses_a_sliding_window_and_never_submits_the_whole_iterable():
    release_calls = Event()
    first_window_started = Event()
    fourth_job_requested = Event()
    allow_next_submission = Event()
    yielded = []
    active = 0
    maximum_active = 0
    lock = Lock()
    outcomes = []

    def jobs():
        for sequence in range(7):
            if sequence == 3:
                fourth_job_requested.set()
                assert allow_next_submission.wait(2.0)
            yielded.append(sequence)
            yield _job(sequence)

    def invoke(job):
        nonlocal active, maximum_active
        with lock:
            active += 1
            maximum_active = max(maximum_active, active)
            if active == 3:
                first_window_started.set()
        assert release_calls.wait(2.0)
        with lock:
            active -= 1
        return _result(job.prompt)

    thread = Thread(
        target=lambda: outcomes.extend(generation_jobs.dispatch(jobs(), invoke, 3)),
        daemon=True,
    )
    thread.start()
    assert first_window_started.wait(1.0)
    assert not fourth_job_requested.wait(0.2), "dispatch consumed past its bounded window"

    release_calls.set()
    allow_next_submission.set()
    thread.join(3.0)
    assert not thread.is_alive(), "bounded dispatch did not terminate"
    assert maximum_active <= 3
    assert [outcome.job.sequence for outcome in outcomes] == list(range(7))
    assert yielded == list(range(7))


def test_ready_results_do_not_refill_while_first_job_waits_then_refill_after_ordered_yield():
    first_started = Event()
    later_started = {sequence: Event() for sequence in range(1, 5)}
    beyond_initial_window_requested = Event()
    release_first = Event()
    first_yielded = Event()
    consumed = []
    yielded = []
    state_lock = Lock()
    max_unyielded = 0

    def jobs():
        for sequence in range(5):
            with state_lock:
                consumed.append(sequence)
            if sequence == 3:
                beyond_initial_window_requested.set()
            yield _job(sequence)

    def invoke(job):
        if job.sequence == 0:
            first_started.set()
            assert release_first.wait(2.0)
        else:
            later_started[job.sequence].set()
        return _result(job.prompt)

    outcomes = []

    def run_dispatch():
        nonlocal max_unyielded
        for outcome in generation_jobs.dispatch(jobs(), invoke, 3):
            with state_lock:
                yielded.append(outcome.job.sequence)
                max_unyielded = max(max_unyielded, len(consumed) - len(yielded))
            if outcome.job.sequence == 0:
                first_yielded.set()
            outcomes.append(outcome)

    thread = Thread(
        target=run_dispatch,
        daemon=True,
    )
    thread.start()
    assert first_started.wait(1.0)
    assert later_started[1].wait(1.0)
    assert later_started[2].wait(1.0)
    blocked_phase_overflow = beyond_initial_window_requested.wait(0.25)
    with state_lock:
        consumed_while_blocked = list(consumed)
    assert consumed_while_blocked == [0, 1, 2]

    release_first.set()
    assert first_yielded.wait(1.0)
    assert later_started[3].wait(1.0), "dispatcher did not refill after ordered yield"
    assert later_started[4].wait(1.0), "dispatcher did not refill the bounded window"
    thread.join(3.0)
    assert not thread.is_alive(), "dispatcher deadlocked behind an earlier sequence"
    assert blocked_phase_overflow is False
    assert max_unyielded <= 3
    assert [outcome.job.sequence for outcome in outcomes] == list(range(5))


def test_slow_earliest_job_keeps_lazy_consumption_and_buffer_bounded():
    max_workers = 4
    total_jobs = 64
    first_started = Event()
    initial_later_started = {sequence: Event() for sequence in range(1, max_workers)}
    release_first = Event()
    beyond_initial_window_requested = Event()
    consumed = 0
    submitted = 0
    yielded = 0
    max_unyielded = 0
    state_lock = Lock()
    outcomes = []

    def jobs():
        nonlocal consumed, max_unyielded
        for sequence in range(total_jobs):
            with state_lock:
                consumed += 1
                max_unyielded = max(max_unyielded, consumed - yielded)
            if sequence == max_workers:
                beyond_initial_window_requested.set()
            yield _job(sequence)

    def invoke(job):
        nonlocal submitted, max_unyielded
        with state_lock:
            submitted += 1
            max_unyielded = max(max_unyielded, submitted - yielded)
        if job.sequence == 0:
            first_started.set()
            assert release_first.wait(3.0)
        elif job.sequence < max_workers:
            initial_later_started[job.sequence].set()
        return _result(job.prompt)

    def run_dispatch():
        nonlocal yielded, max_unyielded
        for outcome in generation_jobs.dispatch(jobs(), invoke, max_workers):
            with state_lock:
                yielded += 1
                max_unyielded = max(max_unyielded, consumed - yielded, submitted - yielded)
            outcomes.append(outcome)

    thread = Thread(target=run_dispatch, daemon=True)
    thread.start()
    assert first_started.wait(1.0)
    for event in initial_later_started.values():
        assert event.wait(1.0)
    blocked_phase_overflow = beyond_initial_window_requested.wait(0.25)
    release_first.set()
    thread.join(5.0)

    assert not thread.is_alive(), "bounded dispatcher did not terminate under stress"
    assert blocked_phase_overflow is False
    assert max_unyielded <= max_workers
    assert consumed == total_jobs
    assert submitted == total_jobs
    assert yielded == total_jobs
    assert [outcome.job.sequence for outcome in outcomes] == list(range(total_jobs))


def test_worker_exception_becomes_non_terminal_error_and_later_jobs_still_run():
    invoked = []

    def invoke(job):
        invoked.append(job.sequence)
        if job.sequence == 1:
            raise RuntimeError("provider disconnected")
        return _result(job.prompt)

    outcomes = list(
        generation_jobs.dispatch([_job(sequence) for sequence in range(5)], invoke, 3)
    )
    assert invoked == [0, 1, 2, 3, 4] or set(invoked) == set(range(5))
    failed = outcomes[1].result
    assert failed.ok is False
    assert failed.failure == "error"
    assert failed.reason.startswith("worker_exception:RuntimeError")
    assert [outcome.job.sequence for outcome in outcomes] == list(range(5))
    assert outcomes[2].result.ok is True
