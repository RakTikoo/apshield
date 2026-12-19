# The Detection Classes — v0.1 spec

Selection rule: a class qualifies only if (a) it answers a real,
recurring payables loss pattern, (b) its firing condition is
*mechanical* — statable exactly, over the exported rows, with no
judgement call hidden inside — and (c) every firing can be
*evidenced*: the report shows the rows, the normalised keys, and
the scores, so a finance person can re-derive the finding by hand
and overrule it in seconds. A pattern that fails (b) or (c) is
flag-only at best, forever, unless a future spec re-qualifies it.

**The two tiers (apply to every class):**

- **BLOCK tier** — the finding is strong enough to recommend
  holding the payment until a named human clears it. Reserved for
  patterns where the legitimate explanation is rare *and* cheap to
  confirm (an exact duplicate, an unverified bank-detail change).
- **FLAG tier** — the finding goes to a review digest. It never
  holds a payment, never interrupts a payment run. Statistical and
  intent-adjacent patterns live here permanently.

**The evidence rule (applies to every class):** a finding exists
only as its evidence bundle — the source rows (file + row number),
the normalised values that matched, the rule and thresholds that
fired, and the counter-evidence considered (e.g. differing PO
numbers, differing service periods). A finding that cannot print
its bundle does not fire. And a class whose required inputs are
absent from the export **abstains and reports NOT COVERED** for
that class — the report lists what input would cover it. Not
covered is a first-class outcome, never silently read as clean.

**The wording rule (applies to every class):** findings name
patterns and rows. "Invoice 1042 from vendor V appears twice with
the same normalised number and amount" is a finding. "Vendor V is
committing fraud" is never printed, by any class, at any tier.
Duplicates are usually clerical; bank swaps are usually attacks on
the *vendor's* mailbox, not by the vendor. The language keeps both
truths intact.

Vendor identity resolution and invoice normalisation are defined
exactly in docs/ARCHITECTURE.md; classes below reference them as
*resolved vendor* and *normalised invoice number*.

---

## DET-1 — Exact duplicate invoice

- **Detects:** the same invoice entered (and potentially payable)
  more than once: two or more payable rows with the same resolved
  vendor and the same normalised invoice number.
- **Tier:** BLOCK (for the later occurrences; the first occurrence
  is the reference row and is never itself held).
- **Preconditions:** vendor identity resolved at the tax-ID or
  bank-account level, or at normalised-name level with no competing
  resolution (an unresolved vendor match demotes the finding to
  FLAG — a same-number match across two *different* real vendors is
  the classic false positive, since invoice numbers are only unique
  per vendor); invoice numbers present and non-empty on all rows in
  the cluster.
- **Evidence produced:** all rows in the cluster (file, row, raw
  invoice number, normalised number, amount, date, status incl.
  already-paid), the resolved-vendor evidence, and the cluster
  total — the money at risk is the sum of the later occurrences
  that are unpaid or paid within the scan window, stated exactly.
- **Abstain / not covered:** invoice-number column absent or blank
  on >5% of rows → the class reports degraded coverage with the
  blank rate, and same-number matches on blank keys never fire;
  rows already voided / credit-noted in the export are excluded
  from the cluster and listed as counter-evidence instead.

## DET-2 — Fuzzy duplicate (same payment, different paperwork)

- **Detects:** the same real-world invoice arriving twice with
  *different* invoice numbers or slightly different amounts — the
  re-sent PDF keyed with a typo'd number, the vendor's copy and the
  emailed copy both entered, the number re-keyed with an O for a 0.
- **Tier:** BLOCK only when *all* of: same resolved vendor, amounts
  equal to the minor unit, dates within 7 days, and invoice numbers
  at edit distance ≤1 after normalisation (or one a prefix/suffix
  extension of the other). Anything weaker is FLAG.
- **Preconditions:** resolved vendor (as DET-1); the pair is not
  explained by a legitimate recurrence pattern — see the abstains,
  which are this class's real design.
- **Evidence produced:** both rows in full, the two raw numbers and
  their edit distance, the amount and date deltas, and the
  recurrence check that was run (below) with its result.
