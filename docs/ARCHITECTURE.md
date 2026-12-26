# Architecture — AP Shield v0.1 (spec)

## Shape

```
CSV exports (invoices · payments · vendor master · change history)
        │  read-only, local files, nothing transmitted
        ▼
  ingest ──► normalise ──► resolve vendors ──► detect (DET-1…DET-7)
        ──► tier ──► report (evidence bundles + money at risk)
        ──► (paid layer) hold recommendations ──► human decision
            recorded in the customer's own system ──► audit trail
```

Pure deterministic core, Python stdlib only, no network code in
the free core at all (not "network off by default" — *absent*, so
the privacy claim is checkable by reading the imports). The same
input files and the same config always produce the same report,
byte for byte, including ordering. That reproducibility is the
product's trust mechanism: a finding a finance head disputes can be
re-derived in front of them.

## Ingest: the CSV contract

The scanner accepts four logical files; a firm may supply them as
separate CSVs or as sheets the mapper splits. Column mapping is
explicit configuration (a small mapping file the firm confirms on
first run), never guessed silently — a wrong guess about which
column is the amount is a wrong report about money.

- **Invoices:** vendor key, invoice number, invoice date, amount
  (minor units after parsing), currency, status (open / paid /
  void / credit note), PO reference if present, service-period
  fields if present.
- **Payments:** invoice key or vendor + amount + date, payment
  date, amount, bank account paid-to (masked at ingest to last 4
  plus a salted hash for equality checks — the full account number
  is never stored by the scanner), status.
- **Vendor master:** vendor key, name, tax ID(s), bank account(s)
  (same masking), contact email / domain, remit-to name, created
  date, active flag.
- **Vendor change history (optional, gates DET-4):** vendor key,
  field changed, old value, new value, change date, verification
  record if any.

Missing optional files do not fail the run; they set the affected
classes to NOT COVERED in the report header. Missing the invoice
file fails the run — there is nothing to scan, and a tool that
prints an empty "all clear" on no input is worse than one that
stops.

## Normalisation rules (exact)

These rules are the product. They are stated here so a finding can
be checked against them, and they change only by spec amendment
with benchmark re-runs (docs/BENCHMARK.md).

**Amounts.** Parsed to integer minor units (paise/cents) using the
file's stated currency and decimal convention; rows whose amount
fails to parse are excluded from matching and counted in the
report (never silently dropped). Amount equality is exact in minor
units. DET-2's near-amount path allows a difference of at most
0.5% *and* at most one minor-unit-digit transposition pattern is
not assumed — near-amount pairs are FLAG tier only (see
DETECTION_CLASSES.md); BLOCK requires exact amounts.

**Invoice numbers.** Normalised by: Unicode NFKC, uppercase,
removal of spaces, hyphens, slashes and dots, stripping of leading
zeros (but a number that is *all* zeros keeps one), and removal of
a single leading alphabetic prefix **only if** the same vendor's
other numbers show that prefix is a series marker (e.g. `INV-1042`
vs `1042` within one vendor). The raw number is always shown in
evidence next to the normalised one. Edit distance for DET-2 is
Levenshtein on the normalised strings; distance ≤1 qualifies, plus
the prefix/suffix-extension case (one normalised number a strict
prefix of the other, length difference ≤3).

**Dates.** Parsed against the mapping file's declared format(s);
ambiguous dates (both DD/MM and MM/DD parse) are resolved by the
declared format only, and rows that still fail are excluded and
counted. Windows: DET-2 date delta ≤7 days (invoice dates);
DET-3 same-day or rolling 7-day windows; DET-4 change-to-payment
window 30 days. All windows are config, with these as defaults,
and the report prints the values used.

**Vendor identity resolution.** Deterministic, in strict order:
1. Equal tax ID (normalised: uppercase, separators removed) →
   same vendor.
2. Equal bank-account hash → same vendor.
3. Equal normalised name (NFKC, case-folded, punctuation and
   legal-suffix tokens — LTD, PVT, LLP, INC, LLC, GMBH — removed,
   whitespace collapsed) → same vendor.
