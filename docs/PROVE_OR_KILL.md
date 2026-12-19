# Prove-or-kill test — AP Shield (from the 2026-12-19 research)

The research's verdict was conditional: AP Shield survives *if and
only if* the narrow wedge finds real money in real payables. This
test is that condition, made operational. It is deliberately the
cheapest possible shape: the free scanner is both the product's
wedge and the test instrument, so a kill verdict costs one CLI and
three conversations — not a platform.

## The test

1. **Build the phase-1 scanner** (SPEC.md §7): DET-1, DET-2,
   DET-5, DET-6 over CSV exports, offline, evidence-bundled
   reports. It must pass the docs/BENCHMARK.md bars first — a
   scanner that false-blocks synthetic clean books does not go
   near a real firm.
2. **Recruit 3 pilot firms** in the target segment (100–2,000
   staff, ~1,000+ invoices/month, at least one on Tally — the
   ERP-first pick — the others on any system, since the scanner is
   CSV-agnostic). Channels: chartered-accountant firms (one CA
   carries many clients and sees the pattern across all of them),
   accountant communities, direct asks to finance heads in the
   builder's network. Recruitment is public-facing → drafted
   locally, sent only on Rakshit's go-ahead, approval count stated.
   No advertising, no paid promotion (H-1B gate).
3. **Each firm runs the scanner itself**, on its own machine, on
   its last 12 months of payables exports. AP Shield's side never
   receives the firm's data — not "for privacy," but *at all*:
   there is no upload path in the tool. The firm reports back only
   aggregate numbers it chooses to share: invoice count, total
   spend in the window, number of duplicate clusters, total money
   at risk, and its own judgement on the top findings (real
   duplicate / legitimate / unsure).
4. **The price probe**, asked plainly after the firm has seen its
   own numbers: "If this ran before every payment run — duplicates
   and bank-detail changes checked, holds with evidence, this
   report every month — would you pay $499/month for it?" The
   answer, the amount they'd counter with (INR answers recorded
   as given, not converted away), and the reason are recorded
   verbatim. This is a question, not a pitch: no prices are live,
   nothing is for sale (H-1B gate), and the firm is told so.

## Kill criteria (any one kills)

- **The money isn't there:** median money-at-risk across the 3
  firms is **< 0.3% of the firm's scanned spend** (the research's
  threshold). Below that, duplicates are a rounding error the
  firm's existing process already absorbs, and no monitoring fee
  survives contact with a CFO.
- **The money is there but nobody pays:** **0 of 3** firms say
  they would pay $499/mo (or an INR equivalent they name as
  equivalent) for continuous monitoring — the research's second
  threshold. Found money that firms won't pay to keep finding is
  a beloved free tool, not a business, and the plan says so in
  advance.
- **The findings don't survive human review:** if, across firms,
  the majority of the scanner's top BLOCK-tier findings are judged
  *legitimate* by the firms' own finance people, the benchmark's
  synthetic bars failed to predict the real world — the detection
  claim is killed (not just the business), the failure cases are
  written up, and the classes involved are pulled or demoted
  before any further firm sees the tool.

Kill means: stop AP Shield as build #3's lead shape, write the
anatomy (which leg failed — no money / no payer / no precision —
they have different lessons), and carry it into the next build
decision. Per the standing failure rule, no direction closes on
"it failed" without the anatomy and at least one new experiment.

## Prove criteria (all required for a full prove)

- **Money:** median money-at-risk ≥ 0.3% of scanned spend, **and**
  at least one firm with ≥ $5,000 (or ₹ equivalent) in duplicate
  rows found — a percentage alone can hide trivial absolutes at
  small spend.
- **Payer:** at least **2 of 3** firms say they would pay for
  continuous monitoring at the probed price (or name a price
  within 2× of it that still clears the MONETIZATION.md floor
  economics — the exact answer is recorded, not rounded into a
  yes).
- **Pull for the continuous half:** at least one firm asks for the
  *monitoring* unprompted — "can this run before every payment
  run?" rather than "nice report" — because a one-off cleanup scan
  is a feature (and a free one); the recurring pre-payment check
  is the product. A test that proves the scan but finds no pull
  for monitoring is recorded as a **partial prove**: the scanner
  stays as a free portfolio tool, the paid layer is not built on
  it, and that is stated plainly.

## What we record per firm (aggregates only, with permission)

System used (ERP + version), invoice count and spend in window,
clusters by class and tier, money at risk, the firm's judgement on
its top findings, bank-change coverage (did the export even carry
change history — the DET-4 coverage question is itself a research
result), would-pay answer + amount + reason, and any pattern the
firm's finance head named that the scanner missed (missed-pattern
reports are the highest-value output of the whole pilot).

## Cost

Near zero: a stdlib CLI, local runs, three conversations. No paid
API keys, no data custody, no infrastructure. The expensive
version of this test — building the Tally connector and the
monitoring layer first — is exactly what this test exists to
avoid paying for on a guess.
