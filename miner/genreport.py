"""Report the generation pass, with denominators named on every rate.

Read-only over miner/out/patches/manifest.jsonl. Reports what was PRODUCED;
nothing here says anything about oracle strength -- that needs the runner.

The reporting rules are the council's, and they are not presentational:

  * operator and LLM families are NEVER pooled (round 4, decision 4). PROBE
    found operator variants uniquely affected 5 tasks in 500, so a pooled
    number would be dominated by the cheap family and say nothing.
  * `invalid` and `apparatus` are EXCLUDED from every rate's denominator and
    reported separately. An unapplied patch is the generator's failure and a
    harness fault is ours; neither is evidence about a capsule.
  * the invalid rate is broken out BY FAMILY and BY CAPSULE SIZE, because the
    risk is correlated failure: if harder capsules malform more often we lose
    exactly the probes most likely to expose a weak oracle, and the corpus
    looks stronger than it is.
"""
import collections
import argparse
import json
from pathlib import Path

MANIFEST = Path(__file__).resolve().parent / 'out' / 'patches' / 'manifest.jsonl'


def load(path=MANIFEST):
    if not Path(path).exists():
        return []
    return [json.loads(l) for l in open(path, encoding='utf-8') if l.strip()]


def _pct(n, d):
    return '%d of %d (%.0f%%)' % (n, d, 100.0 * n / d) if d else '0 of 0'


def _effective_patch_status(row, report_root):
    """Return the stored reason and whether a non-empty patch file exists."""
    reason = row.get('validation_reason')
    patch_path = row.get('patch_path')
    if not isinstance(patch_path, str) or not patch_path:
        return reason, False
    path = Path(patch_path)
    if not path.is_absolute():
        path = Path(report_root) / path
    try:
        if not path.is_file():
            return reason, False
        if path.stat().st_size == 0:
            return 'no_change', False
    except OSError:
        return reason, False
    return reason, True

# validate_response's own failure vocabulary: these mean the RESPONSE did not
# parse or did not match its schema. Everything else is a downstream gate on a
# response that already conformed.
FORMAT_FAILURES = ('unparseable', 'missing_key', 'wrong_type',
                   'empty_field', 'bad_enum', 'unknown_kind')

# splice_error was measured to be OURS, not the generator's: all 16 records
# re-validate cleanly, and the two causes were an off-by-one module window and
# a region demanded for a file never shown to the model. See
# docs/miner/2026-08-18-invalid-diagnosis.md.
HARNESS_OWNED_GATES = ('splice_error',)


