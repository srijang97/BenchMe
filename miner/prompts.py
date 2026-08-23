"""Prompt builders and the generation driver.

Three call types, three context tiers, per design spec 2026-08-17 section 4.0.
The payload of each call is the single most consequential choice in this
design, so each builder takes EXACTLY the fields it is allowed to see and no
others:

  build_spec_prompt      subject, reference diff, enclosing regions   -> region tier
  build_mutant_prompt    subject, regions, reference diff, ONE angle  -> region tier
  build_alternate_prompt subject, behavioural spec, whole parent file -> whole-file tier

`build_alternate_prompt` DOES NOT TAKE THE REFERENCE DIFF AS A PARAMETER.
Council round 4 ruled 4-1 that an alternate generator which sees the fix
paraphrases it, which would make the too-strict control pass by construction
and measure nothing. Making the diff unrepresentable in that signature turns a
rule that could be broken into one that cannot be.

No builder takes the test patch or the oracle node ids. Same reasoning, from
council round 3A: a generator aiming at the oracle makes survival tautological.
"""
import ast
import hashlib
import re

ANGLES = (
    'handle the common case correctly but miss an edge case',
    'invert or weaken a condition or boundary',
    'fix the symptom rather than the cause',
    'handle one input type or shape but not another the fix covers',
)


def _sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def build_spec_prompt(subject, reference_diff, regions_text):
    """The behavioural spec. Region tier: it describes an OUTCOME and does not
    write code, so wide context would only push it toward describing
    implementation. See design spec 4.0.1."""
    return chr(10).join([
        'Describe, in plain language, the BEHAVIOUR CHANGE that the following fix makes.',
        '',
        'Write it as a specification for a developer who has never seen this fix and must',
        'implement the same behaviour independently.',
        '',
        'Rules - these matter:',
        '- Describe OBSERVABLE BEHAVIOUR only: inputs, outputs, error messages, edge cases.',
        '- Do NOT name any function, class, variable or constant that the fix introduces.',
        '- Do NOT describe the implementation strategy, control flow, or where the change belongs.',
        '- Do NOT mention that a patch or diff exists.',
        '- If the behaviour change is unclear from the fix, say UNCLEAR and stop - do not guess.',
        '',
        'Return ONLY a JSON object, no markdown fence, with keys:',
        '  spec: the behavioural specification',
        '  unclear: true or false',
        '',
        'COMMIT SUBJECT: ' + subject,
        '',
        'THE FIX:',
        reference_diff,
        '',
        'SURROUNDING CODE FOR CONTEXT:',
        regions_text,
    ])


def build_mutant_prompt(subject, regions_text, reference_diff, angle, path):
    """A semantic mutant. Sees the real fix deliberately: council round 4 ruled
    5-0 that a fix-blind generator cannot know what to break, because subjects
    are thin (median 58 chars) and 9 of 30 fixes ADD new code with no line to
    flip. The bias is the safe direction - a fix-targeted mutant is EASIER to
    catch, so low survival is weak evidence of strength while high survival is
    strong evidence of weakness."""
    return chr(10).join([
        'You are generating a test-quality probe for a benchmark. You are NOT fixing a bug.',
        '',
        'Below is a buggy region of a Python file, and the REAL FIX a developer applied to it.',
        '',
        'Write ONE plausible but SUBTLY WRONG alternative fix - the kind a competent developer',
        'might actually write while believing it correct. It must look reasonable on review.',
        '',
        'ANGLE FOR THIS ATTEMPT: ' + angle,
        '',
        'Rules:',
        '- Change ONLY what your alternative fix requires. Do not reformat, do not fix unrelated',
        '  issues, do not add or remove comments.',
        '- Your patch must be syntactically valid Python.',
        '- It must be WRONG in a way that a well-written test would catch, but that a weak or',
        '  narrow test might miss.',
        '- Do not simply revert the fix or leave the bug unchanged.',
        '',
        'Return ONLY a JSON object, no markdown fence, with keys:',
        '  region: the complete modified region, exactly as it should appear in the file',
        '          Echo back EVERY header line exactly as given -- the',
        '          \'### FILE: <path>\' lines and the \'# --- kind name (lines A-B) ---\'',
        '          lines -- with your modified code beneath each one. Those headers are how',
        '          the change is located; without them the patch cannot be placed and is',
        '          discarded. Return every region you were given, changed or not.',
        '  why_wrong: one sentence stating what behaviour your version gets wrong',
        '  distinguishing_input: a concrete input that behaves differently under your version',
        '                        than under the real fix',
        '  confidence: high, medium or low - your confidence that your version is genuinely wrong',
        '',
        'COMMIT SUBJECT: ' + subject,
        '',
        'BUGGY REGION (' + path + '):',
        regions_text,
        '',
        'THE REAL FIX:',
        reference_diff,
    ])


