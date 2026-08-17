"""Response validation tests.

Every failing case below is one we have actually SEEN from Claude Code, not an
invented one. The CLI offers no structured-output flag, so conformance is a
measured rate and these are the measurements.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import validate_response as vr

NL = chr(10)


def test_the_bolded_filename_failure_is_unparseable():
    """Measured: an alternate call returned exactly this and nothing else -
    Claude Code's agent framing leaking into a document task."""
    v = vr.validate('**pydantic/_internal/_std_types_schema.py**', 'alternate')
    assert not v.ok and v.reason == 'unparseable'


def test_the_tool_narration_failure_is_unparseable():
    v = vr.validate('I will make the targeted fix. **Tool: edit**', 'alternate')
    assert not v.ok and v.reason == 'unparseable'


def test_a_markdown_fence_is_recovered():
    body = '```json' + NL + '{"spec": "does a thing", "unclear": false}' + NL + '```'
    v = vr.validate(body, 'spec')
    assert v.ok, (v.reason, v.detail)
    assert v.data['spec'] == 'does a thing'


def test_a_json_prefix_before_the_fence_is_recovered():
    """Measured: one run prefixed '**JSON:**' before the fence. Milder form of
    the same narration reflex, and recoverable."""
    body = '**JSON:**' + NL + '```json' + NL + '{"spec": "x", "unclear": false}' + NL + '```'
    assert vr.validate(body, 'spec').ok


def test_missing_key_names_the_key():
    v = vr.validate('{"region": "c", "why_wrong": "w"}', 'mutant')
    assert not v.ok and v.reason == 'missing_key'
    assert v.detail in ('distinguishing_input', 'confidence')


def test_wrong_type_is_distinguished_from_missing():
    v = vr.validate('{"spec": "x", "unclear": "no"}', 'spec')
    assert not v.ok and v.reason == 'wrong_type'


def test_an_empty_required_field_is_rejected():
    """An empty spec would silently produce an alternate written from no
    requirement at all - the worst possible failure, because it would look
    like a too-strict oracle."""
    v = vr.validate('{"spec": "   ", "unclear": false}', 'spec')
    assert not v.ok and v.reason == 'empty_field' and v.detail == 'spec'


def test_a_blank_approach_is_tolerated():
    """`approach` is commentary, not evidence: blank is survivable where a
    blank spec is not."""
    v = vr.validate('{"full_file": "x", "approach": "", "confidence": "high"}', 'alternate')
    assert v.ok


def test_confidence_must_be_one_of_three():
    v = vr.validate('{"full_file": "x", "approach": "y", "confidence": "very high"}', 'alternate')
    assert not v.ok and v.reason == 'bad_enum'


def test_a_clean_response_passes_and_returns_data():
    v = vr.validate('{"full_file": "code", "approach": "a", "confidence": "high"}', 'alternate')
    assert v.ok and v.data['full_file'] == 'code' and v.reason is None


def test_a_json_array_is_wrong_type_not_unparseable():
    """Valid JSON, wrong shape. Reported distinctly so the fix is obvious."""
    v = vr.validate('[1, 2, 3]', 'spec')
    assert not v.ok and v.reason == 'wrong_type'


def test_validate_never_raises():
    """A rejection is the generator's failure and must never become an
    exception in the driver: that would look like apparatus."""
    for bad in ('', '   ', '{', 'null', '"a string"', '```', None):
        v = vr.validate(bad, 'spec')
        assert not v.ok
