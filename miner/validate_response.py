"""Response validation for LLM generations.

The Claude Code CLI has no structured-output flag: constrained decoding and
typed tool signatures live in the API, not the CLI. We chose the CLI
deliberately -- it is subscription-backed and lets us PROVE the model had no
tools, which the council's information policy depends on -- and structured
output was the price.

So format compliance is a MEASURED RATE, not a guarantee, and this module
exists to make the measurement honest. It classifies every failure rather
than collapsing them into one `invalid`:

    unparseable   the text is not JSON at all
    missing_key   parsed, but a required field is absent
    wrong_type    a field is present with the wrong type
    empty_field   a required string field is blank
    bad_enum      confidence is not high/medium/low

Four different problems with four different fixes. Reporting them as one
number would hide which one we actually have.

The risk this guards is not random noise but CORRELATED failure: if harder
capsules malform more often, we lose exactly the probes most likely to expose
a weak oracle, and the corpus looks stronger than it is. Prediction G5 (the
invalid rate stays under 15% per family) is only checkable because every
rejection is recorded with its reason and its capsule.
"""
import copy
import json
from typing import NamedTuple

CONFIDENCE = ('high', 'medium', 'low')

SCHEMAS = {
    'spec': {'spec': str, 'unclear': bool},
    'mutant': {'region': str, 'why_wrong': str,
               'distinguishing_input': str, 'confidence': str},
    'alternate': {'full_file': str, 'approach': str, 'confidence': str},
}

JSON_SCHEMAS = {
    'spec': {
        'type': 'object',
        'additionalProperties': False,
        'required': ['spec', 'unclear'],
        'properties': {
            'spec': {'type': 'string'},
            'unclear': {'type': 'boolean'},
        },
    },
    'mutant': {
        'type': 'object',
        'additionalProperties': False,
        'required': ['region', 'why_wrong', 'distinguishing_input', 'confidence'],
        'properties': {
            'region': {'type': 'string'},
            'why_wrong': {'type': 'string'},
            'distinguishing_input': {'type': 'string'},
            'confidence': {'type': 'string', 'enum': ['high', 'medium', 'low']},
        },
    },
    'alternate': {
        'type': 'object',
        'additionalProperties': False,
        'required': ['full_file', 'approach', 'confidence'],
        'properties': {
            'full_file': {'type': 'string'},
            'approach': {'type': 'string'},
            'confidence': {'type': 'string', 'enum': ['high', 'medium', 'low']},
        },
    },
}

PROVIDER_FAMILY_TO_SCHEMA = {
    'spec': 'spec',
    'semantic': 'mutant',
    'alternate': 'alternate',
}


def json_schema_for(kind):
    if not isinstance(kind, str):
        raise KeyError(kind)
    schema_name = PROVIDER_FAMILY_TO_SCHEMA.get(kind, kind)
    if schema_name not in JSON_SCHEMAS:
        raise KeyError(kind)
    return copy.deepcopy(JSON_SCHEMAS[schema_name])

# Fields that may be blank without the response being useless. `spec` is not
# among them: an empty spec would silently produce an alternate written from
# no requirement at all.
OPTIONAL_EMPTY = {'approach'}


class Validation(NamedTuple):
    ok: bool
    reason: str        # None when ok
    detail: str        # None when ok
    data: dict         # None when not ok


def strip_fence(text):
    """Remove a markdown fence if the model added one.

    Uses json.JSONDecoder().raw_decode from '{' positions, which is brace-balanced
    and quote-aware so triple backticks inside payload string values do not break
    extraction.
    """
    t = (text or '').strip()
    if not t:
        return t
    decoder = json.JSONDecoder()
    pos = 0
    while True:
        idx = t.find('{', pos)
        if idx == -1:
            break
        try:
            _, end = decoder.raw_decode(t, idx)
            return t[idx:end]
        except (json.JSONDecodeError, ValueError):
            pos = idx + 1
    return t


def validate(text, kind):
    """Validate one response against its schema. Never raises.

    A rejection is the GENERATOR's failure (`invalid`), never the oracle's and
    never apparatus -- the harness worked, the model's output did not conform.
    The raw text is preserved by the caller for inspection either way: these
    are the records we will read by hand later.
    """
    schema = SCHEMAS.get(kind)
    if schema is None:
        return Validation(False, 'unknown_kind', kind, None)
    body = strip_fence(text)
    if not body:
        return Validation(False, 'unparseable', 'empty response', None)
    try:
        data = json.loads(body)
    except (json.JSONDecodeError, ValueError) as exc:
        return Validation(False, 'unparseable', str(exc)[:200], None)
    if not isinstance(data, dict):
        return Validation(False, 'wrong_type',
                          'top level is %s, not an object' % type(data).__name__, None)
    for key, want in schema.items():
        if key not in data:
            return Validation(False, 'missing_key', key, None)
        val = data[key]
        if want is bool:
            if not isinstance(val, bool):
                return Validation(False, 'wrong_type',
                                  '%s is %s, want bool' % (key, type(val).__name__), None)
            continue
        if not isinstance(val, str):
            return Validation(False, 'wrong_type',
                              '%s is %s, want str' % (key, type(val).__name__), None)
        if not val.strip() and key not in OPTIONAL_EMPTY:
            return Validation(False, 'empty_field', key, None)
    conf = data.get('confidence')
    if conf is not None and conf.strip().lower() not in CONFIDENCE:
        return Validation(False, 'bad_enum', 'confidence=%r' % conf, None)
    return Validation(True, None, None, data)
