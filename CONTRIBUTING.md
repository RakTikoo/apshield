# Contributing to AP Shield

AP Shield is MIT-licensed and developed in the open. The most
valuable contributions are evidence:

- **Run it on your own books.** The scanner runs fully offline —
  your invoice data never leaves your machine. If you run it on a
  real export (any ERP, Tally included) and share only the
  aggregate numbers — invoices scanned, money at risk found, how
  much of it your finance team judged real — that is the
  prove-or-kill evidence in `docs/PROVE_OR_KILL.md`, and it is
  worth more than any feature.
- **Near-miss pairs.** Legitimate invoices the scanner flagged
  (recurring charges, retainers, partial payments it got wrong)
  are the highest-value bug reports there are: a false BLOCK is
  the failure this tool must never have.
- **Evasion shapes.** Duplicate or split-invoice patterns the
  scanner missed, as synthetic examples, for the benchmark's
  adversarial suite.
- **Export mappings.** Column mappings for ERP/accounting exports
  not yet covered, as small sample CSVs with made-up data only —
  never real company data.

House rules that are not negotiable (they are the product):

- The scanner never pays, approves, or releases anything, and no
  contribution may add such a path to the free core.
- Findings name patterns and rows, never people. BEC signals are
  flags for a human to check, never accusations.
- Money-at-risk is always labelled a candidate amount pending
  human judgement, never a proven loss.

Not open for contribution: the paid monitoring layer and billing
(designed in `docs/MONETIZATION.md`, not built).