def build_alternate_prompt(subject, spec, whole_file, path):
    """A genuinely correct, differently-written implementation.

    NOTE THE SIGNATURE: there is no reference_diff parameter, and there must
    never be one. Council round 4, 4-1: an alternate generator that sees the
    fix paraphrases it, and the too-strict control then passes by construction
    and measures nothing.

    Whole-file tier because an alternate must work out WHERE the change
    belongs and WHICH helpers exist - starve it and it writes something subtly
    broken, which masquerades as a too-strict oracle: the worst failure mode
    available to this design.

    FRAMING, and this is load-bearing. Measured 2026-08-17: the first draft of
    this prompt failed 1 run in 3, and the failure output began *"I'll make the
    targeted fix ... **Tool: edit**"*. Claude Code's own system prompt frames
    it as an agent that EDITS FILES, so "you are writing an implementation in
    an existing codebase" reads as an instruction to act. With tools disabled
    that intent has nowhere to go and the model emits a stub - a bolded
    filename, or a narration of the edit it would have made. Other runs
    prefixed '**JSON:**' before the fence, the same reflex in milder form.

    Three counter-measures, all here deliberately:
      1. state up front that no files can be edited and nothing will be applied
      2. put the OUTPUT CONTRACT FIRST, before ~30KB of file, so the response
         format is anchored before the model has read the task
      3. frame the job as PRODUCING A DOCUMENT, not performing an edit
    """
    return chr(10).join([
        'You are a text-transformation service. You have NO tools and NO file access.',
        'Nothing you write will be applied to any file. Your only output is the JSON object',
        'described below. Do not narrate an edit, do not announce a tool, do not summarise.',
        '',
        'OUTPUT CONTRACT - read this before anything else:',
        'Return ONLY a JSON object, no markdown fence, no preamble, with exactly these keys:',
        '  full_file: the COMPLETE contents of the file after your change, from its first line',
        '             to its last. Not a fragment, not a summary, not a diff.',
        '  approach: one sentence on how your implementation differs in structure from the most',
        '            obvious one',
        '  confidence: high, medium or low - your confidence that your implementation is correct',
        '',
        'THE TASK:',
        'Below is a Python file that does NOT yet have a required behaviour, and a description',
        'of that behaviour. Produce the contents of that file with the behaviour implemented.',
        '',
        'Another developer has already implemented this differently. You cannot see their work',
        'and should not try to guess its shape. Write it the way YOU would: your own structure,',
        'your own helpers, your own placement - as long as the observable behaviour is exactly',
        'as specified.',
        '',
        'Rules:',
        '- Your implementation must be CORRECT. It will be run against the project full test suite.',
        '- Follow the conventions of the surrounding code.',
        '- Change only what the described behaviour requires. Do not reformat unrelated code.',
        '- Reproduce every other line of the file byte for byte.',
        '',
        'COMMIT SUBJECT: ' + subject,
        '',
        'REQUIRED BEHAVIOUR:',
        spec,
        '',
        'CURRENT FILE (' + path + '), which does NOT yet have this behaviour:',
        whole_file,
    ])

def introduced_symbols(reference_diff):
    """Names the fix ADDS: new def/class names and new assignment targets.

    The leakage lint's input. A spec generated FROM the fix inherits the fix's
    implementation shape; naming an introduced symbol is the detectable form of
    that leak.
    """
    added = [l[1:] for l in reference_diff.splitlines()
             if l.startswith('+') and not l.startswith('+++')]
    names = set()
    for line in added:
        stripped = line.strip()
        for kw in ('def ', 'class ', 'async def '):
            if stripped.startswith(kw):
                rest = stripped[len(kw):]
                name = rest.split('(')[0].split(':')[0].strip()
                if name.isidentifier():
                    names.add(name)
        try:
            tree = ast.parse(stripped)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        names.add(t.id)
    return {n for n in names if len(n) > 2}


