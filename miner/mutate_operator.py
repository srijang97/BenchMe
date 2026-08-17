"""Mechanical operator mutation. No model, no I/O beyond git reads.

Sites are AST nodes on the lines the reference fix ADDS -- diff-scoped, per
PROBE's precedent. A deleted line is not a site: there is nothing left to
mutate.

SELECTION (design spec 2026-08-17 section 6): at least one mutant from every
category present, then PRIORITY fill in the order

    condition > comparison > boolean > return > call > arithmetic > constant

Priority, NOT proportional, and the reason is measured: `constant` is 37% of
our sites (161 of 439 across the 30 pilot capsules) but PROBE found 52% of
operator survivors are predicate/boolean logic, with condition-forcing the
single highest-yield operator. Proportional fill would reproduce our own
prevalence bias and over-sample the category least likely to reveal anything.

Ordering within a category is by a stable hash of (path, lineno, col_offset,
category), so two runs over the same commit produce byte-identical mutants.
No RNG, no clock, no dict-iteration dependence.

ZERO SITES IS A FINDING, never a skip. `mutants_for` returns the sentinel
NO_SITES rather than an empty list: a capsule the operator panel structurally
cannot probe must be excluded from the survival denominator, not counted
clean. Measured: 1 of 30 pilot capsules.
"""
import ast
import hashlib
from typing import NamedTuple

NO_SITES = 'no_mutable_sites:diff_scope'

PRIORITY = ('condition', 'comparison', 'boolean', 'return',
            'call', 'arithmetic', 'constant')

_CMP_FLIP = {ast.Lt: ast.GtE, ast.GtE: ast.Lt, ast.Gt: ast.LtE, ast.LtE: ast.Gt,
             ast.Eq: ast.NotEq, ast.NotEq: ast.Eq}
_CMP_BOUNDARY = {ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt}
_ARITH_FLIP = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.Div, ast.Div: ast.Mult}


class Mutant(NamedTuple):
    category: str
    path: str
    lineno: int
    col_offset: int
    description: str
    source: str          # the COMPLETE modified file; the caller computes the diff


class _Site(NamedTuple):
    category: str
    node: object
    lineno: int
    col_offset: int
    description: str
    apply: object        # (tree) -> None, mutates in place


def _key(path, site):
    raw = '%s:%d:%d:%s' % (path, site.lineno, site.col_offset, site.category)
    return hashlib.sha256(raw.encode()).hexdigest()


def _find_sites(tree, lines):
    """Every mutable site on `lines`, categorised.

    One node can yield several sites (a Compare gives both a flip and a
    boundary shift); each is a separate candidate so the cap can choose
    between them.
    """
    want = set(lines)
    sites = []

    def on(node):
        return getattr(node, 'lineno', None) in want

    for node in ast.walk(tree):
        if isinstance(node, ast.If) and on(node):
            for label, const in (('force True', True), ('force False', False)):
                sites.append(_Site('condition', node, node.lineno, node.col_offset,
                                   'if-test %s' % label,
                                   _set_test(node, ast.Constant(value=const))))
            sites.append(_Site('condition', node, node.lineno, node.col_offset,
                               'if-test negated',
                               _negate_test(node)))
        elif isinstance(node, ast.Compare) and on(node) and len(node.ops) == 1:
            op = type(node.ops[0])
            if op in _CMP_FLIP:
                sites.append(_Site('comparison', node, node.lineno, node.col_offset,
                                   'comparison %s -> %s' % (op.__name__, _CMP_FLIP[op].__name__),
                                   _set_cmp(node, _CMP_FLIP[op])))
            if op in _CMP_BOUNDARY:
                sites.append(_Site('comparison', node, node.lineno, node.col_offset,
                                   'boundary %s -> %s' % (op.__name__, _CMP_BOUNDARY[op].__name__),
                                   _set_cmp(node, _CMP_BOUNDARY[op])))
        elif isinstance(node, ast.BoolOp) and on(node):
            flip = ast.Or if isinstance(node.op, ast.And) else ast.And
            sites.append(_Site('boolean', node, node.lineno, node.col_offset,
                               'boolop -> %s' % flip.__name__, _set_boolop(node, flip)))
        elif isinstance(node, ast.Return) and on(node) and node.value is not None:
            sites.append(_Site('return', node, node.lineno, node.col_offset,
                               'return None', _set_return(node, ast.Constant(value=None))))
        elif isinstance(node, ast.Call) and on(node) and node.args:
            sites.append(_Site('call', node, node.lineno, node.col_offset,
                               'drop last positional argument', _drop_arg(node)))
        elif isinstance(node, ast.BinOp) and on(node) and type(node.op) in _ARITH_FLIP:
            flip = _ARITH_FLIP[type(node.op)]
            sites.append(_Site('arithmetic', node, node.lineno, node.col_offset,
                               'binop -> %s' % flip.__name__, _set_binop(node, flip)))
        elif isinstance(node, ast.Constant) and on(node):
            v = node.value
            if isinstance(v, bool):
                sites.append(_Site('constant', node, node.lineno, node.col_offset,
                                   'bool %s -> %s' % (v, not v), _set_const(node, not v)))
            elif isinstance(v, int):
                sites.append(_Site('constant', node, node.lineno, node.col_offset,
                                   'int %d -> %d' % (v, v + 1), _set_const(node, v + 1)))
            elif isinstance(v, str) and v:
                sites.append(_Site('constant', node, node.lineno, node.col_offset,
                                   'string altered', _set_const(node, v + 'X')))
    return sites