def render(rows, report_root=None):
    if report_root is None:
        report_root = Path(__file__).resolve().parents[1]

    def status(row):
        return _effective_patch_status(row, report_root)

    def has_patch(row):
        return status(row)[1]

    def reason(row):
        return status(row)[0]

    out = []
    add = out.append
    caps = {r['sha'] for r in rows}
    add('# Generation pass')
    add('')
    add('capsules touched: %d' % len(caps))
    add('manifest records: %d' % len(rows))
    add('total cost: $%.2f' % sum(r.get('cost_usd') or 0 for r in rows))
    add('')

    add('## Patches produced, by family')
    add('')
    add('| family | attempted | produced | invalid | apparatus |')
    add('|---|---|---|---|---|')
    for fam in ('operator', 'semantic', 'alternate'):
        sub = [r for r in rows if r.get('family') == fam]
        if not sub:
            continue
        made = [r for r in sub if has_patch(r)]
        app = [r for r in sub if reason(r) == 'apparatus']
        inv = [r for r in sub
               if not has_patch(r)
               and reason(r) not in (None, 'apparatus')]
        add('| %s | %d | %d | %d | %d |' % (fam, len(sub), len(made), len(inv), len(app)))
    add('')

    llm = [r for r in rows if r.get('family') in ('semantic', 'alternate')]
    real = [r for r in llm if reason(r) != 'apparatus']
    made = [r for r in real if has_patch(r)]
    # THREE different questions, three different numbers. An earlier version
    # printed the yield rate under the name "conformance", which is a third
    # meaning of a word this codebase has already overloaded. Measured: every
    # one of the 113 calls that ran parsed and matched its schema, so
    # conformance is 100% while yield is 73%. Collapsing them hid that the
    # generator's FORMAT was never the problem.
    fmt_fail = [r for r in real
                if reason(r) in FORMAT_FAILURES]
    ours = [r for r in real
            if reason(r) in HARNESS_OWNED_GATES]
    gen_reject = [r for r in real
                  if not has_patch(r)
                  and reason(r) not in HARNESS_OWNED_GATES]
    add('**Format conformance: %s** -- denominator is LLM calls that actually '
        'ran' % _pct(len(real) - len(fmt_fail), len(real)))
    add('(the response parsed and matched its schema: unparseable, missing_key,')
    add('wrong_type, empty_field and bad_enum are the only format failures)')
    add('')
    # Yield is the headline generator number, and the honest version charges
    # the model only for ITS OWN failures. The splice_error records were
    # measured to be our harness defects, so counting them against the model
    # would repeat exactly the mistake this project exists to catch.
    add('**Patch yield (generator-attributable): %s** -- same denominator'
        % _pct(len(real) - len(gen_reject), len(real)))
    add('(a conforming response that ALSO cleared syntax and drift. The %d'
        % len(ours))
    add('splice_error records are OUR harness defects, diagnosed in')
    add('docs/miner/2026-08-18-invalid-diagnosis.md, and are NOT charged to')
    add('the model. Those defects are fixed; this is the rate a rerun should')
    add('reproduce.)')
    add('')
    add('**Patch yield (as measured, warts included): %s** -- same denominator'
        % _pct(len(made), len(real)))
    add('(what actually happened on the day, harness defects included. Kept')
    add('because the fixed generator has NOT been re-run: the %d splice_error'
        % len(ours))
    add('responses were produced against the OLD prompts and cannot be')
    add('retroactively rescued, only regenerated.)')
    add('')
    add('**Generator-attributable rejection: %s** -- same denominator'
        % _pct(len(gen_reject), len(real)))
    add('(%d syntax_error + %d drift_guard: the model own failures)'
        % (sum(1 for r in real if reason(r) == 'syntax_error'),
           sum(1 for r in real if reason(r) == 'drift_guard')))
    add('')
    add('(apparatus excluded from all three: the harness failed, the model did not)')
    add('')

    reasons = collections.Counter(
        reason(r) for r in real if not has_patch(r))
    if reasons:
        add('## Why a generation was rejected')
        add('')
        for k, v in reasons.most_common():
            add('- `%s`: %d' % (k, v))
        add('')

    add('## Invalid rate by capsule, to expose correlated failure')
    add('')
    add('A rate that rises with capsule size would mean we lose the probes most')
    add('likely to matter. Empty means no LLM call ran for that capsule.')
    add('')
    add('| capsule | llm calls | produced | invalid |')
    add('|---|---|---|---|')
    for sha in sorted(caps):
        sub = [r for r in real if r['sha'] == sha]
        if not sub:
            continue
        good = [r for r in sub if has_patch(r)]
        add('| %s | %d | %d | %d |' % (sha[:12], len(sub), len(good), len(sub) - len(good)))
    add('')

    conf = collections.Counter(r.get('confidence') for r in made)
    add('## Self-reported confidence')
    add('')
    add('Recorded, never gated -- it is the model opinion about its own work,')
    add('and no model opinion enters a verdict.')
    add('')
    for k, v in conf.most_common():
        add('- %s: %d' % (k, v))
    if len(conf) == 1:
        add('')
        add('**Only one value observed. Report as a null finding rather than as signal.**')
    add('')

    tools_used = [r for r in rows if r.get('tool_events')]
    add('## Trace gate')
    add('')
    add('generations with a tool event: %d (any non-zero is apparatus, never a patch)'
        % len(tools_used))
    return chr(10).join(out)


def main(argv=None):
    """Print the legacy report, optionally reading one explicit manifest."""
    parser = argparse.ArgumentParser(description='Report generated patches.')
    parser.add_argument('manifest', nargs='?', default=None,
                        help='manifest JSONL path (defaults to the legacy pilot path)')
    args = parser.parse_args(argv)
    path = Path(args.manifest) if args.manifest is not None else MANIFEST
    print(render(load(path), report_root=Path(__file__).resolve().parents[1]))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
