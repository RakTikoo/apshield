<p align="center"><img src="icon.png" width="140" alt=""></p>

# AP Shield

**Status: phase 1 built and benchmarked (2026-12-19), plus the
local monitoring agent (`apshield monitor` / `apshield watch`)
built on top of it. Public MIT repo and PyPI package (`apshield`);
the paid monitoring layer (ERP connectors, hosted console) is
designed only and stays off for now; it is planned for a
later phase.**

**Install:** `pip install apshield`

Phase 1 is the free offline scanner: `apshield scan
<invoices.csv> [--vendors vendors.csv] [--payments payments.csv]
[--changes changes.csv] [--threshold AMOUNT ...] [--out DIR]`,
stdlib-only, no network code at all. All seven detection classes
are implemented with their spec tiers and abstains: DET-1 exact
duplicates, DET-2 fuzzy duplicates, DET-3 split invoices
(FLAG-only; NOT COVERED until the firm configures its approval
thresholds), DET-4 bank-detail changes (BLOCK; NOT COVERED in
100% of runs without change-history input), DET-5 duplicate
vendor masters, DET-6 statistical flags (FLAG-only), DET-7 BEC
signals (FLAG-only, never an accusation). Column mapping covers
common CSV exports including a Tally profile (`--profile tally`:
Particulars / Vch No. / Debit-Credit shapes), a QuickBooks Online
profile (`--profile quickbooks`: Bill No. / Line Amount shapes,
month-first dates), a Zoho Books profile (`--profile zoho`:
Bill Number / Bill Status / Total (BCY) shapes — the amount is
the bill total, never the Balance (BCY) still owed) and a Xero
profile (`--profile xero`: Contact / Invoice Number / Total shapes —
the amount is the bill total, never the Amount Due still owed). Exit codes: 0 clean
and fully covered, 1 BLOCK-tier findings, 2 NOT COVERED classes,
3 could not run (plain error, never a traceback).

Measured results (our own numbers, synthetic corpus):
**92 unit tests, all passing (80 scanner + 12 monitoring agent).
Benchmark (381 planted cases across
6 generated ledgers): DET-1 precision 100% and recall 100%
(100/100), DET-2 BLOCK precision 100% (40/40) and FLAG recall
100% (60/60), DET-3 and DET-4 pattern recall 100% (30/30 each),
DET-5 shared-identifier recall 100% (33/33), must-NOT-flag set
(68 legitimate cases) 0 BLOCK and 0 FLAG findings, clean controls
zero BLOCK and zero money at risk, reports byte-identical on
re-run.** The adversarial evasion suite behaved exactly as
pre-stated: 2 cases caught at the expected tier, 4 engineered
escapes honestly missed and published as limits in
`benchmarks/RESULTS.md`. Round 1's single miss (a corpus
construction error in the weekend-posting plant, not an engine
error) is kept in the round history there. Synthetic numbers
prove the machinery, not the market — the market test is the
3-firm pilot in `docs/PROVE_OR_KILL.md`, not yet run.

## The monitoring agent (local, built)

`apshield monitor <inbox-dir> [--state DIR]` runs one agent cycle
over a folder of CSV exports — file names carry the role
(`invoice…`, `vendor…`, `payment…`, `change…`). Each cycle scans
the exports that are new or changed, and keeps a persistent
ledger in the state dir (default `<inbox>/.apshield-state`) of
every invoice ever seen, so duplicates are caught **across
batches**, not just within one file: cross-batch DET-1/DET-2
matches are labelled as cross-batch in the report, with the same
gates, tiers and must-NOT-flag suppressions as the within-scan
classes. A cycle writes a report (text + JSON, in
`<state>/reports/`): new findings by tier, cross-batch matches,
the coverage statement (classes without inputs still report NOT
COVERED), and the open-items list.

For every open finding the agent writes an **evidence-request
draft** into `<state>/outbox/` — a plain text file naming the
rows, the pattern, and exactly which document would clear it
(PO, goods receipt, vendor confirmation). Drafts only: nothing
is sent anywhere; there is no network code. Findings stay open
across cycles until a human closes them in a resolutions file
(`<state>/resolutions.csv`: `finding_id,resolution,by,date`) —
the agent records the decision and the decider, and never closes
anything itself. Items open more than 14 days are listed as
overdue in the cycle report. `apshield watch <inbox-dir>
[--interval SECONDS]` polls the inbox and runs a cycle whenever
files change (Ctrl-C stops it). Monitor exit codes mirror the
scanner's: 1 = new BLOCK-tier findings this cycle, 2 = NOT
COVERED classes in this cycle's scans, 0 = nothing new (including
a no-op cycle), 3 = could not run.

Not built: the paid monitoring layer (Tally connector, pre-run
hold queue inside a payment run, hosted console) — phase 4,
design only in `docs/MONETIZATION.md`, planned for a later
phase. The local agent above is its
offline precursor over CSV drops, not the paid product.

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
now and planned for a later phase. Nothing here is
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
