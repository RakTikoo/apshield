# Monetization plan — designed now, switched on later

**Status: DESIGN ONLY. Nothing is charged, advertised, or sold while
the H-1B gate is on. The switch-on point is after the move to India
(Feb–Mar 2027), with the business set up there first.**

## The split (open core)

| Free forever (MIT, this repo) | Paid later (hosted/connected layer, separate) |
|---|---|
| The scanner: all detection classes over CSV exports, offline, unlimited local runs on your own books | Continuous monitoring: connector to the firm's ERP (Tally first, NetSuite second), detection before every payment run, hold queue with evidence |
| The benchmark corpus + generator and the published results | Bank-detail-change verification workflow: verification records, out-of-band checklists, re-verification on every change |
| Community-contributed export mappings (new ERP CSV shapes) and detection patterns | Multi-entity / multi-client console: groups rolling up entities; CA firms running checks across their client book |
| | The labelled outcome dataset service (threshold packs per industry, tuned from confirmed human decisions) and priority support |

Why this split works with MIT: nobody pays for the code — they can
read it. They pay for (1) the *continuous* work — checking every
invoice before every payment run, forever, is a service, not a
download; (2) the *integration* — the connector, the hold queue, the
audit trail living where the finance team works; and (3) the
verification record — a bank-detail change verified once, properly,
is an asset a one-off scan cannot produce. Same Postman shape as the
portfolio's other builds; the shared hosted/billing chassis from
FabReady is reused.

## Pricing (designed; from the 2026-12-19 research anchors)

Anchors: BILL at **$49/user/mo** is the AP-budget ceiling anchor for
a tool in this stack; Tipalti starts ~$99/mo; enterprise suites
(Coupa, Stampli, Medius) are quote-only enterprise — the mid-market
gap under them is the business. Support-agent commodity pricing
($1–2 per resolution) is the cautionary anchor: AP Shield's unit is
not a conversation, it is a *prevented loss*, and the pricing is
built on the invoice stream, not on seats alone.

- **Hybrid: floor + per-invoice meter.** Designed floor **$499/mo**
  per entity (the prove-or-kill price probe tests exactly this
  number), including the first 1,000 invoices screened per month;
  **$0.50–$1.50 per invoice** beyond that, tiered by volume. The
  floor buys the finance team certainty; the meter keeps small
  firms in and lets large streams pay for the value they get.
  Every tier sits under the BILL per-user ceiling for a typical
  5–10-person finance team — stated as a design constraint, checked
  at switch-on against then-current prices.
- **Outcome option (designed, capped):** for the historical
  recovery scan (12–24 months of past payables), a 5–10% share of
  *confirmed* duplicates found, capped — the recovery-audit shape
  finance already understands (audit firms have taken % of findings
  for decades, per the research). Offered only on findings the
  firm's own people confirm; never on unconfirmed flags.
- **INR pricing for the Tally segment** is set at switch-on from the
  pilot's recorded price-probe answers, not by converting the USD
  floor — the research's own model tension (below) is resolved
  with pilot data or not at all.
- **Free for the scanner, forever, and for firms under ~200
  invoices/month in the monitoring beta** — the free core is the
  distribution engine and the CA channel's gift to hand out; it is
  not lost revenue.

## The honest tension in the research's model (recorded, not smoothed)

The research models 300 customers × ~$10.8k/yr ≈ $3.2M ARR, and
$16M at 1,500 customers. Two of its own inputs pull against each
other, and this plan keeps both visible: (i) the wedge pick is
**Tally-first** (SPEC.md §6), whose segment anchors far below
$499/mo — TallyPrime itself is ~₹18,000/yr — so early Tally revenue
likely lands at a fraction of the modelled ARPA and needs
correspondingly more customers; (ii) the modelled meter (~$400/mo
at ~800 invoices/mo) assumes a stream slightly *below* the
segment's own stated floor of ~1,000 invoices/mo, so the meter
input is conservative while the floor input is optimistic. Net:
the $3.2M shape is credible for a *mixed* book (US/NetSuite
entities at the USD floor + a larger Tally base at INR pricing),
not for either segment alone at the stated numbers. The pilot's
price probe exists precisely to replace these assumptions with
answers before anything is built on them.

