"""Fail fast when the provider is out of quota.

Measured twice on the held-out run: the session limit does not fail ONE call,
it fails every remaining call instantly -- 69 refusals in 165 seconds, then 70
more on the next occasion. Each refusal is free, but it contaminates a capsule
that was partly generated, and a partly-generated capsule has an uneven panel,
which is exactly what turned the pilot's headline into a floor rather than a
measurement. So --resume discards those capsules, and 13.65 dollars of real
work went with them the first time.

Stopping at the first refusal turns 18 damaged capsules into 1.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import generate


class _Res:
    def __init__(self, text):
        self.text = text
        self.ok = False
        self.rc = 0
        self.tool_events = 0
        self.cost_usd = 0.0
        self.failure = 'apparatus'


def test_session_limit_response_raises():
    res = _Res("You've hit your session limit \u00b7 resets 3:50pm (Europe/Dublin)")
    with pytest.raises(generate.SessionLimitReached):
        generate.raise_if_session_limited(res)


def test_ordinary_response_does_not_raise():
    generate.raise_if_session_limited(_Res('{"spec": "ok"}'))
    generate.raise_if_session_limited(_Res(''))
    generate.raise_if_session_limited(_Res(None))


def test_a_response_merely_mentioning_the_limit_does_not_raise():
    # Only a response that STARTS with the refusal is the provider refusing.
    # A model quoting the phrase mid-answer is not a quota event, and treating
    # it as one would halt a healthy run.
    generate.raise_if_session_limited(
        _Res('The docstring says: You\'ve hit your session limit'))


def test_the_exception_carries_the_provider_message():
    res = _Res("You've hit your session limit \u00b7 resets 3:50pm")
    with pytest.raises(generate.SessionLimitReached) as exc:
        generate.raise_if_session_limited(res)
    assert 'session limit' in str(exc.value)


def _manifest(tmp_path, rows):
    import json
    p = tmp_path / 'manifest.jsonl'
    p.write_text(''.join(json.dumps(r) + '\n' for r in rows), encoding='utf-8')
    return p


def test_regenerated_capsule_is_complete_despite_an_older_refusal(tmp_path):
    """THE REGRESSION TEST. The manifest is append-only: a capsule redone after
    a session limit keeps its old refusal record for ever. Treating that stale
    refusal as current marked 18 successfully regenerated capsules incomplete,
    reported 14 of 50 when the truth was 32 of 50, and re-ran paid work on every
    restart."""
    m = _manifest(tmp_path, [
        {'sha': 'a' * 40, 'family': 'semantic', 'provenance': 'semantic:x',
         'timestamp': '2026-08-18T14:00:00', 'raw_text': "You've hit your session limit"},
        {'sha': 'a' * 40, 'family': 'semantic', 'provenance': 'semantic:x',
         'timestamp': '2026-08-18T20:00:00', 'patch_path': 'p/1.patch'},
    ])
    complete, interrupted = generate.completed_capsules(m)
    assert 'a' * 40 in complete
    assert 'a' * 40 not in interrupted
    assert 'semantic' in generate.clean_families(m)['a' * 40]


def test_a_still_limited_capsule_stays_incomplete(tmp_path):
    # The newest record IS the refusal: genuinely still interrupted.
    m = _manifest(tmp_path, [
        {'sha': 'b' * 40, 'family': 'semantic', 'provenance': 'semantic:x',
         'timestamp': '2026-08-18T14:00:00', 'patch_path': 'p/1.patch'},
        {'sha': 'b' * 40, 'family': 'semantic', 'provenance': 'semantic:x',
         'timestamp': '2026-08-18T20:00:00', 'raw_text': "You've hit your session limit"},
    ])
    complete, interrupted = generate.completed_capsules(m)
    assert 'b' * 40 not in complete
    assert 'b' * 40 in interrupted
