"""Region extraction: which lines a reference fix touches, and the smallest
complete code units that contain them.

Shared by three consumers, which is why it is its own module: operator mutant
site selection (mutate_operator), the semantic-mutant prompt, and the
behavioural-spec prompt. All three must agree on what 'the region' means or
the context policy in the design spec section 4.0 is unenforceable.

Definitions are the spec's, transcribed:

  changed lines      the lines the reference diff TOUCHES in that file. For
                     mutation we care about ADDED lines specifically -- a
                     deleted line has nothing left to mutate.
  enclosing regions  the smallest set of complete top-level def/class bodies
                     (by AST) containing every changed line. TOP-LEVEL is
                     deliberate: a nested helper's body is rarely enough
                     context to understand why the fix is correct.
  module scope       a change outside any def/class falls back to the changed
                     lines plus MODULE_CONTEXT_LINES either side.
"""
import ast
import subprocess
from typing import NamedTuple

MODULE_CONTEXT_LINES = 20


class Region(NamedTuple):
    start: int          # 1-based, inclusive
    end: int            # 1-based, inclusive
    kind: str           # 'function' | 'class' | 'module'
    name: str           # the def/class name, or '<module>'


def changed_lines(repo, parent, sha, path, added_only=True):
    """Line numbers this commit touches in `path`, in the AFTER state.

    `added_only` because a mutation site must still exist to be mutated: a
    deleted line is not a site. The spec's operator scope is 'the lines the
    real fix ADDS'.
    """
    out = subprocess.run(
        ['git', '-C', str(repo), 'diff', '--unified=0', parent, sha, '--', path],
        capture_output=True, text=True, errors='replace').stdout
    lines = set()
    cur = None
    for raw in out.splitlines():
        if raw.startswith('@@'):
            # @@ -a,b +c,d @@ -- take c, the after-side start
            try:
                cur = int(raw.split('+')[1].split(',')[0].split()[0])
            except (IndexError, ValueError):
                cur = None
        elif cur is None:
            continue
        elif raw.startswith('+') and not raw.startswith('+++'):
            lines.add(cur)
            cur += 1
        elif raw.startswith(' '):
            cur += 1
        elif raw.startswith('-') and not added_only:
            lines.add(cur)
    return sorted(lines)


BOUNDARY_SLACK = 3


def enclosing_regions(source, lines):
    """Smallest set of complete code units covering `lines`.

    Three rules, each forced by measurement on the 30 pilot capsules:

    1. INNERMOST function wins, not the outermost top-level node. Taking the
       outermost returned 76% of the whole file and, for nine capsules, a
       'region' LARGER than the file: pydantic keeps most logic in methods of
       very large classes, so the outermost rule isolated nothing.

    2. FUNCTIONS CLAIM BEFORE CLASSES. Sorting by span alone still pulled in
       whole classes whenever one changed line sat in class-level code.

    3. BOUNDARY SLACK. A diff frequently adds a line immediately after the
       function it belongs to -- an appended return, a new branch at the end.
       Measured on 00b4b4fe9548: `literal_schema` spans 726-754 and the fix
       touches 754 AND 755. Line 755 belonged to no function, so the
       1,972-line `GenerateJsonSchema` class was admitted for a single line,
       and the 29-line method that mattered was drowned in it. A line within
       BOUNDARY_SLACK of a function's end is treated as part of that function.

    A method body is what a human reads to review a diff. The class is the
    fallback for genuine class-level code (a field default, a decorator, a
    class attribute), and the module window is the fallback for the rest.

    Returns [] when `source` will not parse -- the caller must treat that as
    apparatus and say so, never as 'no regions found'. An empty result and a
    parse failure are different facts, and collapsing them would let a broken
    file read as a capsule with nothing to mutate.
    """
    if not lines:
        return []
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    wanted = set(lines)

    funcs, classes = [], []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start = min([node.lineno] + [d.lineno for d in node.decorator_list])
            entry = (node, start, node.end_lineno)
            (classes if isinstance(node, ast.ClassDef) else funcs).append(entry)
    funcs.sort(key=lambda t: (t[2] - t[1], t[1]))
    classes.sort(key=lambda t: (t[2] - t[1], t[1]))

    regions = []
    covered = set()
    # Pass 1: functions, exact span. Pass 2: functions again with boundary
    # slack. Pass 3: classes, for genuine class-level lines only.
    for slack in (0, BOUNDARY_SLACK):
        for node, start, end in funcs:
            hit = {ln for ln in wanted - covered if start <= ln <= end + slack}
            if not hit:
                continue
            already = [r for r in regions if r.start == start and r.end == end]
            if not already:
                regions.append(Region(start, end, 'function', node.name))
            covered |= hit
        if covered >= wanted:
            break
    if covered < wanted:
        for node, start, end in classes:
            hit = {ln for ln in wanted - covered if start <= ln <= end}
            if not hit:
                continue
            regions.append(Region(start, end, 'class', node.name))
            covered |= hit
            if covered >= wanted:
                break

    loose = sorted(wanted - covered)
    if loose:
        total = source.count(chr(10)) + 1
        lo = max(1, loose[0] - MODULE_CONTEXT_LINES)
        hi = min(total, loose[-1] + MODULE_CONTEXT_LINES)
        regions.append(Region(lo, hi, 'module', '<module>'))
    return _drop_nested(sorted(regions), wanted)