4. Fuzzy name: token-set ratio ≥ 0.92 **and** a shared secondary
   signal (same email domain, same phone, same city token) →
   *candidate* resolution: used by DET-5 as a finding, used by
   DET-1/DET-2 only at FLAG tier. A candidate resolution never
   carries a BLOCK on its own.
Resolution is computed once, recorded as a table in the report
appendix (vendor keys → resolved vendor, with the rule that
resolved each), and never learned or adjusted at runtime.

## Detection engine

One pass per class over the normalised tables, classes independent
of each other (a class's abstain never silences another class).
Tiering is per-finding, by the class rules in
DETECTION_CLASSES.md — code, not model. Every finding object
carries: class, tier, rows, normalised keys, scores/distances,
counter-evidence checked, config values used, and the money at
risk (sum of the at-risk rows, in file currency). Findings sort by
tier, then money at risk descending, then first row number — so
reports are stable and diffable between runs.

## The offline CSV path (free core)

`apshield scan <folder>` reads the mapped CSVs from a local folder,
runs ingest → detect, and writes a report (text + JSON) locally.
No account, no key, no network, no writes outside the report path.
Exit codes mirror the portfolio convention: 0 = ran, no BLOCK-tier
findings; 1 = BLOCK-tier findings present; 2 = ran with NOT COVERED
classes (coverage gaps are a result, not a footnote); 3 = could not
run (missing/failed input). A CI-style gate is therefore possible
for firms that export on a schedule, without any integration.

## The paid monitoring layer (designed, phase 4)

- **Connector (Tally first, SPEC.md §6):** scheduled read of
  payables + vendor-master changes via Tally's export/XML gateway
  on the customer's own network. Read-only credentials; AP Shield
  holds no payment capability in the ERP, by design and by
  permission scope requested.
- **Pre-run check:** detection runs against the proposed payment
  run before it executes; BLOCK-tier findings create hold
  recommendations in AP Shield's own queue — the payment itself is
  released or rejected by the named human *in the ERP*, and AP
  Shield records the decision, decider, and timestamp as the audit
  trail.
- **Verification workflow:** DET-4 holds clear only against a
  verification record: verifier name, channel (call to number on
  file / vendor portal / in-person), and timestamp, entered by the
  customer. AP Shield supplies the script and the checklist; it
  never performs the verification itself and never accepts an
  email reply as verification.
- **Hosted vs on-prem:** finance data sensitivity argues for the
  monitoring agent running on the customer's network with only
  anonymised aggregate telemetry (counts, tiers, decision outcomes)
  leaving — the hosted layer sells the console, the audit trail,
  and multi-entity rollup, not custody of raw payables. This is a
  designed constraint, restated in MONETIZATION.md's preconditions.

## Where an LLM may appear (opt-in only)

Per SPEC.md §5 rule 6: with explicit opt-in (free tier / local
model only), a model may draft the plain-language summary of a
finding for a non-finance reader, draft the vendor-verification
call script, or draft the digest email. Drafts are labelled as
drafts and sent by humans. A model never sees a finding before the
deterministic engine produces it, never sets or changes a tier,
and can add a flag for human review but never clear or soften a
deterministic finding. A run with no model configured produces
identical findings, tiers, and totals — only the prose differs.

## Repo layout (planned, nothing built yet)

```
apshield/
  ingest/        CSV mapping, parsing, masking
  normalise/     amounts, invoice numbers, dates (rules above)
  resolve/       vendor identity resolution + resolution table
  detect/        one module per class: exact_dup, fuzzy_dup,
                 split_invoice, bank_change, vendor_master,
                 anomalies, bec_signals
  report/        text + JSON report, evidence bundles
  cli.py         scan (free core); monitor (paid layer, later)
benchmarks/      corpus generator + runner (see BENCHMARK.md)
tests/           unit + adversarial suites
```

## Approvals

Local building needs none. Any push, publication, pilot outreach,
or pricing action is public-facing → Rakshit's go-ahead first, with
the approval count stated beforehand. The commercial
layer stays designed-only throughout.