## Surviving Ramp (the named threat, answered head-on)

Ramp gives AP away free. The research names this as the main
threat; the survival argument has four legs, each falsifiable:

1. **Ramp's free AP is a card bundle, not a product.** Ramp earns
   on interchange; AP is free *to Ramp card customers*, in the US,
   on Ramp's rails. A firm whose spend is bank transfers, whose
   books are in Tally, or whose entity is outside the US card
   system is not in that bundle's path today. AP Shield's first
   segment (Tally mid-market) is one Ramp does not serve at all.
2. **ERP-neutral evidence, not spend features.** AP Shield's
   deliverable is an audit-grade evidence trail — the finding, the
   rows, the human decision — that survives changing ERPs, banks,
   or card programmes. A bundle feature optimised for its own
   rails does not produce a neutral record a firm's auditors and
   CA can rely on across systems.
3. **The budget is the finance team's, not the card programme's.**
   Duplicate recovery and fraud prevention are Controller/CFO
   budget lines with their own history (recovery audits predate
   cards-as-distribution by decades). AP Shield sells to the
   person who owns the loss.
4. **The verification asset compounds outside any bundle.** Bank
   -detail changes verified out-of-band, recorded once and reused,
   become a dataset no single-rail bundle assembles across its
   competitors' rails.

If leg 1 collapses — Ramp (or an ERP vendor) ships free,
ERP-neutral duplicate + bank-change verification into the Tally
segment — the honest fallback is the portfolio pattern: a beloved
free scanner that feeds the other builds' reputation, and the
paid layer is not built. That is stated now, not discovered later.

## Switch-on preconditions (A8-style; all must exist in writing first)

1. **Blocked-payment liability review.** A hold recommendation
   that delays a legitimate payment (payroll-adjacent vendors,
   tax authorities, a supplier who then stops shipment) creates
   real-world harm with AP Shield's name on the recommendation.
   What AP Shield is and is not liable for — as a flagging tool
   whose customer decides — must be reviewed, written into terms,
   and priced (insurance costed) before the first paid hold is
   issued. The free scanner's report-only posture is not a
   substitute for this review once monitoring holds payments.
2. **Audit-trail requirements.** The decision record (finding,
   evidence bundle, decider, decision, timestamp, verification
   records) must be tamper-evident, exportable in a form the
   firm's auditors and CA accept, and retained for the period
   Indian and (for NetSuite entities) US audit practice requires.
   If the trail would not survive an auditor's questions, the
   paid layer's core claim — evidence — is void; this is a launch
   gate, not a feature.
3. **Data-custody posture.** The monitoring agent runs on the
   customer's network; raw payables do not leave it. What aggregate
   telemetry the hosted console receives (counts, tiers, outcomes —
   never rows, never vendor bank details) is enumerated in writing
   before switch-on, and a customer can run with telemetry off and
   lose only the rollup, never the detection.
4. **False-block incident process.** A named process for a wrong
   BLOCK-tier hold: how the customer reaches a human, how fast
   thresholds are reviewed, and how the incident enters the
   labelled dataset. Approval fatigue is the twin risk — holds
   must be rare and high-precision (BENCHMARK.md's ≥99% BLOCK
   precision bar) or finance teams will rubber-stamp releases and
   the product becomes theatre; the tiering design is part of
   this precondition.
5. **Free-tier cost cap.** The free scanner costs nothing to serve
   (offline, local) — by design; any hosted free tier (report
   sharing, CA console trial) carries a hard cost ceiling and
   abuse limits set before launch.

## Timeline

1. **Now → India move:** build the scanner, run the benchmark,
   run the prove-or-kill pilot (free), waitlist only. No prices
   shown publicly, no payment links, no sales.
2. **Switch-on (post-move, entity + payment rails in place):**
   Tally monitoring launches first (the proven wedge's segment),
   INR + USD pricing set from pilot data, on the shared portfolio
   chassis; costs bought at India pricing where offered.
3. **After first paying cohort:** NetSuite connector, CA
   multi-client console, recovery-scan outcome option.
