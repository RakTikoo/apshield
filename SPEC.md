# AP Shield — Spec v0.1 (2026-12-19)

## 1. What it is

AP Shield is an agent that sits *before* payment in a company's
accounts-payable flow and stops the two losses finance teams already
know they have but cannot watch for by hand: **duplicate payments**
(the same invoice paid twice, under the same or a slightly different
number) and **fraudulent payments** (vendor bank-detail swaps and
BEC-style fake invoices that route a real payment to the wrong
account).

It does this the way the portfolio's other builds do their work:
a deterministic core, findings with evidence, and a human who makes
the final call. AP Shield **never pays anything, never approves
anything, and never releases a payment.** It flags, it assembles the
evidence, and — in the paid monitoring layer — it places a *hold
recommendation* that a named human at the customer confirms or
releases. The strongest sentence AP Shield is allowed to print is
"this payment matches pattern X; here is the evidence; a human
should decide before it goes out." It never prints "this vendor is
a fraudster": patterns are flagged, people are not accused.

Grounding: the 2026-12-19 adversarial idea research
(`~/workspace/research_notes/agentic-product-ideas-adversarial-20261219-2102/report.md`,
idea #4, shortlist #1 — SURVIVES, conditional on the narrow wedge).
The research's conditions are adopted as spec constraints, not
aspirations:

- **Narrow wedge first.** One measurable job — duplicate detection
  plus vendor bank-detail-change detection — before any 3-way-match
  or approval-workflow ambition.
- **One ERP first** for the paid monitoring layer (see §6 for the
  pick and its reasoning). The free core is ERP-agnostic by
  construction (CSV in, report out).
- **The free scanner is the prove-or-kill test** (see
  docs/PROVE_OR_KILL.md). If the scanner does not find real money
  in real firms' payables, the product does not get built further.

## 2. The wedge: the free offline duplicate scan

A firm exports its payables — invoices, payments, vendor master —
from whatever accounting system it runs (Tally, QuickBooks, Sage,
NetSuite, SAP B1, a spreadsheet; the export shape differs, the
columns do not, much) into CSV files. The AP Shield scanner runs
**entirely on the firm's own machine, offline**, and produces a
report:

- every detected duplicate cluster, with the exact rows, the
  normalised keys that matched, and the similarity evidence
  (docs/DETECTION_CLASSES.md);
- split-invoice clusters that aggregate suspiciously under an
  approval threshold;
- vendor-master duplicates — two vendor records that resolve to the
  same real entity, the setup that makes duplicate payment easy;
- bank-detail changes that were followed quickly by a payment, where
  the export carries change history;
- the total money at risk, in the firm's own currency, stated as
  "amount on rows matching duplicate patterns," never as "fraud
  found."

The scanner asks for nothing back: no account, no upload, no phone
home. A firm that never pays us still keeps its report. That is
deliberate — finance data is among the most sensitive data a company
has, the scanner's privacy posture (§5) is the recruitment pitch,
and the scan results (aggregate counts only, shared voluntarily by
pilot firms) are the prove-or-kill evidence.

## 3. Workflow (paid monitoring layer, designed; phases in §7)

1. **Ingest** — payables, payments, and vendor-master changes arrive
   from the one supported ERP (connector) or from scheduled CSV
   drops. Read-only. AP Shield never writes to the ERP's payment
   tables in v1 of the paid layer.
2. **Resolve** — vendor identity resolution and invoice
   normalisation (docs/ARCHITECTURE.md states the rules exactly).
   Every resolution is recorded so a finding can be re-derived by
   hand from the report alone.
3. **Detect** — the deterministic detection classes run over every
   new invoice and every vendor-master change, *before* the payment
   run, not after it.
4. **Hold + explain** — a block-tier finding raises a hold
   recommendation with the full evidence bundle: the matched rows,
   the rule that fired, the similarity scores, and what a legitimate
   version of this pattern looks like (so the human can clear it
   fast when it is one). Flag-tier findings go to a digest, never
   block a run.
5. **Human decides** — a named person at the customer releases or
   rejects the payment in their own system. AP Shield records the
   decision and the decider; that record is the audit trail and,
   over time, the labelled dataset (§8).
6. **Verify bank-detail changes out-of-band** — a bank-detail change
   is not considered verified because someone replied to an email.
   The workflow requires confirmation through a channel that
   predates the change request (a phone call to the number already
   on file, a confirmation inside the vendor portal) and records who
   verified, how, and when. Until then, payments to the new details
   stay hold-recommended.

## 4. What it is not

- **Not a payment system.** It moves no money, holds no funds, and
  has no credentials that could. This is a safety boundary and a
  regulatory one: the moment it could pay, it becomes a different
  company with different licences and different liability.
- **Not an AP automation suite.** It does not do invoice capture /
  OCR, PO matching as a headline feature, approvals routing, or
  payment execution — BILL, Tipalti, Stampli and the ERPs themselves
  own that ground, and the research is explicit that competing there
  is the contested lane. AP Shield's job is the narrow pre-payment
  check with provable money value.
- **Not a fraud oracle.** Duplicate patterns are mechanical and
  provable from the rows. Fraud *intent* is not detectable from a
  CSV, and AP Shield never claims it: BEC signals are flag-only,
  stated as signals, with the evidence shown (DET-7).
- **Not a recovery-audit service.** The research names the services
  trap explicitly (MEDIUM-HIGH for this idea): the moment "we'll
  review your payables for you" becomes the offer, this is a
  consultancy with a website. The agent flags and evidences; the
  human at the customer approves. No services arm, at any phase.
- **Not a general ledger auditor.** It watches the payables stream
  and the vendor master. It does not opine on the books.

## 5. Safety and privacy boundary (the product's core claim)

1. **It never pays, approves, or releases.** Every block is a
   recommendation; every release is a named human's act in the
   customer's own system. There is no code path — in the free core
   or the paid layer — by which AP Shield moves money.
2. **Offline-first, data stays home.** The free core runs fully
   offline on the customer's machine and transmits nothing: no
   telemetry, no licence check, no crash upload. Finance data leaving
   the machine is the one unforgivable failure for this product —
   worse than a missed duplicate — so the free core has no network
   code at all, matching SkillScan's zero-egress discipline.
3. **Evidence or silence.** Every finding carries its evidence
   bundle (rows, keys, scores, rule). A class whose inputs are
   missing (e.g. no bank-change history in the export) does not
   guess and does not report "clean" — it reports **not covered**,
   naming the missing input. Silence is never dressed as safety.
4. **No accusations.** Findings name patterns and rows, never
   people. Language is "matches the duplicate pattern," never
   "fraudulent vendor." A false accusation against a real vendor is
   a harm this product can do even when it moves no money; the
   wording rules are part of the spec, not copy polish.
5. **False blocks are the trust budget.** A block-tier false
   positive costs an AP team real time and real vendor goodwill.
   The benchmark (docs/BENCHMARK.md) therefore sets the block tier's
   bar on the must-NOT-flag set (recurring rent, retainers, partial
   payments) as strictly as the detection bars.
6. **The LLM never decides.** Per the portfolio demarcation: an
   LLM may draft the plain-language explanation of a finding or the
   vendor-verification script — clearly labelled, human-sent. It
   never classifies a finding, never sets a tier, and can add or
   raise a flag but never clear or soften a deterministic one.
7. **No paid API keys.** Free tiers or local models only; a run
   with no model configured produces identical findings.

## 6. ERP-first pick: Tally (paid layer), CSV for everyone (free core)

The research left the first paid connector as "Tally or NetSuite."
The pick is **Tally**, for stated reasons:

- **Underserved base.** Tally (TallyPrime) is the default accounting
  system for an enormous installed base of Indian and India-linked
  SMB/mid-market firms — exactly the segment US AP vendors (BILL,
  Ramp, Tipalti, Vic.ai) do not serve at all. NetSuite's mid-market,
  by contrast, is the lane Coupa, Medius and Vic.ai already sell
  into, and it is Oracle's home turf: NetSuite can bundle
  bank-detail verification into its own payments stack and controls
  the partner/app channel we'd depend on.
- **Builder position.** At switch-on the builder is India-based:
  IST support hours, INR pricing, and the chartered-accountant (CA)
  channel — the firms' own accountants, who run Tally all day — are
  reachable in a way they are not for a US ERP. The research names
  this India-cost/position advantage explicitly.
- **Standardised exports.** Tally's day-book / ledger exports are
  uniform enough that the free scanner's CSV mapping is written
  once, not per customer — the wedge and the first connector share
  one data shape.

The honest costs of the pick, recorded now so they cannot be
discovered later and called surprises: Indian SMB price anchors are
far below US mid-market (TallyPrime itself costs roughly
₹18,000/year), so the $499/mo kill-test threshold is a *global*
mid-market number and Tally-first revenue will likely need INR
pricing well under it, with volume making up the difference — the
revenue model in docs/MONETIZATION.md is stated with that tension
visible, not smoothed over. And Tally shops' vendor-master hygiene
is typically weaker (more duplicate masters), which raises both the
detection value and the identity-resolution difficulty. NetSuite is
the designed *second* connector, where the US mid-market pricing
anchor applies.

## 7. Phases

- **Phase 0 (this spec):** spec, detection classes, architecture,
  benchmark plan, prove-or-kill, monetisation design, feature list.
  Nothing built.
- **Phase 1 — the free scanner:** CLI over CSV exports; DET-1
  (exact duplicate), DET-2 (fuzzy duplicate), DET-5 (duplicate
  vendor master), DET-6 (statistical flags, flag-only). Report with
  evidence bundles and money-at-risk totals. Offline, stdlib-only,
  deterministic. This phase is also the prove-or-kill vehicle.
- **Phase 2 — benchmark + prove-or-kill:** generated corpus run
  (docs/BENCHMARK.md bars must pass before any pilot), then the
  3-firm pilot (docs/PROVE_OR_KILL.md). A kill verdict ends the
  build here, cheaply, by design.
- **Phase 3 — the change-history classes:** DET-4 (bank-detail
  change) and DET-3 (split invoices) at full strength, DET-7 (BEC
  signals) where the data exists — these need change history and
  thresholds a plain invoice CSV may not carry, so they land after
  the wedge is proven, with their not-covered reporting intact.
- **Phase 4 — paid monitoring (design only until switch-on):**
  Tally connector, pre-payment-run checks, hold recommendations,
  out-of-band verification workflow, decision audit trail. NetSuite
  connector second. Hosted layer per docs/MONETIZATION.md; H-1B
  gate: designed now, switched on only after the India move.

## 8. Moat (what compounds)

The labelled outcome dataset: every finding, the evidence shown,
and the customer's human decision (real duplicate / legitimate /
fraud stopped) — workflow-generated labels no scraper can copy,
which tune thresholds per industry without ever letting a model
decide. The vendor-verification network effect is the later asset:
bank-detail changes verified once, out-of-band, become cheaper to
verify for every other customer paying the same vendor (the shape
payment-verification networks monetise) — designed, not claimed,
and it only exists if the monitoring layer earns the volume. ERP
neutrality is the structural position against Ramp (§9 of
MONETIZATION.md): AP Shield's customer is the finance team, not the
card programme.

## 9. Users

- **Primary:** Controller / AP manager / finance head at a
  100–2,000-staff firm processing roughly 1,000–20,000 invoices a
  month — large enough that no human reads every invoice, small
  enough that it has no dedicated payments-fraud team and no
  enterprise AP suite.
- **Channel:** the firm's chartered accountant / accounting firm,
  who sees the same duplicate patterns across many clients and is
  the natural carrier of a free scanner (the CA multi-client shape
  is on the feature list as a hosted-layer item).
- **Not the user:** enterprises on Coupa/Tipalti already (served,
  contested), micro-firms paying dozens of invoices a month by hand
  (no volume, no budget — a funnel, not a payer, per the research's
  standing warning).

## 10. Quality bar

SkillScan standard, per Rakshit's standing direction: public
benchmark against the best existing alternatives, adversarial
corpora (split invoices engineered to evade, near-miss legitimate
pairs that must NOT be flagged), correctness before features, our
own measured numbers only, nothing false claimed — and for this
product, nothing false *blocked* on the clean control set.
