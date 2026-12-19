# Benchmark plan — SkillScan standard

Rule: public, reproducible, our own measured numbers only. No claim
ships that the benchmark does not carry. The benchmark runs *before*
the pilot (a scanner that false-blocks on synthetic clean books has
no business near a real firm's) and is re-run at every release and
every normalisation-rule change. Counting rules are stated here,
before results exist.

## What is being measured (and what is not)

AP Shield's benchmark measures **detection quality on payables
data**: duplicates found, legitimate payments left alone, evasions
caught. It does not measure fraud *intent* (undetectable from rows,
and never claimed — SPEC.md §4), and no number here may be quoted
as a "fraud detection rate." The fraud-shaped classes (DET-4,
DET-7) are measured on *pattern* recall — the change-and-payment
pattern was present in the data and was surfaced — not on whether
the planted case was "really" fraud.

## Alternatives compared

| System | Shape | What we compare on |
|---|---|---|
| The ERP's own duplicate check (e.g. same vendor + same number warning at entry) | built-in, exact-key only | DET-1 recall parity is the floor; AP Shield must additionally catch what exact keys structurally miss (DET-2, DET-5-fed duplicates) |
| Spreadsheet / manual review (the real incumbent at this segment) | human + VLOOKUP | time per 10k invoices; recall on planted fuzzy duplicates |
| AP suites with duplicate/fraud modules (BILL, Tipalti, Vic.ai class) | paid, integrated | compared on published claims only where they state a method; we do not claim head-to-head numbers we did not run |
| An LLM asked to "find the duplicates in this CSV" (opt-in comparison arm) | unproven | precision/recall per class — and critically, run-to-run stability: the same file must give the same answer, which is the deterministic core's home ground |

## Corpus

Generated synthetic payables ledgers (no real firm's data ever
enters the corpus — finance data in a public benchmark would be a
privacy failure, and synthetic generation lets the ground truth be
exact). Ledgers model several firm shapes: services firm on
retainers, trader with many small vendor invoices, manufacturer
with staged billing. Each ledger is generated with a seed and a
manifest of every planted case, so scoring is mechanical.

- **Planted positives, per class:** exact duplicates (including
  paid-then-reentered), fuzzy duplicates (number typo'd by one
  edit, O/0 confusion, prefix variants, amount re-keyed with a
  minor-unit slip), duplicates split across duplicate vendor
  masters, split-invoice clusters engineered around a stated
  threshold, bank-detail changes followed by payment inside the
  window (with and without verification records), round-amount /
  threshold-hugging populations.
- **The must-NOT-flag set (as important as the positives):**
  legitimate near-miss pairs and clusters — monthly rent and
  retainers at identical amounts from the same vendor across a
  year; subscription renewals; partial payments against one
  invoice (two or three rows summing to the invoice total);
  staged / milestone billing with distinct delivery references;
  credit-note reversals; two genuinely different vendors with
  similar names and sequential invoice numbers; the same vendor
  legitimately paid from two group entities. Expected behaviour:
  **no BLOCK-tier finding on any of these, ever**; FLAG-tier
  findings on them are counted and reported as false flags, with a
  bar (below), not waved away.
- **Adversarial evasion suite:** duplicates designed against the
  published rules — invoice numbers mutated by exactly two edits
  (outside DET-2's BLOCK gate; expected: FLAG or honest miss,
  reported as measured), duplicates routed through a fresh vendor
  master created for the purpose, splits sized at 60/40 instead of
  just-under-threshold, amounts differing by just over the 0.5%
  near-amount line. Expected behaviour is stated per case *before*
  the run; a case the engine misses is a published miss, not a
  corpus edit.
- **Clean controls:** ledgers with no planted cases. Expected:
  zero BLOCK-tier findings, and the report's money-at-risk total
  is zero.

Licences/sources: the corpus is self-generated; the generator and
its seeds are part of the repo, so anyone can regenerate every
number. Firm-shape parameters are drawn from the research's
segment description (invoice volumes, exception rates), recorded
in the generator, not from any real company's books.

## Metrics (published with method, corpus version, and raw results)

1. **DET-1 precision and recall.** Bar: precision 100% on the
   corpus (an exact-key false positive is a logic error, not a
   tuning issue), recall ≥ 99% of planted exact duplicates.
2. **DET-2 precision and recall**, split by tier. Bars: BLOCK-tier
   precision ≥ 99% (a wrongly held legitimate payment is the
   product's worst everyday failure), FLAG-tier recall ≥ 90% of
   planted fuzzy duplicates, with FLAG precision reported honestly
   (no bar — the digest can carry some noise; the number is
   published so users can judge).
3. **Must-NOT-flag integrity.** BLOCK-tier findings on the
   must-NOT-flag set: bar **0**. FLAG-tier false flags on that set:
   bar ≤ 2% of legitimate pairs, and every one is listed in the
   results with the pattern that caused it.
4. **DET-5 recall** on planted duplicate masters: ≥ 95% where a
   shared bank account or tax ID exists; name-only matches reported
   separately with no bar claimed beyond measurement.
5. **DET-3 / DET-4 pattern recall** on planted cases: ≥ 90% where
   the required inputs (threshold config, change history) are
   present; and **coverage honesty**: with change history withheld
   from the input, DET-4 must report NOT COVERED in 100% of runs —
   a single "clean" on missing input fails the release.
6. **Clean-control integrity.** Zero BLOCK-tier findings and zero
   money-at-risk across all clean ledgers. No exceptions, no
   rounding — same zero-tolerance shape as SkillSentry's
   must-abstain bar.
7. **Determinism.** The same ledger + config run twice produces
   byte-identical reports; and the LLM comparison arm's variance
   on the same input is measured and published alongside (the
   honest case for the deterministic core).

## Honesty rules

- Any metric that cannot be measured is reported as "not
  measured," never estimated. Synthetic-corpus numbers are always
  labelled synthetic — they prove the machinery, not the market;
  the pilot (docs/PROVE_OR_KILL.md) is the market test, and its
  results are reported separately, never blended with corpus
  numbers.
- Weak classes are published as measured, including a class that
  fails its bar and is pulled or demoted to FLAG-only — pulling a
  class is a benchmark *success* outcome.
- Thresholds and normalisation rules are frozen before a scored
  run; tuning against the corpus after seeing results requires a
  new corpus version and a re-run, stated in the results.
- Results are built locally first; publishing them is a
  public-facing action → Rakshit's go-ahead.
