# AP Shield

**Status: spec phase (2026-12-19). Nothing is built, nothing is
published, no repo is public, nobody has been contacted. This is a
local spec repository.**

AP Shield is the planned third agentic build in the portfolio
(after FabReady and SkillSentry): an agent that sits before payment
in a company's accounts-payable flow and stops duplicate payments
and vendor bank-detail / BEC fraud — by flagging with evidence,
never by paying, approving, or releasing anything itself.

**The wedge is a free, offline scanner.** A firm exports payables
to CSV from whatever accounting system it runs; the scanner runs on
the firm's own machine, with no network access at all, and reports
duplicate invoices, duplicate vendor masters, split-invoice
patterns, and unverified bank-detail changes — with the rows, the
matching keys, and the total money at risk. That scanner is also
the product's prove-or-kill test: if it does not find real money in
real firms' payables, the product stops there.

**Paid layer (designed only):** continuous pre-payment monitoring,
starting on one ERP — Tally first (reasoning in SPEC.md §6),
NetSuite second — with hold recommendations and an out-of-band
vendor bank-detail verification workflow. Monetisation is designed
now and switched on only after the builder's move to India
(Feb–Mar 2027), per the portfolio's standing gate. Nothing here is
for sale, advertised, or launched.

## Docs

- `SPEC.md` — product, users, workflow, safety and privacy
  boundary, the ERP-first pick, phases.
- `docs/DETECTION_CLASSES.md` — the seven detection classes:
  preconditions, evidence produced, abstain / not-covered
  conditions.
- `docs/ARCHITECTURE.md` — deterministic core, exact normalisation
  and matching rules, the offline CSV path, where an LLM may and
  may not appear.
- `docs/BENCHMARK.md` — the benchmark plan and bars (SkillScan
  style): detection precision/recall, the must-NOT-flag legitimate
  set, the adversarial evasion suite, zero false blocks on clean
  controls.
- `docs/PROVE_OR_KILL.md` — the pilot: the free scanner, 3 firms,
  the 0.3%-of-spend and $499/mo thresholds, what PROVE looks like.
- `docs/MONETIZATION.md` — designed pricing (hybrid floor + meter,
  under BILL's $49/user/mo ceiling), the Ramp-survival argument,
  switch-on preconditions.
- `docs/FEATURE_LIST.md` — the expansive, pain-anchored feature
  list (every feature names the user pain it removes).

## Hard rules (inherited, non-negotiable)

- AP Shield never pays, approves, or releases a payment. Every
  block is a recommendation; every release is a named human's act
  in the customer's own system.
- The free core is offline and transmits nothing. Finance data
  leaving the customer's machine is the one unforgivable failure.
- Every finding carries its evidence; a class with missing inputs
  reports **not covered**, never "clean."
- Findings name patterns and rows, never people. No finding ever
  calls a vendor or an employee a fraudster.
- The deterministic core decides; an LLM may only explain or
  draft, never classify, never clear a flag.
- No paid API keys. Free tiers or local models only.
