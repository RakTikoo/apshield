# AP Shield — Expansive Feature List (2026-12-19)

Written under Rakshit's standing directive (2026-12-19): every
agentic product carries an **expansive** feature list aimed at a real
product/company — and every item must name the concrete user pain it
removes. An item that cannot name its pain is cut or marked
**speculative**. Breadth is the goal; usefulness is the filter.

Phases: **next** (phase 1–2: the free scanner + benchmark + pilot) ·
**later** (designed, sequenced after the wedge proves) · **built-local**
(built, running on the firm's own machine in the free core's world —
not the hosted layer, nothing monetised) · **hosted-layer**
(paid layer, design only — H-1B gate: nothing monetised, advertised,
or launched now; switch-on only after the India move, and only when
the preconditions in docs/MONETIZATION.md are met) · **speculative**
(named, unproven, kept honest). Status as of 2026-12-19: the phase-1
scanner is built (the **next** items), and the local monitoring agent
is built (item 27, **built-local**); everything marked
**hosted-layer** remains design only.

Grounding: SPEC.md, docs/DETECTION_CLASSES.md, docs/ARCHITECTURE.md,
docs/BENCHMARK.md, docs/PROVE_OR_KILL.md, docs/MONETIZATION.md, and
the 2026-12-19 adversarial research (idea #4 / shortlist #1,
including its named threat — Ramp's free AP — and its services-trap
warning).

The hard rules stand over every item: **AP Shield never pays,
approves, or releases a payment**; the free core is offline and
transmits nothing; every finding carries evidence; findings name
patterns and rows, never people.

---

## 1. The free scanner (the wedge)

### 1. Offline CSV duplicate scan — **next**
- **Pain:** a finance head suspects duplicates are leaking money
  but cannot justify any purchase — or any data-sharing — to find
  out; every vendor who offers to check wants the books uploaded.
- **Why:** the scan runs entirely on the firm's own machine over a
  plain CSV export, no account, no network, and prints the money
  at risk with the rows that prove it. The privacy posture *is*
  the pitch, and the scan doubles as the prove-or-kill instrument.

### 2. Guided export mapping for the common systems — **next**
- **Pain:** "export to CSV" hides a dozen different column shapes;
  a wrong amount-column guess makes the whole report worthless
  and nobody notices until a number looks wrong in a meeting.
- **Why:** shipped, confirmed-on-first-run mappings for the
  common exports — Tally, QuickBooks Online and Zoho Books
  mappings ship today; Sage, NetSuite and SAP B1 are still to
  come — with the mapping printed in the report header so a wrong
  mapping is visible, not silent.

### 3. Money-at-risk summary in the firm's own currency — **next**
- **Pain:** a list of 40 duplicate pairs does not move a CFO; one
  number — "₹8.4 lakh / $61k sat on duplicate rows last year" —
  does, and it is the number the whole pilot decision turns on.
- **Why:** every report leads with at-risk totals by class and
  tier, computed only from evidenced rows, never extrapolated.

### 4. Coverage honesty header — **next**
- **Pain:** tools that silently skip a check teach users to trust
  a "clean" that never covered the dangerous class (bank-detail
  changes are invisible in a plain invoice CSV).
- **Why:** the report header lists every class as COVERED or NOT
  COVERED with the missing input named — a first-class outcome,
  not a footnote (SPEC.md §5 rule 3).

### 5. One-command scheduled re-scan (exit-code gate) — **next**
- **Pain:** a one-off cleanup decays within a quarter; duplicates
  are a flow, not a stock.
- **Why:** exit codes (0/1/2/3) let a firm that exports weekly run
  the scanner in its own scheduler and get paged only on BLOCK-tier
  findings — continuous value from the free core, no integration.

## 2. Detection coverage

### 6. DET-1 exact duplicates — **next**
- **Pain:** the same invoice keyed twice is the most common,
  most preventable AP loss, and entry-time ERP warnings miss the
  second entry when it arrives under a different vendor record.
- **Why:** same resolved vendor + same normalised invoice number,
  BLOCK tier for later occurrences, full cluster evidence.

### 7. DET-2 fuzzy duplicates — **next**
- **Pain:** real duplicates rarely match exactly — the re-sent PDF
  gets a typo'd number, an O becomes a 0, the emailed copy and the
  posted copy both get entered.
- **Why:** edit-distance and amount/date matching under strict
  BLOCK gates, with the must-NOT-flag set (rent, retainers,
  partials) enforced as abstains, not tuning.

