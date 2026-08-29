# OpenCode Go DeepSeek V4 Flash Census — Generation and Validation Report

This is the frozen pre-adjudication report for founder review. It contains mechanical generation and external-validation outcomes only. No correctness or meaningfulness labels have been applied.

## Outcome

- Generation is terminal at **1,852/1,852** unique logical rows: 322 specification, 264 alternate, and 1,266 semantic.
- The run produced **1,487** non-empty candidate patches from 1,530 downstream identities. The remaining downstream outcomes were 32 no-change rows, eight mechanically materialized unusable-spec alternates, and three apparatus rows.
- External validation observed **1,483** control-valid candidates across 320 capsules: 745 killed, 231 killed:regression, 503 survived, and 4 error.
- All **640/640** included GOLD observations survived with no deviations. One separate capsule was frozen as `control_invalid`; its four candidates remain in the generation inventory but are excluded from validated denominators.
- The UNLABELED mechanical survivor inventory contains **503** rows and has SHA-256 `0db9cc4d05c3143c392c48f918c11661ba9a72a4f060c49f7e9143d9f92f76dc`.

## Exact Claude comparison

- The downstream schedule matches Claude exactly at **1,530/1,530** identities (264 alternate and 1,266 semantic), with no schedule-only keys in either arm.
- Claude generated and externally validated **1192** patches; 338 schedule rows had no generated patch. Claude's generated-patch statuses were: 557 killed, 181 killed:regression, 439 survived, 10 error, and 5 apparatus.
- There are **1163** identities with an external-validation result in both arms. On that exact shared denominator, OpenCode had 398 survivors and Claude had 427. Full category-by-category counts are frozen in the machine report; categories are not pooled.
- The completed OpenCode-30 pilot is a separate prior arm with **zero capsule overlap** with this census. It is reported separately and is not pooled into the matched comparison.

## Safety, usage, and provenance

- Accepted model attempts: **1844**, with zero controller retries; eight downstream rows were mechanical and made no model call.
- Guard evidence: **11045 allowed** and **112 denied** decisions across 11157 recorded guard events. There was no secret-contamination terminal row.
- Provider-exported cost: **8.4969252888** (provider currency was not exposed). Missing cost metadata is reported separately in the machine report.
- The final exact-value credential scan covered **10 files / 6382502590 bytes** across every frozen control-valid validation and comparison input and found **zero hits**. Generation evidence had already been scanned incrementally at each frozen checkpoint.
- The run preserves exactly three apparatus outcomes: one historical timeout, one audited parse failure, and one guard-evidence failure. None became a candidate or validation verdict.
- Validation was resumed append-only after the 4 GB ledger append failure. The preserved source ledger was not modified; the continuation contains only previously missing durable observations.

## Founder gate

The generation, validation, exact comparison, safety evidence, and UNLABELED survivor population are ready for founder review. Adjudication remains stopped until explicit founder approval.
