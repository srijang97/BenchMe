"""Operator mutation tests.

The selection rules here are not stylistic: `constant` is 37% of our measured
sites (161 of 439 across the 30 pilot capsules) while PROBE found 52% of
operator survivors are predicate/boolean logic. Proportional fill would
over-sample the least informative category, so PRIORITY fill is pinned by
test rather than left to convention.
"""
import ast
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import mutate_operator as mo

SRC = '''def f(a, b):
    if a > 5 and b:
        return len(a, b)
    x = 1 + 2
    return False
'''
LINES = [2, 3, 4, 5]


def test_every_category_present_is_represented():
    ms = mo.mutants_for(SRC, 't.py', LINES, cap=12)
    cats = {m.category for m in ms}
    assert cats == {'condition', 'comparison', 'boolean', 'return',
                    'call', 'arithmetic', 'constant'}


def test_priority_order_when_the_cap_binds():
    """With cap=3 the three highest-priority categories must win. Under
    proportional fill `constant` would appear here, and that is the bias this
    ordering exists to prevent."""
    ms = mo.mutants_for(SRC, 't.py', LINES, cap=3)
    assert [m.category for m in ms] == ['condition', 'comparison', 'boolean']


def test_cap_is_respected():
    for cap in (1, 3, 5, 12):
        assert len(mo.mutants_for(SRC, 't.py', LINES, cap=cap)) == cap


def test_deterministic_across_runs():
    a = mo.mutants_for(SRC, 't.py', LINES, cap=12)
    b = mo.mutants_for(SRC, 't.py', LINES, cap=12)
    assert [(m.category, m.lineno, m.description, m.source) for m in a] == \
           [(m.category, m.lineno, m.description, m.source) for m in b]


def test_every_mutant_is_valid_python():
    for m in mo.mutants_for(SRC, 't.py', LINES, cap=12):
        ast.parse(m.source)


def test_each_mutant_changes_exactly_one_thing():
    """Mutants must never compound. A fresh tree per mutant is the only way to
    guarantee it, and this pins that behaviour."""
    base = ast.unparse(ast.parse(SRC))
    for m in mo.mutants_for(SRC, 't.py', LINES, cap=12):
        diff = [i for i, (x, y) in enumerate(
            zip(base.splitlines(), m.source.splitlines())) if x != y]
        assert len(diff) <= 2, (m.description, diff)


def test_no_mutant_is_identical_to_the_original():
    base = ast.unparse(ast.parse(SRC))
    for m in mo.mutants_for(SRC, 't.py', LINES, cap=12):
        assert m.source != base, m.description


def test_zero_sites_returns_the_sentinel_not_an_empty_list():
    """A capsule the operator panel structurally cannot probe must be excluded
    from the survival denominator, never counted clean. An empty list would
    read as 'nothing survived'."""
    assert mo.mutants_for('x = 1', 't.py', [99]) == mo.NO_SITES
    assert mo.mutants_for(SRC, 't.py', []) == mo.NO_SITES


def test_unparseable_source_returns_the_sentinel_not_a_crash():
    assert mo.mutants_for('def broken(', 't.py', [1]) == mo.NO_SITES


def test_only_lines_the_fix_touched_are_mutated():
    """Diff scope. A site on an untouched line is not a site."""
    ms = mo.mutants_for(SRC, 't.py', [4], cap=12)
    assert all(m.lineno == 4 for m in ms), [(m.lineno, m.description) for m in ms]


def test_condition_forcing_is_available_it_is_the_highest_yield_operator():
    ms = mo.mutants_for(SRC, 't.py', LINES, cap=12)
    descs = {m.description for m in ms if m.category == 'condition'}
    assert any('force True' in d for d in descs)
    assert any('force False' in d for d in descs)