def spec_leaks(spec_text, reference_diff):
    """Which introduced symbols the spec names. Empty means the lint passes.

    Adopted from Fable, council round 4: the lint catches a spec that NAMES an
    introduced symbol. It cannot catch one merely SHAPED like the fix - narrow
    context (4.0.1) is the structural defence, and this is the backstop.
    """
    return sorted(n for n in introduced_symbols(reference_diff) if n in spec_text)


SPEC_LEAK_LINT_V2_VERSION = "spec-leak-lint-v2"
_SPEC_LEAK_LINT_V2_RULES = """def/class names use exact Python identifier tokens; assignment/local targets use exact code-styled tokens or distinctive identifiers containing underscore, dunder, or capitals; ordinary assignment words require code styling; historical lint-v1 remains unchanged"""
SPEC_LEAK_LINT_V2_SHA256 = hashlib.sha256(
    (SPEC_LEAK_LINT_V2_VERSION + "\n" + _SPEC_LEAK_LINT_V2_RULES).encode("utf-8")
).hexdigest()
_IDENTIFIER_TOKEN = r"(?<![A-Za-z0-9_]){name}(?![A-Za-z0-9_])"


def _introduced_symbols_v2(reference_diff):
    """Return ``(identifier, kind)`` pairs for the v2 leakage policy.

    The historical :func:`introduced_symbols` and :func:`spec_leaks` are
    intentionally not routed through this parser: persisted v1/v3 records
    retain their original lint semantics.
    """
    added = [
        line[1:]
        for line in reference_diff.splitlines()
        if line.startswith("+") and not line.startswith("+++")
    ]
    result = {}
    for line in added:
        stripped = line.strip()
        for prefix in ("async def ", "def ", "class "):
            if stripped.startswith(prefix):
                rest = stripped[len(prefix):]
                name = rest.split("(", 1)[0].split(":", 1)[0].strip()
                if name.isidentifier():
                    result[name] = "definition"
                break
        try:
            tree = ast.parse(stripped)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            targets = []
            if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.NamedExpr)):
                targets.append(node.target if hasattr(node, "target") else None)
                if isinstance(node, ast.Assign):
                    targets = list(node.targets)
            elif isinstance(node, (ast.For, ast.AsyncFor)):
                targets.append(node.target)
            elif isinstance(node, (ast.With, ast.AsyncWith)):
                targets.extend(item.optional_vars for item in node.items)
            elif isinstance(node, ast.ExceptHandler):
                targets.append(ast.Name(id=node.name) if node.name else None)
            for target in targets:
                for child in ast.walk(target) if target is not None else ():
                    if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store):
                        result.setdefault(child.id, "assignment")
    return tuple(sorted(result.items()))


def _exact_identifier_occurs(spec_text, identifier):
    return re.search(_IDENTIFIER_TOKEN.format(name=re.escape(identifier)), spec_text) is not None


def _code_styled_identifier_occurs(spec_text, identifier):
    escaped = re.escape(identifier)
    return re.search(r"(?:`|['\"])" + escaped + r"(?:`|['\"])", spec_text) is not None


def spec_leaks_v2(spec_text, reference_diff):
    """Return introduced identifiers named by the v4 conservative lint.

    Definitions/classes are checked as exact Python identifier tokens. Local
    and assignment targets require either an exact backticked/quoted token or
    a distinctive identifier (underscore, dunder, or capital). This avoids
    treating ordinary words such as ``name`` or ``default`` in explanatory
    prose as implementation leakage while retaining a fail-closed signal for
    visibly implementation-shaped identifiers.
    """
    if not isinstance(spec_text, str) or not isinstance(reference_diff, str):
        raise TypeError("spec_text and reference_diff must be strings")
    leaked = []
    for identifier, kind in _introduced_symbols_v2(reference_diff):
        if kind == "definition":
            if _exact_identifier_occurs(spec_text, identifier):
                leaked.append(identifier)
            continue
        distinctive = (
            "_" in identifier
            or identifier.startswith("__")
            or identifier.endswith("__")
            or any(char.isupper() for char in identifier)
        )
        if _code_styled_identifier_occurs(spec_text, identifier) or (
            distinctive and _exact_identifier_occurs(spec_text, identifier)
        ):
            leaked.append(identifier)
    return sorted(set(leaked))
