"""Response validation tests.

Every failing case below is one we have actually SEEN from Claude Code, not an
invented one. The CLI offers no structured-output flag, so conformance is a
measured rate and these are the measurements.
"""
import sys
from pathlib import Path

import pytest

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


def test_bare_json_object_no_fence():
    text = '{"spec": "bare json", "unclear": false}'
    assert vr.strip_fence(text) == text
    v = vr.validate(text, 'spec')
    assert v.ok and v.data['spec'] == 'bare json'


def test_fenced_json_with_json_language_tag():
    text = '```json' + NL + '{"spec": "fenced json", "unclear": false}' + NL + '```'
    v = vr.validate(text, 'spec')
    assert v.ok and v.data['spec'] == 'fenced json'


def test_fenced_json_preceded_by_prose():
    text = 'Here is the requested specification:' + NL + NL + '```json' + NL + '{"spec": "prose before fence", "unclear": false}' + NL + '```'
    v = vr.validate(text, 'spec')
    assert v.ok and v.data['spec'] == 'prose before fence'


def test_json_with_literal_backticks_in_string_value():
    payload = '{"full_file": "def foo():\\n    ```python\\n    pass\\n    ```", "approach": "app", "confidence": "high"}'
    assert '```' in payload
    extracted = vr.strip_fence(payload)
    parsed = vr.json.loads(extracted)
    assert parsed['full_file'] == "def foo():\n    ```python\n    pass\n    ```"
    v = vr.validate(payload, 'alternate')
    assert v.ok


def test_json_with_literal_backticks_in_string_value_and_fenced():
    payload = '{"full_file": "def foo():\\n    ```python\\n    pass\\n    ```", "approach": "app", "confidence": "high"}'
    text = '```json' + NL + payload + NL + '```'
    v = vr.validate(text, 'alternate')
    assert v.ok and v.data['full_file'] == "def foo():\n    ```python\n    pass\n    ```"


def test_trailing_prose_after_closing_fence():
    text = '```json' + NL + '{"spec": "content", "unclear": false}' + NL + '```' + NL + 'I hope this helps!'
    v = vr.validate(text, 'spec')
    assert v.ok and v.data['spec'] == 'content'


def test_text_with_no_brace_classified_unparseable():
    text = 'There is no JSON object in this response at all.'
    v = vr.validate(text, 'spec')
    assert not v.ok and v.reason == 'unparseable'


def test_genuinely_truncated_unterminated_json_unparseable():
    text = '```json' + NL + '{"spec": "truncated content", "unclear": fal'
    v = vr.validate(text, 'spec')
    assert not v.ok and v.reason == 'unparseable'


def test_spec_json_schema_is_the_approved_literal_schema():
    expected = {
        'type': 'object',
        'additionalProperties': False,
        'required': ['spec', 'unclear'],
        'properties': {
            'spec': {'type': 'string'},
            'unclear': {'type': 'boolean'},
        },
    }

    assert vr.JSON_SCHEMAS['spec'] == expected
    assert vr.json_schema_for('spec') == expected


def test_mutant_json_schema_is_the_approved_literal_schema():
    expected = {
        'type': 'object',
        'additionalProperties': False,
        'required': ['region', 'why_wrong', 'distinguishing_input', 'confidence'],
        'properties': {
            'region': {'type': 'string'},
            'why_wrong': {'type': 'string'},
            'distinguishing_input': {'type': 'string'},
            'confidence': {'type': 'string', 'enum': ['high', 'medium', 'low']},
        },
    }

    assert vr.JSON_SCHEMAS['mutant'] == expected
    assert vr.json_schema_for('mutant') == expected


def test_alternate_json_schema_is_the_approved_literal_schema():
    expected = {
        'type': 'object',
        'additionalProperties': False,
        'required': ['full_file', 'approach', 'confidence'],
        'properties': {
            'full_file': {'type': 'string'},
            'approach': {'type': 'string'},
            'confidence': {'type': 'string', 'enum': ['high', 'medium', 'low']},
        },
    }

    assert vr.JSON_SCHEMAS['alternate'] == expected
    assert vr.json_schema_for('alternate') == expected


def test_provider_family_mapping_is_explicit_and_unknown_names_fail_closed():
    assert vr.PROVIDER_FAMILY_TO_SCHEMA == {
        'spec': 'spec',
        'semantic': 'mutant',
        'alternate': 'alternate',
    }
    assert vr.json_schema_for('semantic') == vr.JSON_SCHEMAS['mutant']

    with pytest.raises(KeyError):
        vr.json_schema_for('semantic mutant')
    with pytest.raises(KeyError):
        vr.json_schema_for('unknown')


def test_json_schema_lookup_returns_an_independent_copy():
    first = vr.json_schema_for('spec')
    first['properties']['spec']['type'] = 'integer'

    second = vr.json_schema_for('spec')

    assert second['properties']['spec']['type'] == 'string'
    assert vr.JSON_SCHEMAS['spec']['properties']['spec']['type'] == 'string'