def _drop_nested(regions, wanted):
    """Remove any region wholly contained in another.

    A nested inner function is claimed by its own span AND sits inside its
    parent's, so both can be admitted -- measured on 12fde9c8b270, where
    `attempt_rebuild` (50-54) came back alongside the
    `set_basemodel_mock_validator` (43-58) that defines it.

    That is fatal downstream, not merely untidy. splice.splice_regions edits
    bottom-up and refuses overlapping spans, so an inner region nested in an
    outer one made every multi-region capsule unspliceable and the patch was
    discarded as `invalid` -- our own context builder producing a verdict
    about the generator. The outer region already contains the inner one's
    text, so nothing is lost by dropping it.

    COVERAGE IS PRESERVED, and that guard is not optional. A first version
    dropped the inner region unconditionally and left changed lines covered by
    NOTHING: the outer class was itself dropped as 'nested' in a later pass,
    and a line the fix touched then appeared in no region at all. A region is
    removed only when every changed line it holds is still covered by a region
    that survives.
    """
    # Drop the LARGER of any nested pair, never the smaller: the whole point
    # of region extraction is to hand the model the tightest unit that still
    # explains the change. Discarding the inner one would reinstate exactly
    # the defect this module was built to remove -- a 29-line method thrown
    # away in favour of the 1,972-line class that happens to contain it.
    #
    # A container is removed only when every changed line it holds is also
    # held by something that survives. A class whose changed lines include
    # class-scope code no method covers is therefore KEPT, because dropping it
    # would leave those lines in no region at all.
    keep = sorted(regions, key=lambda r: (r.end - r.start, r.start))
    changed = True
    while changed:
        changed = False
        for r in list(keep):
            others = [o for o in keep if o is not r]
            contains = any(r.start <= o.start and o.end <= r.end for o in others)
            if not contains:
                continue
            mine = {ln for ln in wanted if r.start <= ln <= r.end}
            still = {ln for ln in mine
                     if any(o.start <= ln <= o.end for o in others)}
            if mine == still:
                keep.remove(r)
                changed = True
                break

    # Whatever survives must not OVERLAP, or splice.splice_regions refuses the
    # whole capsule. Measured on 12fde9c8b270: `attempt_rebuild` (50-54) sits
    # inside `set_basemodel_mock_validator` (43-58) and BOTH hold changed lines
    # the other does not, so neither is redundant and the loop above keeps
    # both -- correct by that rule, and fatal downstream.
    #
    # Resolved in favour of the CONTAINER, which is the only choice that loses
    # nothing: the outer span already contains the inner one's text, so the
    # model still sees every changed line. Dropping the outer instead would
    # hide the class-scope lines it alone covers.
    return _merge_overlaps(sorted(keep))


def _merge_overlaps(regions):
    """Collapse overlapping spans into their outermost container.

    splice.splice_regions edits bottom-up and refuses overlaps, because two
    edits claiming the same lines cannot be reconciled without guessing which
    wins -- and a patch that applies to the wrong place is far worse than an
    honest refusal. Guaranteeing disjoint spans HERE means that refusal never
    fires for a reason of our own making.

    A CLASS never absorbs a function, however. That trade was measured and it
    is the wrong one: on 00b4b4fe9548 it would hand back the 1,972-line
    `GenerateJsonSchema` in place of the 29-line `literal_schema` that
    actually changed, which is the defect this whole module exists to remove.
    Where a class overlaps a function, the class is TRIMMED to the lines
    before that function instead -- the class-scope lines it alone covers stay
    visible, and the tight method stays tight.
    """
    out = []
    for r in sorted(regions):
        if not out or r.start > out[-1].end:
            out.append(r)
            continue
        prev = out[-1]
        if prev.kind == 'class' and r.kind == 'function':
            # Trim the container so the tighter function survives intact.
            if r.start - 1 >= prev.start:
                out[-1] = Region(prev.start, r.start - 1, prev.kind, prev.name)
            else:
                out.pop()
            out.append(r)
        elif r.end <= prev.end:
            continue                          # wholly inside: nothing to add
        else:
            out[-1] = Region(prev.start, r.end, prev.kind, prev.name)
    return out

def render_region(source, regions, changed=()):
    """The region text with 1-based line numbers, for a prompt.

    Changed lines are marked so the model can see what the fix touched without
    being handed a diff it must reconstruct. The marker is deliberately plain:
    anything resembling diff syntax invites the model to answer in diff form,
    and every LLM family in this design returns whole text, never a diff.
    """
    src = source.splitlines()
    changed = set(changed)
    out = []
    for r in regions:
        out.append('# --- %s %s (lines %d-%d) ---' % (r.kind, r.name, r.start, r.end))
        for n in range(r.start, min(r.end, len(src)) + 1):
            mark = ' *' if n in changed else '  '
            out.append('%5d%s %s' % (n, mark, src[n - 1]))
        out.append('')
    return chr(10).join(out)


def region_contains(regions, line):
    """Is `line` inside any region? The drift guard for semantic mutants: a
    hunk outside the fix's regions means the model edited unrelated code, and
    that patch is `invalid` -- the generator's failure, never the oracle's."""
    return any(r.start <= line <= r.end for r in regions)
