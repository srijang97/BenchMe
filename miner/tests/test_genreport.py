"""Three rates, three questions, three denominators.

An earlier version printed the patch YIELD under the name "conformance". They
are not the same question, and on the real corpus they differ sharply: every
one of the 113 calls that ran parsed and matched its schema (conformance
100%), while only 82 became patches (yield 73%). Reporting one number as the
other hid the fact that the generator's FORMAT was never the problem -- the
losses were downstream gates, and half of those were our own harness defects.

This codebase has already carried two conflicting meanings of "adjudicated".
These tests exist so it does not also carry three meanings of "conformance".
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import genreport


def _row(family, reason=None, patch_path=None):
    return {'sha': 'a' * 40, 'family': family,
            'validation_reason': reason, 'patch_path': patch_path,
            'cost_usd': 0.0}


def _render(rows):
    with tempfile.TemporaryDirectory() as directory:
        report_root = Path(directory)
        for row in rows:
            patch_path = row.get('patch_path')
            if isinstance(patch_path, str) and patch_path:
                path = report_root / patch_path
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('diff --git a/foo.py b/foo.py\n', encoding='utf-8')
        out = genreport.render(rows, report_root=report_root)
    return out if isinstance(out, str) else '\n'.join(out)


def test_downstream_gate_is_conformant_but_not_yield():
    """A response that parsed and matched its schema but failed splice, syntax
    or drift IS format-conformant. It just did not become a patch."""
    rows = [_row('semantic', None, 'p/1.patch'),
            _row('semantic', 'syntax_error'),
            _row('semantic', 'drift_guard'),
            _row('semantic', 'splice_error')]
    text = _render(rows)
    assert 'Format conformance: 4 of 4 (100%)' in text
    # as-measured charges every gate; generator-attributable forgives only the
    # splice_error, which was measured to be ours
    assert 'as measured, warts included): 1 of 4 (25%)' in text
    assert 'generator-attributable): 2 of 4 (50%)' in text


def test_format_failure_is_not_conformant():
    """The validate_response vocabulary is the only thing that breaks
    conformance."""
    for reason in ('unparseable', 'missing_key', 'wrong_type',
                   'empty_field', 'bad_enum'):
        rows = [_row('semantic', None, 'p/1.patch'), _row('semantic', reason)]
        text = _render(rows)
        assert 'Format conformance: 1 of 2 (50%)' in text, reason


def test_apparatus_leaves_every_denominator():
    """Our failure is never counted against the model, in any of the three."""
    rows = [_row('semantic', None, 'p/1.patch'),
            _row('semantic', 'apparatus'),
            _row('semantic', 'apparatus')]
    text = _render(rows)
    assert 'Format conformance: 1 of 1 (100%)' in text
    assert 'as measured, warts included): 1 of 1 (100%)' in text
    assert 'generator-attributable): 1 of 1 (100%)' in text


def test_harness_owned_gate_excluded_from_generator_rejection():
    """splice_error was measured to be ours. It must not be charged to the
    generator's yield -- but it must still count against the as-measured
    yield, because no patch was produced on the day."""
    rows = [_row('semantic', None, 'p/1.patch'),
            _row('semantic', 'splice_error'),
            _row('semantic', 'syntax_error')]
    text = _render(rows)
    assert 'as measured, warts included): 1 of 3 (33%)' in text
    assert 'generator-attributable): 2 of 3 (67%)' in text
    assert 'Generator-attributable rejection: 1 of 3 (33%)' in text


def test_every_rate_names_its_denominator():
    """A rate without a named denominator is how this project got two
    meanings of "adjudicated"."""
    text = _render([_row('semantic', None, 'p/1.patch')])
    for label in ('Format conformance',
                  'Patch yield (generator-attributable)',
                  'Patch yield (as measured, warts included)',
                  'Generator-attributable rejection'):
        assert label in text
    assert 'denominator is LLM calls that actually ran' in text
    assert text.count('same denominator') == 3


def test_generator_yield_never_below_as_measured_yield():
    """Forgiving OUR defects can only move the generator's yield up. If this
    ever inverts, the two rates have been wired to the wrong gates."""
    rows = [_row('semantic', None, 'p/1.patch'),
            _row('semantic', 'splice_error'),
            _row('semantic', 'syntax_error'),
            _row('alternate', None, 'p/2.patch')]
    text = _render(rows)
    assert 'as measured, warts included): 2 of 4 (50%)' in text
    assert 'generator-attributable): 3 of 4 (75%)' in text


def test_optional_manifest_path_is_used_by_cli(tmp_path, capsys):
    path = tmp_path / 'manifest.jsonl'
    path.write_text(json.dumps(_row('semantic', None, 'p/1.patch')) + '\n', encoding='utf-8')

    genreport.main([str(path)])

    assert 'manifest records: 1' in capsys.readouterr().out


def test_no_argument_cli_output_remains_byte_identical_under_fixture(tmp_path, monkeypatch, capsys):
    path = tmp_path / 'manifest.jsonl'
    rows = [_row('semantic', None, 'p/1.patch'), _row('semantic', 'syntax_error')]
    path.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
    monkeypatch.setattr(genreport, 'MANIFEST', path)
    expected = genreport.render(
        rows, report_root=Path(genreport.__file__).resolve().parents[1]
    ) + '\n'

    genreport.main([])

    assert capsys.readouterr().out == expected


def test_operator_family_is_not_an_llm_call():
    """Operator mutants are mechanical. They have no LLM call and must not
    inflate any LLM denominator."""
    rows = [_row('operator', None, 'p/op.patch'),
            _row('semantic', None, 'p/1.patch')]
    text = _render(rows)
    assert 'Format conformance: 1 of 1 (100%)' in text


def test_historical_empty_patch_is_no_change_and_not_usable(tmp_path):
    empty_path = tmp_path / 'empty.patch'
    nonempty_path = tmp_path / 'nonempty.patch'
    empty_path.write_bytes(b'')
    nonempty_path.write_text('diff --git a/foo.py b/foo.py\n', encoding='utf-8')
    rows = [
        _row('semantic', None, 'empty.patch'),
        _row('semantic', None, 'nonempty.patch'),
    ]

    assert genreport._effective_patch_status(rows[0], tmp_path) == ('no_change', False)
    assert genreport._effective_patch_status(rows[1], tmp_path) == (None, True)
    text = genreport.render(rows, report_root=tmp_path)

    assert 'Patch yield (as measured, warts included): 1 of 2 (50%)' in text
    assert 'no_change' in text
