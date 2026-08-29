"""Splicing a model-returned region back into whole files.

The semantic-mutant family returns REGIONS, not whole files, so the returned
text must be reassembled into complete file contents before a diff can be
computed. Multi-file capsules make this the most likely source of `invalid`
patches -- 7 of the 30 pilot capsules touch more than one file -- so it is its
own module with its own tests rather than a few lines inside the driver.

The contract with the model is `regions.render_region`'s own output shape:

    ### FILE: <path>              (only when more than one file is in play)
    # --- function <name> (lines A-B) ---
      123    source line
      124  * source line          (the * marks a line the fix touched)

A returned region is accepted only if it maps onto regions we actually sent.
Anything else is `invalid` -- the GENERATOR's failure, never the oracle's --
because a patch we cannot place is not evidence about a capsule.
"""
import re

FILE_HEADER = re.compile(r'^###\s*FILE:\s*(\S+)\s*$')
REGION_HEADER = re.compile(r'^#\s*---\s*(\w+)\s+(\S+)\s+\(lines\s+(\d+)-(\d+)\)\s*---\s*$')
# The render is '%5d%s %s' % (n, mark, line) where mark is '  ' or ' *' -- so a
# numbered line is: leading pad, the number, exactly two mark chars, exactly
# ONE separator space, then the source line WITH ITS OWN INDENTATION INTACT.
#
# Matching the separator greedily was a real defect: '\s*\*?\s?' swallowed the
# source line's own leading spaces, so every returned line came back flush left
# and the spliced file would not parse. Four of four semantic mutants on
# 02f963cc91e4 were discarded as syntax_error for that reason alone -- our
# stripper destroying the model's correct output and booking it as the
# generator's failure.
#
# The suffix group covers INSERTED lines. A model adding a line between 75 and
# 76 has no number to give it and invents one -- measured: "   75a          expected = ..."
# on 09d2036f872e. Without the suffix that line failed to match, so its raw
# text (number and all) was spliced in verbatim and the file stopped parsing:
# "unindent does not match any outer indentation level". The model's output was
# correct; our stripper corrupted it and we booked it as the generator's fault.
NUMBERED = re.compile(r'^ *(\d+)[a-z]?(?: \*|  ) ?(.*)$')


class SpliceError(Exception):
    """The returned text cannot be placed. Always `invalid`, never `killed`."""


# render_region emits '%5d%s %s' % (n, mark, line): a 5-wide right-aligned
# number, a 2-char marker, one space, then the source. The gutter is therefore
# a FIXED 8-COLUMN prefix and the source begins at column 8, indentation
# included. Anchor on that rather than on a variable-width pattern.
GUTTER_WIDTH = 8
GUTTER = re.compile(r'^ *\d+[a-z]?(?: \*|  ) ')


def strip_numbering(body):
    """Remove the line numbers and change markers we added for the prompt.

    The model is asked to return the region 'exactly as it should appear in
    the file', but it sees numbered lines, so it usually echoes the numbering.
    Both shapes must be accepted: a line that starts with digits followed by
    source, and a line that is already bare source.

    Deliberately conservative: a line that does NOT look numbered is kept
    verbatim rather than guessed at. Mangling real source to force a match
    would produce a patch that applies and is silently wrong, which is far
    worse than an honest `invalid`.

    THE GUTTER IS A COLUMN, and that is the whole subtlety. `render_region`
    emits '%5d%s %s', so the source begins at a FIXED column and the source's
    own indentation follows it. Two measured failures came from treating the
    gutter as a variable-width pattern instead:

      * a greedy separator swallowed the source's leading spaces, so every
        line came back flush left and nothing parsed;
      * an INSERTED line numbered '75a' -- a number the model invented for a
        line that has no original -- was padded differently, so a fixed-width
        rule absorbed the wrong amount and left 7 spaces where 4 belonged:
        "unindent does not match any outer indentation level".

    Both times the model's output was correct and our stripper corrupted it,
    then booked the result as the GENERATOR's failure. So: find where the
    gutter ends and cut exactly there, per line.
    """
    out = []
    for line in body.splitlines():
        if REGION_HEADER.match(line) or FILE_HEADER.match(line):
            continue
        if GUTTER.match(line):
            # Cut at the fixed gutter width, never at the match end: a model
            # that invents a number for an inserted line ('75a') pads it
            # differently, and cutting at the match consumed the wrong number
            # of characters -- leaving 7 spaces where 4 belonged. Cutting at
            # the COLUMN is stable whatever the model writes in the gutter.
            out.append(line[GUTTER_WIDTH:])
        else:
            out.append(line)
    while out and not out[0].strip():
        out.pop(0)
    while out and not out[-1].strip():
        out.pop()
    return out