- **Abstain (the must-NOT-flag set, enforced here and in the
  benchmark):**
  - *Recurring equal payments* — rent, retainers, subscriptions,
    salaries-as-invoices: same vendor, same amount, dates spaced at
    a regular period (≥25 days apart, or matching a monthly/weekly
    cadence across ≥3 occurrences) → not a duplicate pair; the pair
    is suppressed and the recurrence is recorded as the reason.
  - *Partial payments* — two rows whose amounts sum to a third
    row's amount, or that share a PO / invoice reference with
    part-payment markers → one invoice being paid in parts is not
    two invoices.
  - *Distinct service periods* — rows carrying different period
    coverage (from/to dates or period labels in the export) never
    pair, even at equal amounts.
  - *Credit-note pairs* — a row and its reversing credit note are
    counter-evidence, not a cluster.

## DET-3 — Split-invoice evasion

- **Detects:** one purchase broken into several invoices that each
  sit under an approval threshold — deliberately (to dodge the
  approver) or clerically. The pattern: same resolved vendor, same
  day or rolling 7-day window, amounts summing to just over a known
  threshold, each individual amount just under it; or the same PO /
  delivery split across invoices with sequential numbers.
- **Tier:** FLAG. Always. Splitting has legitimate causes
  (partial deliveries, staged billing) too often to hold a payment
  on; the finding's job is to put the aggregate in front of the
  approver whose threshold was routed around.
- **Preconditions:** the firm's approval thresholds are configured
  (the class cannot fire on a guessed threshold — defaults are
  shipped as *suggestions the firm confirms*, and the report names
  the threshold used); ≥3 invoices in the window, or 2 invoices
  sharing a PO whose combined amount crosses the threshold.
- **Evidence produced:** the cluster rows, the window, the
  threshold, the aggregate, and each amount's distance under the
  threshold.
- **Abstain / not covered:** no threshold configured → NOT COVERED
  (the class says so and asks for the number); staged-billing
  markers or distinct delivery references on every row → suppressed
  with the reason recorded.

## DET-4 — Bank-detail change without verification

- **Detects:** a vendor's bank account (account number, or
  IFSC/SWIFT/IBAN + account) changes in the vendor master, and a
  payment to the new details follows within the risk window
  (default 30 days) without a recorded out-of-band verification.
  This is the BEC loss shape: the change request usually arrives
  from a compromised or spoofed vendor mailbox, and the payment
  that follows is the loss.
- **Tier:** BLOCK — for payments to changed details that have no
  verification record. The hold lifts only on a recorded
  verification (SPEC.md §3 step 6), never on an email reply.
- **Preconditions:** the export (or connector) carries vendor-master
  change history — old value, new value, change date. Without it
  this class cannot run at all; see abstain.
- **Evidence produced:** the vendor, the masked old and new account
  identifiers (last 4 only — the report itself must not become a
  leak of full bank details), the change date and source if known,
  the payments to the new details inside the window, and the
  verification record's presence/absence.
- **Abstain / not covered:** no change history in the data → **NOT
  COVERED**, stated prominently (a CSV of invoices alone can never
  clear this class, and the report header says so whenever DET-4
  is uncovered — this is the class where silence would be most
  dangerous); change recorded *with* a verification record → no
  finding; a first-ever vendor with first-ever details is DET-5 /
  onboarding territory, not a "change."

## DET-5 — Duplicate vendor master

- **Detects:** two or more vendor records that resolve to the same
  real entity — "ABC Traders" and "A.B.C. Traders LLP" — the
  standing setup for duplicate payments (each master gets keyed
  independently, defeating per-vendor invoice-number checks) and
  for bank-detail confusion.
- **Tier:** FLAG for name-similarity-only matches; BLOCK-tier
  *evidence* when two masters share a bank account or a tax ID
  (GSTIN / PAN / VAT / EIN as the export carries) — that finding
  attaches to DET-1/DET-2 as vendor-resolution evidence and is
  reported as a master-data finding in its own right.