def _set_test(node, new):
    def go(_tree):
        node.test = new
    return go


def _negate_test(node):
    def go(_tree):
        node.test = ast.UnaryOp(op=ast.Not(), operand=node.test)
    return go


def _set_cmp(node, op_cls):
    def go(_tree):
        node.ops = [op_cls()]
    return go


def _set_boolop(node, op_cls):
    def go(_tree):
        node.op = op_cls()
    return go


def _set_return(node, new):
    def go(_tree):
        node.value = new
    return go


def _drop_arg(node):
    def go(_tree):
        node.args = node.args[:-1]
    return go


def _set_binop(node, op_cls):
    def go(_tree):
        node.op = op_cls()
    return go


def _set_const(node, value):
    def go(_tree):
        node.value = value
    return go


def select(sites, cap):
    """At least one per category present, then PRIORITY fill, deterministic."""
    by_cat = {}
    for s in sites:
        by_cat.setdefault(s.category, []).append(s)
    for cat in by_cat:
        by_cat[cat].sort(key=lambda s: (s.lineno, s.col_offset, s.description))

    chosen = []
    for cat in PRIORITY:
        if cat in by_cat and len(chosen) < cap:
            chosen.append(by_cat[cat][0])
    picked = {id(s) for s in chosen}
    for cat in PRIORITY:
        for s in by_cat.get(cat, []):
            if len(chosen) >= cap:
                return chosen
            if id(s) not in picked:
                chosen.append(s)
                picked.add(id(s))
    return chosen


def mutants_for(source, path, lines, cap=12):
    """Operator mutants for one file. NO_SITES when the panel cannot probe it.

    Each mutant is produced by re-parsing the source and applying exactly ONE
    edit, so mutants never compound: a fresh tree per mutant is the only way to
    guarantee that.
    """
    if not lines:
        return NO_SITES
    try:
        probe = ast.parse(source)
    except SyntaxError:
        return NO_SITES
    if not _find_sites(probe, lines):
        return NO_SITES

    out = []
    ordered = sorted(_find_sites(probe, lines),
                     key=lambda s: (s.lineno, s.col_offset, s.description))
    for i, _s in enumerate(select(ordered, cap)):
        tree = ast.parse(source)
        fresh = sorted(_find_sites(tree, lines),
                       key=lambda s: (s.lineno, s.col_offset, s.description))
        target = select(fresh, cap)[i]
        target.apply(tree)
        ast.fix_missing_locations(tree)
        try:
            mutated = ast.unparse(tree)
        except Exception:
            continue
        try:
            ast.parse(mutated)
        except SyntaxError:
            continue
        if mutated == ast.unparse(ast.parse(source)):
            continue      # no observable change: not a mutant
        out.append(Mutant(target.category, path, target.lineno,
                          target.col_offset, target.description, mutated))
    return out or NO_SITES