def split_by_file(text, known_paths):
    """{path: body} from a returned region.

    A single-file capsule may omit the header entirely, so a body with no
    header is attributed to the one known path. With several known paths and
    no header we refuse rather than guess: placing a change in the wrong file
    is exactly the silent corruption this module exists to prevent.
    """
    lines = text.splitlines()
    heads = [(i, FILE_HEADER.match(l).group(1)) for i, l in enumerate(lines)
             if FILE_HEADER.match(l)]
    if not heads:
        if len(known_paths) != 1:
            raise SpliceError(
                'no ### FILE: header and %d candidate files' % len(known_paths))
        return {known_paths[0]: text}
    out = {}
    for n, (idx, path) in enumerate(heads):
        end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        if path not in known_paths:
            raise SpliceError('returned an unknown file: %r' % path)
        out[path] = chr(10).join(lines[idx + 1:end])
    return out


def split_by_region(body, regs):
    """{(start, end): text} from a body containing several region headers.

    `render_region` emits a '# --- kind name (lines A-B) ---' header before
    each region, and the model echoes them. That header is the anchor: it
    names the exact span we sent, so a returned block can be matched back to
    its origin without guessing.

    A block whose header does not match a region we sent is refused. So is a
    body with no headers at all when more than one region was sent -- placing
    text at the wrong span is the silent corruption this module exists to
    prevent, and an honest `invalid` is always better.
    """
    lines = body.splitlines()
    heads = []
    for i, line in enumerate(lines):
        m = REGION_HEADER.match(line)
        if m:
            heads.append((i, int(m.group(3)), int(m.group(4))))
    if not heads:
        if len(regs) != 1:
            raise SpliceError(
                'no region headers returned but %d regions were sent' % len(regs))
        return {(regs[0].start, regs[0].end): body}
    sent = {(r.start, r.end) for r in regs}
    out = {}
    for n, (idx, start, end) in enumerate(heads):
        stop = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        if (start, end) not in sent:
            raise SpliceError('returned a region we did not send: %d-%d' % (start, end))
        out[(start, end)] = chr(10).join(lines[idx + 1:stop])
    return out


def splice_regions(source, blocks):
    """Replace several spans in one file. BOTTOM-UP, which is the whole trick:
    editing from the end backwards means earlier spans keep their original line
    numbers, so no offset bookkeeping is needed and no edit can shift another.

    Overlapping spans are refused rather than resolved. Two edits claiming the
    same lines is a fact about the model's output we cannot reconcile, and
    guessing which wins would produce a patch that applies and is wrong.
    """
    lines = source.splitlines()
    spans = sorted(blocks, key=lambda s: s[0], reverse=True)
    for i in range(len(spans) - 1):
        lo_start, _lo_end = spans[i]
        _hi_start, hi_end = spans[i + 1]
        if hi_end >= lo_start:
            raise SpliceError('overlapping regions %s and %s' % (spans[i + 1], spans[i]))
    for start, end in spans:
        if not (1 <= start <= end <= len(lines)):
            raise SpliceError('region %d-%d outside a %d-line file'
                              % (start, end, len(lines)))
        body = strip_numbering(blocks[(start, end)])
        if not body:
            raise SpliceError('region %d-%d is empty after stripping numbering'
                              % (start, end))
        lines[start - 1:end] = body
    return chr(10).join(lines) + chr(10)


def splice_all(sources, regions_by_path, returned_text):
    """{path: new_source} for every file the model returned.

    Handles several regions per file, matched by their emitted headers. A
    one-region-only rule was measured first and refused 13 of the 30 pilot
    capsules -- 2 regions in 7 capsules, 3 in 2, 4 in 1, 5 in 2, 8 in 1 -- so
    it would have discarded nearly half the pilot as `invalid` for a reason
    about our splicer rather than about any capsule.
    """
    bodies = split_by_file(returned_text, list(sources))
    out = {}
    for path, body in bodies.items():
        regs = regions_by_path.get(path) or []
        if not regs:
            raise SpliceError('no region was sent for %r' % path)
        blocks = split_by_region(body, regs)
        out[path] = splice_regions(sources[path], blocks)
    return out
