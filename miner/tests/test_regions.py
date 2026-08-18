"""Region extraction tests.

Every case below is a shape MEASURED on the 30 pilot capsules, not an invented
one. Three of them encode defects found while building the module: the
outermost-node rule that returned 76% of the file, the span-sort that let one
class-level line drag in a 1,972-line class, and the boundary line that
belonged to no function.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import regions


SRC = '''\
import os

CONST = 1


def small():
    x = 1
    return x


class Big:
    attr = 5

    def method_a(self):
        a = 1
        return a

    def method_b(self):
        b = 2
        return b
'''


def test_change_in_a_function_yields_that_function_only():
    r = regions.enclosing_regions(SRC, [7])
    assert len(r) == 1
    assert (r[0].kind, r[0].name) == ('function', 'small')


def test_method_wins_over_the_class_that_contains_it():
    """The defect that returned 76% of the file: taking the outermost
    top-level node swallowed a whole class for a one-line method change."""
    r = regions.enclosing_regions(SRC, [15])
    assert len(r) == 1
    assert (r[0].kind, r[0].name) == ('function', 'method_a')
    assert 'Big' not in [x.name for x in r]


def test_a_class_level_line_does_not_drag_in_the_whole_class_for_method_lines():
    """Measured on 00b4b4fe9548: one stray class-scope line admitted the
    1,972-line GenerateJsonSchema class alongside the 29-line method that
    actually mattered. Functions must claim before classes."""
    # SRC lines: 12 is `attr = 5` (class scope), 15 is inside method_a.
    r = regions.enclosing_regions(SRC, [12, 15])
    names = {(x.kind, x.name) for x in r}
    assert ('function', 'method_a') in names, names
    # The class is admitted ONLY for the class-scope line, and the method is
    # kept separately -- the point is that the method is not swallowed.
    method = [x for x in r if x.name == 'method_a'][0]
    assert method.end - method.start < 10
    # every changed line must still be covered by something
    for ln in (12, 15):
        assert any(x.start <= ln <= x.end for x in r), (ln, names)


def test_a_redundant_container_is_dropped():
    """Measured on 12fde9c8b270: `attempt_rebuild` (50-54) came back alongside
    the `set_basemodel_mock_validator` (43-58) that defines it, and
    splice.splice_regions refuses overlapping spans -- so every multi-region
    capsule became unspliceable and its patch was discarded as `invalid`:
    our own context builder manufacturing a verdict about the generator.

    A container is dropped when it adds nothing: every changed line it holds
    is already held by a tighter region.
    """
    r = regions.enclosing_regions(SRC, [15])       # only a method line
    assert [(x.kind, x.name) for x in r] == [('function', 'method_a')]


def test_a_container_is_KEPT_when_it_alone_covers_a_line():
    """The opposite case, and the reason the drop is conditional. Line 12 is
    class-scope code that no method covers. Dropping `Big` would leave that
    changed line in no region at all -- and a line we never show the model is
    a line it cannot be asked about."""
    r = regions.enclosing_regions(SRC, [12, 15])
    kinds = {(x.kind, x.name) for x in r}
    assert ('class', 'Big') in kinds
    assert ('function', 'method_a') in kinds
    for ln in (12, 15):
        assert any(x.start <= ln <= x.end for x in r), ln


def test_boundary_line_just_past_a_function_is_claimed_by_it():
    """Measured on 00b4b4fe9548: literal_schema spans 726-754 and the fix
    touched 754 AND 755. Without slack, line 755 belonged to no function and
    the enclosing 1,972-line class was admitted for that single line."""
    r = regions.enclosing_regions(SRC, [8, 9])
    assert any(x.name == 'small' for x in r)
    assert not any(x.kind == 'class' for x in r)


def test_module_scope_change_falls_back_to_a_window():
    r = regions.enclosing_regions(SRC, [3])
    assert len(r) == 1
    assert r[0].kind == 'module'
    assert r[0].start >= 1


def test_unparseable_source_returns_empty_not_a_crash():
    """An empty result and a parse failure are different facts. The caller
    must book apparatus; this function must not raise."""
    assert regions.enclosing_regions('def broken(', [1]) == []


def test_no_changed_lines_yields_no_regions():
    assert regions.enclosing_regions(SRC, []) == []


def test_render_marks_changed_lines_and_numbers_them():
    r = regions.enclosing_regions(SRC, [7])
    out = regions.render_region(SRC, r, [7])
    assert 'function small' in out
    lines = [l for l in out.splitlines() if l.strip().startswith('7')]
    assert any('*' in l for l in lines), 'the changed line must be marked'


def test_render_is_not_diff_shaped():
    """Anything resembling diff syntax invites the model to answer in diff
    form, and every LLM family in this design returns whole text."""
    r = regions.enclosing_regions(SRC, [7])
    out = regions.render_region(SRC, r, [7])
    for line in out.splitlines():
        assert not line.startswith('+++'), line
        assert not line.startswith('@@'), line


def test_region_contains_is_the_drift_guard():
    r = regions.enclosing_regions(SRC, [7])
    assert regions.region_contains(r, 7)
    assert not regions.region_contains(r, 20)


def test_module_window_end_matches_line_count_with_trailing_newline():
    """A source ending in a trailing newline whose changed line is the LAST
    line must produce a region whose end == len(splitlines()), never one greater."""
    source_with_trailing_nl = "x = 1\ny = 2\nz = 3\n"
    r = regions.enclosing_regions(source_with_trailing_nl, [3])
    lines_count = len(source_with_trailing_nl.splitlines())
    assert r[0].end == lines_count
    assert r[0].end == 3