### 8. DET-5 duplicate vendor masters — **next**
- **Pain:** "ABC Traders" vs "A.B.C. Traders LLP" quietly defeats
  every per-vendor check the ERP has; nobody owns master hygiene
  because nobody can see the duplicates.
- **Why:** resolution by tax ID, bank account, then name — with
  shared-bank-account matches surfaced as master-data findings a
  human can merge in minutes.

### 9. DET-6 statistical anomaly digest — **next**
- **Pain:** round-amount invoices and threshold-hugging patterns
  are invisible one row at a time and obvious in aggregate, but
  nobody has a free afternoon to aggregate them.
- **Why:** FLAG-only digest (round amounts, Benford, just-under
  clustering) — signal for review, never a block, contract-regular
  vendors excluded so the digest stays worth reading.

### 10. DET-3 split-invoice detection — **later**
- **Pain:** a purchase split into three invoices under the
  approval limit routes around the one control the firm actually
  designed; the approver never sees the aggregate.
- **Why:** same-vendor window clustering against the firm's own
  confirmed thresholds, aggregate printed for the approver whose
  threshold was routed around. FLAG tier permanently.

### 11. DET-4 bank-detail-change holds — **later** (free-core detection where history exists; workflow in §5)
- **Pain:** the BEC loss is total and instant — one changed
  account number, one payment run, and the money is in a mule
  account; most firms learn their vendor's mailbox was compromised
  from their bank, afterwards.
- **Why:** change + payment inside 30 days without an out-of-band
  verification record = BLOCK-tier hold recommendation, old/new
  details masked to last 4 in every artefact.

### 12. DET-7 BEC signal flags — **later**
- **Pain:** lookalike vendor domains and changed remit-to names
  sit in data the firm already has; no human compares them against
  the vendor master because no human has time.
- **Why:** FLAG-only signals routed into the DET-4 verification
  workflow — suspicion becomes a checklist, never an accusation.

### 13. Cross-entity duplicate detection — **later**
- **Pain:** groups pay the same vendor invoice from two entities
  (HQ and subsidiary both receive it); per-entity tools are
  structurally blind to it.
- **Why:** the scanner accepts multi-entity exports and resolves
  vendors across entities, flagging cross-entity clusters with
  both entities' rows as evidence.

### 14. Self-payment and employee-vendor overlap flags — **later**
- **Pain:** a vendor whose bank account matches an employee's
  payroll account is a classic internal-fraud shape that AP and HR
  each see only half of.
- **Why:** FLAG-only overlap check where the firm supplies both
  lists; the finding names the shared identifier (masked), never
  a person as a suspect — investigation is the firm's, with its
  own process.

## 3. Evidence, reporting, and the audit trail

### 15. Evidence bundle on every finding — **next**
- **Pain:** a flag a finance person cannot re-derive in 30
  seconds gets ignored or, worse, rubber-stamped; both kill the
  product's one asset — being believed.
