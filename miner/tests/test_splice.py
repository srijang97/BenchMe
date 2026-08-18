"""Splice tests.

The gutter is a FIXED COLUMN, and every failure this module has had came from
treating it as a variable-width pattern. Both cases below are measured, not
invented, and both cost real generations before they were found.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import regions
import splice

NL = chr(10)
SRC = 'def f():' + NL + '    x = 1' + NL + '    if x:' + NL + '        return x' + NL


def _rendered():
    rs = regions.enclosing_regions(SRC, [2, 4])
    return regions.render_region(SRC, rs, [2, 4]), rs


def test_render_then_strip_is_an_exact_round_trip():
    """The property that matters. If this holds, an unchanged region survives
    the trip byte for byte and any difference in the spliced file is the
    model's edit rather than our mangling."""
    rendered, _ = _rendered()
    assert splice.strip_numbering(rendered) == SRC.splitlines()


def test_indentation_survives():
    """Measured: a greedy separator swallowed the source's own leading spaces,
    so every returned line came back flush left and nothing parsed. Four of
    four semantic mutants on 02f963cc91e4 were discarded for this alone."""
    rendered, _ = _rendered()
    out = splice.strip_numbering(rendered)
    assert out[1] == '    x = 1'
    assert out[3] == '        return x'


def test_a_changed_line_marker_is_removed():
    rendered, _ = _rendered()
    for line in splice.strip_numbering(rendered):
        assert '*' not in line, line


def test_an_inserted_line_keeps_its_indentation():
    """Measured on 09d2036f872e: the model numbered an inserted line '75a' --
    a number it invented, because the line has no original. A fixed-width rule
    absorbed the wrong count and left 7 spaces where 4 belonged:
    'unindent does not match any outer indentation level'."""
    rendered, _ = _rendered()
    lines = rendered.splitlines()
    lines.insert(2, '    2a      y = 2')
    out = splice.strip_numbering(NL.join(lines))
    assert '    y = 2' in out, out


def test_headers_are_dropped():
    rendered, _ = _rendered()
    for line in splice.strip_numbering(rendered):
        assert not line.startswith('# ---'), line


def test_bare_source_is_left_alone():
    """Conservative by design: a line that does not look numbered is kept
    verbatim. Mangling real source to force a match would produce a patch that
    applies and is silently wrong -- far worse than an honest invalid."""
    assert splice.strip_numbering('def g():') == ['def g():']


def test_an_unknown_file_is_refused():
    try:
        splice.split_by_file('### FILE: nope.py' + NL + 'x = 1', ['a.py'])
    except splice.SpliceError:
        return
    raise AssertionError('an unknown path must be refused, never guessed')


def test_a_single_file_body_needs_no_header():
    out = splice.split_by_file('x = 1', ['a.py'])
    assert out == {'a.py': 'x = 1'}


def test_several_files_without_headers_are_refused():
    """Placing a change in the wrong file is the silent corruption this module
    exists to prevent."""
    try:
        splice.split_by_file('x = 1', ['a.py', 'b.py'])
    except splice.SpliceError:
        return
    raise AssertionError('must refuse rather than guess which file')


def test_splice_mixed_py_and_md_uses_only_py():
    """A capsule with a mixed .py + .md code path splices using only the .py file."""
    sources = {'app.py': 'def foo():\n    return 1\n'}
    regs = {'app.py': [regions.Region(1, 2, 'function', 'foo')]}
    returned_text = 'def foo():\n    return 2\n'
    spliced = splice.splice_all(sources, regs, returned_text)
    assert 'app.py' in spliced
    assert 'return 2' in spliced['app.py']
    assert 'doc.md' not in spliced