- **Preconditions:** vendor master export with at least name +
  one of (bank account, tax ID, email, phone) per record.
- **Evidence produced:** the records side by side, the shared
  identifiers (bank accounts masked to last 4), the name-similarity
  score, and the payables volume through each master in the window.
- **Abstain:** records sharing only a generic name token ("Global",
  "National", a city name) with no shared identifier and low name
  similarity → not reported at all (below the noise floor, recorded
  in the run's suppressed counts); legitimately distinct entities
  under one group (same parent, different tax IDs *and* different
  bank accounts) are reported FLAG with that counter-evidence
  attached, never merged by the tool — merging masters is a human
  act in the ERP, AP Shield only evidences it.

## DET-6 — Round-amount and statistical anomalies

- **Detects (flag-only, permanently):** round amounts above a
  configured size (real invoices are rarely exactly 50,000.00);
  amounts clustering just under approval thresholds across many
  invoices (the DET-3 pattern at population level); Benford's-law
  deviation on first digits across a vendor's invoices; weekend /
  holiday posting dates; duplicate *amounts* to one vendor at
  unusual frequency. Each is a population signal, weak alone.
- **Tier:** FLAG. Never BLOCK, at any threshold, in any phase —
  statistics describe populations, and a single round invoice is
  usually a contract milestone.
- **Preconditions:** enough rows for the statistic to mean anything
  (Benford: ≥200 invoices for the vendor or firm set; below that the
  sub-check reports NOT COVERED rather than a meaningless score).
- **Evidence produced:** the statistic, the population, the expected
  vs observed values, and the contributing rows for the top
  contributors only.
- **Abstain:** fixed-price contract vendors (retainers, rent, SaaS)
  are excluded from round-amount and Benford sub-checks — their
  amounts are round and regular *by contract*, and flagging them
  trains users to ignore the digest.

## DET-7 — BEC signals

- **Detects (flag-only, permanently, never auto-accuse):** the
  artefacts a business-email-compromise attempt leaves in the data
  AP Shield can see — a vendor's contact email domain changing to a
  lookalike (one character different from the domain on file), a
  remit-to name that differs from the vendor's legal name, bank
  details arriving from a domain that has never sent an invoice,
  first payment to a new vendor above a configured size within days
  of the vendor's creation.
- **Tier:** FLAG. These signals route to the DET-4 verification
  workflow ("verify out-of-band before paying"), never to an
  accusation and never to an automatic block on their own; combined
  with an unverified DET-4 change, they are attached as supporting
  evidence to that BLOCK finding.
- **Preconditions:** the export carries vendor contact/remit fields.
  In a plain invoice CSV most of these fields do not exist — the
  class then reports NOT COVERED, and the report says plainly that
  BEC defence in CSV-only mode rests on DET-4's change discipline,
  not on signal detection.
- **Evidence produced:** the field before and after, the lookalike
  distance for domains, the source rows.
- **Abstain:** a domain change accompanied by a recorded
  verification (same record DET-4 uses) → no finding; free-mail
  domains (gmail.com etc.) are never treated as lookalikes of
  themselves — many small vendors legitimately use them, and the
  class records that as a known blind spot rather than flagging
  half the vendor master.

---

## Explicitly out of scope (never detected by this product)

- **Invoice-content fraud** — whether the goods arrived, whether
  the work was done, whether the price was fair. AP Shield sees
  rows, not warehouses; three-way match exceptions belong to the
  ERP/AP suite, and AP Shield's claims never borrow them.
- **Employee intent.** A duplicate keyed by a tired clerk and a
  duplicate keyed by a thief produce the same rows. AP Shield
  reports rows. What they mean about a person is a human's call,
  in a room AP Shield is not in.
- **Sanctions / watchlist screening** — a different data product
  with legal-list obligations; not a detection class here, and no
  report may imply it was performed.
- **Tax correctness** (GST/VAT treatment, TDS, withholding) —
  the accounting system's and the CA's ground; the scanner's
  totals are money-at-risk on duplicate patterns, not tax advice.