- **Why:** rows, normalised keys, scores, counter-evidence checked,
  and config values used, printed with every finding (the
  portfolio's proof discipline, applied to money).

### 16. Legitimate-pattern explainer on BLOCK findings — **later**
- **Pain:** the fastest way to clear a false hold is to know what
  the innocent version looks like; without it every hold is a
  research project and AP teams start releasing blind.
- **Why:** each BLOCK finding states the common legitimate
  explanations and the one check that distinguishes each —
  designed against approval fatigue (MONETIZATION.md
  precondition 4).

### 17. One-click dispute packet for the vendor conversation — **later**
- **Pain:** recovering a duplicate payment means convincing the
  vendor's AR team with your rows and theirs, assembled by hand
  from three systems.
- **Why:** a per-cluster packet (both entries, both payments,
  dates, references) formatted to send — recovery is where the
  found money becomes real money.

### 18. Decision audit trail — **hosted-layer**
- **Pain:** at audit time, "the tool flagged it and Priya released
  it" exists nowhere; the firm cannot prove its control operated,
  so the control earns no audit credit.
- **Why:** tamper-evident record of finding → evidence → decider →
  decision → timestamp → verification records, exportable in the
  form auditors and CAs actually ask for (MONETIZATION.md
  precondition 2 makes this a launch gate).

### 19. Findings history and repeat-offender vendor view — **hosted-layer**
- **Pain:** the same vendor's invoices duplicate every quarter
  because the root cause (two masters, a resend habit) is never
  visible as a pattern.
- **Why:** per-vendor finding history turns one-off flags into a
  hygiene conversation with evidence attached.

## 4. Privacy and trust engineering

### 20. Zero-egress free core — **next**
- **Pain:** finance data is the crown jewels; every "AI AP tool"
  pitch starts with uploading the payables ledger to a stranger's
  cloud, and that is where most evaluations quietly die.
- **Why:** no network code in the free core at all — verifiable by
  reading the imports — so the privacy claim is a fact about the
  artefact, not a policy page.

### 21. Bank-detail masking at ingest — **next**
- **Pain:** a scan report forwarded around the office should not
  become a clean list of every vendor's full bank account.
- **Why:** account numbers are masked to last 4 plus a salted hash
  for equality at ingest; full numbers never enter the scanner's
  own artefacts.

### 22. Local-only pilot mode — **next**
- **Pain:** pilot firms will share *that* duplicates exist, not
  their books; any pilot design needing the raw data is dead on
  arrival.
- **Why:** the pilot protocol (PROVE_OR_KILL.md) moves only
  aggregates the firm chooses to share — there is no upload path
  to misuse, by construction.

## 5. Verification workflow (the bank-change half)

### 23. Out-of-band verification checklist + record — **later**
- **Pain:** "reply to this email to confirm" is precisely the
  channel the attacker controls; firms know they should call, and
  under payment-run pressure they don't.
- **Why:** a hold clears only against a recorded verification —
  verifier, channel (number already on file, vendor portal),
  timestamp — with the call script generated from the vendor's
  own history. Email replies are explicitly not verification.

### 24. Vendor onboarding detail confirmation — **later**
- **Pain:** first-payment fraud uses the same shape as a bank
  change but with no "old details" to compare; onboarding is
  where the bad details enter.
- **Why:** new-vendor first payments above a configured size get
  the same verification record requirement as changes.

### 25. Account-name / penny-drop verification integration — **hosted-layer**
- **Pain:** a callback confirms the *instruction*; it cannot
  confirm the account belongs to the vendor — name-mismatch is
  the last mechanical check before money moves.
- **Why:** where banking rails support it (e.g. penny-drop
  name enquiry in India, CoP in the UK), the workflow attaches
  the name-match result to the verification record. Designed,
  rail-dependent, never silently skipped — a missing name check
  shows as NOT COVERED.

### 26. Verified-vendor registry (reuse across customers) — **hosted-layer**
- **Pain:** every firm independently re-verifies the same large
  vendors' bank changes; the industry repeats the same phone
  calls thousands of times while attackers exploit the firms
  that skipped theirs.
- **Why:** a change verified once, properly, becomes a reusable
  verification record other customers can rely on (with the
  verifying firm's identity protected) — the compounding network
  asset named in SPEC.md §8. Liability-reviewed before any
  reliance is sold (MONETIZATION.md precondition 1).

## 6. Monitoring and connectors

### 27. Local monitoring agent over CSV drops — **built-local**
- **Pain:** a one-off cleanup decays within a quarter (item 5's
  pain), and the duplicate that arrives split across two monthly
  exports is invisible to every single scan — no scan ever sees
  both halves. The ERP connectors below are hosted-layer, so a
  firm that already exports on a schedule has nothing that
  *remembers*.
- **Why:** `apshield monitor <inbox>` runs one agent cycle over a
  folder of exports: it scans what changed, keeps a persistent
  ledger of every invoice ever seen, and catches DET-1/DET-2
  duplicates *across* batches (labelled cross-batch in the
  report, never merged silently into within-scan findings). Each
  cycle writes a report — new findings by tier, cross-batch
  matches, the coverage statement, and the open-items list — and
  an evidence-request draft per open finding into a local outbox
  (drafts only; a human reviews and sends; there is no network
  code). Findings stay open across cycles until a human closes
  them in a resolutions file (`finding_id,resolution,by,date` —
  the local form of SPEC.md §3 step 5's decision record); items
  open more than 14 days are listed as overdue. `apshield watch`
  polls the inbox and runs cycles as files change. This is the
  local precursor of the paid monitoring layer, not the hosted
  product: no ERP connector, no hold queue inside a payment run,
  no telemetry, and the same boundaries as the scanner — it
  never pays, approves, or releases anything.

### 28. Tally connector — **hosted-layer**
- **Pain:** Tally's huge mid-market base is served by no US AP
  vendor; those firms' only "integration" is a human exporting
  spreadsheets and forgetting.
- **Why:** first connector (SPEC.md §6 reasoning), scheduled
  read-only sync on the customer's own network, detection before
  every payment run.

### 29. Pre-payment-run hold queue — **hosted-layer**
- **Pain:** post-payment recovery is slow, embarrassing, and
  often partial; the only cheap moment to stop a bad payment is
  the run it is sitting in.
- **Why:** BLOCK-tier findings queue as hold recommendations the
  finance head clears or confirms in minutes, with the decision
  written to the audit trail; AP Shield itself releases nothing.

### 30. NetSuite connector — **hosted-layer**
- **Pain:** US mid-market firms on NetSuite are quoted enterprise
  suite money (Coupa/Medius) for a duplicate/fraud check, or go
  without.
- **Why:** second connector, where the USD pricing anchor
  (MONETIZATION.md) applies; same on-network agent, same trail.

### 31. QuickBooks / Sage / Zoho Books connectors — **later**
- **Pain:** the free scanner proves value on these systems'
  exports, then the firm asks "can it just watch?" — a no at
  that moment hands the customer to whoever says yes.
- **Why:** connector order follows pilot demand, not ambition;
  the CSV path stays supported forever for everyone else.

### 32. Approval-threshold configuration from the ERP — **later**
- **Pain:** DET-3 is useless with a guessed threshold and
  annoying with a hand-typed one that drifts from the real
  approval matrix.
- **Why:** thresholds imported from the firm's actual approval
  configuration where the connector allows, confirmed by the
  finance head, printed on every DET-3 finding.

## 7. Channel and multi-client

### 33. CA / accounting-firm multi-client console — **hosted-layer**
- **Pain:** a CA sees the same duplicate patterns across 30
  client books and has no tool that works across all of them;
  each client's check is a manual favour.
- **Why:** one console, per-client isolation, aggregate-only
  cross-client views — the channel the research identifies as
  this segment's real distribution.

### 34. Client-ready quarterly hygiene report — **hosted-layer**
- **Pain:** CAs need something to *show* for the check at
  renewal time; an unshown control is an unbilled control.
- **Why:** per-client report (checks run, findings, decisions,
  money protected) generated from the audit trail — the CA's
  evidence of value, the firm's evidence of control.

### 35. Anonymised benchmark findings ("state of duplicates") — **later**
- **Pain:** a firm cannot tell whether its 0.4% duplicate rate
  is good or terrible, so it cannot prioritise fixing it.
- **Why:** opt-in, aggregate-only publication of duplicate-rate
  distributions by firm shape — the research's own 90-day
  adoption play (publish the findings, become the reference),
  and the pilot's recruiting engine.

## 8. Data asset and tuning

### 36. Labelled outcome dataset — **hosted-layer**
- **Pain:** generic thresholds false-flag retainers in one
  industry and miss splits in another; without outcomes, tuning
  is folklore.
- **Why:** every human decision on a finding is a label; industry
  threshold packs tuned from confirmed outcomes are the moat
  asset (SPEC.md §8) — and a model may *propose* threshold
  changes from it, but a human ships them and the benchmark
  re-runs (the demarcation holds).

### 37. Firm-specific legitimate-pattern memory — **later**
- **Pain:** the tool that flags the same legitimate quarterly
  pattern four times gets muted by the fifth.
- **Why:** a human-confirmed legitimate pattern (this vendor,
  this cadence, this amount band) is recorded and suppresses
  *that pattern's FLAGs* — never a BLOCK, never silently, always
  listed in the report as a standing exception with its confirmer
  and date. (The SkillSentry lesson applied: an exceptions
  mechanism exists, is visible, and can never clear the top tier.)

## 9. Speculative (named, unproven)

### 38. Payment-rail confirmation-of-payee network — **speculative**
- **Pain:** name-checking a payee is a solved problem inside UK
  banking (CoP) and an unsolved one across most other rails.
- **Why it might matter:** if AP Shield's verification registry
  (item 26) reaches density, it starts to resemble a CoP layer
  for the segments banks haven't covered. Kept speculative: it
  needs banking partnerships and a liability posture far beyond
  the current design, and claiming it now would be exactly the
  overclaim this portfolio doesn't make.

### 39. Invoice-receipt BEC inbox watch — **speculative**
- **Pain:** the fake invoice and the bank-change email arrive in
  the AP inbox days before the data shows anything; the earliest
  signal lives in email, not in the ledger.
- **Why it's speculative:** reading a customer's AP mailbox is a
  privacy and access step-change from reading exports, the
  signal-to-noise is unproven, and it drifts toward the
  security-tooling lane. Recorded so the idea is not lost;
  nothing in phases 1–4 depends on it.
