# Underwritten Autonomy — PRD v1.0

**NTU InnovateX Hackathon 2026 · Track 2 — Web3 Applications, AI Agents and Real-World Use Cases**
Supersedes `underwritten-autonomy-spec.md` and earlier product-spec drafts.
Working demo: `underwritten-autonomy-demo.html`

Haircut bands frozen **2026-08-11** in commit `d927759` / tag `bands-v1.0` — before the generator. See `BANDS_FROZEN.md`.

---

## 1. Summary

**Authorization asks whether an agent *can* spend. Underwriting asks how much it should be trusted to spend *right now*.** Every agent-payments product on the market answers the first question with a number a human typed once. None answer the second.

Underwritten Autonomy computes each agent's spending capacity from its own observed behaviour, and enforces that capacity through scoped on-chain delegation whose validator also requires a fresh risk-engine attestation bound to the exact call.

**One line:** We don't give agents static spending limits. We underwrite autonomous exposure from behaviour, then enforce it cryptographically.

**What it is not:** not an AI CFO, not a treasury manager, not an agent wallet. A risk layer between an agent's intent and its authority to spend.

---

## 2. Track decision

**Track 2, unambiguously.** The rules permit one track per project and allow organisers to reclassify; track relevance is 10% of the score. The subject of this project is the agent's behaviour and the risk judgment applied to it. The chain is the enforcement and verifiability substrate, not the contribution. Hedging across tracks would forfeit the marks and signal we didn't read the rules.

---

## 3. Sponsor and market context

SNZ Holding's founder Haihua Shi is Co-Chair of NTU-CCTF, alongside Chair Vitalik Buterin. SNZ and NTU-CCTF jointly published *Top 10 Blockchain Industry Trends for 2026*, whose framing maps onto this project directly:

- **"From speculative experiments into verifiable financial infrastructure"** — this is a controls and audit layer, not a token mechanic. The on-chain grant + attestation envelope is independently verifiable by a vendor, auditor, or insurer who does not trust the operator's logs.
- **"Smart accounts and intent execution"** — our enforcement primitive is an **ERC-7715 permissions grant** on an **ERC-4337 smart account**: scoped session-key authority carrying purpose (via target/selector allowlist), budget, and expiry, redeemed only with a fresh EIP-712 risk attestation. *(ERC-7715 is Draft as of this writing — verify against the chosen account stack before Stage 2 implementation; see §13.)*
- **"Decentralised AI: from narrative hype to engineering practice"** — the distance between an agent-wallet demo and an evaluated risk control.

> **Action before submission:** read the actual report and cite it in the deck. Do not paraphrase a thesis SNZ never wrote — the co-chair may be in the room.

### The rail exists; the underwriting doesn't

AIsa (NTU InnovateX sponsor; $6.5M seed co-led by Alibaba and Tribe Capital, July 2026) operates a
live per-call payment rail for agents — 1,000+ paid APIs behind one key, settling in USDC via Circle
Nanopayments and the Machine Payments Protocol over HTTP 402. Their published FAQ includes
*"Can I set budgets for agents?"* — that is, a per-call cap.

**The rail is being built now. Nobody is underwriting what moves across it.**

This is not a hypothetical market. Agent-initiated payment infrastructure is funded, shipped, and
settling transactions today, and every implementation gates spend the same way: a fixed number,
checked one transaction at a time.

*Note: we do not integrate AIsa. The system is rail-agnostic by design — see §7.*

---

## 4. Problem

Agent payment rails are in production today. Every one of them gates spend with a cap.

An agent is given a wallet and a number. A human picked the number, usually round, usually once. From that moment it is wrong in both directions, and blind to the fact that the agent's spending is driven by an input stream an attacker can write to.

| Failure | What happens | Why the cap doesn't help |
|---|---|---|
| **Prompt injection** | Agent reads attacker-controlled content, is persuaded to buy | Purchase is under the cap. Cap approves it. |
| **Runaway loop** | Agent retries a task hundreds of times, each spend small | Every transaction is under the cap. Cap approves all of them. |
| **Zombie subscription** | Agent subscribes for a one-off task, never cancels | Recurring charge is under the cap forever. |
| **Slow drain** | Compromised agent spends just under the ceiling, repeatedly | Every transaction is compliant. |

The common thread: **the cap sees one transaction at a time, and only its size.**

---

## 5. Users

**Primary — Priya, Head of Operations, 30-person startup.** Runs six internal agents across procurement, research, and infra. Owns the card and the blame. Cannot read a model. Needs to know what each agent may do, why something stopped, and to resolve it in thirty seconds on a phone.
*Job to be done: give agents enough rope to be useful without waking up to an $8,000 surprise.*

**Secondary — Dev, who builds the agents.** Every escalation is friction he gets complained at for. Will route around an annoying system.
*Job to be done: maximum autonomy per unit of ops anxiety.*

**The tension is the product.** Priya wants tight, Dev wants loose. The leakage-vs-escalation frontier is the surface they negotiate on.

> **Action before submission:** find one real person running agents against a shared card and get a quote. One named user does more for the 25% real-world impact criterion than another chart.

---

## 6. Principles

1. **Never fail open, never fail fully closed.** Engine unavailable → decisions fall back to on-chain hard gates plus a conservative degraded-mode floor (see §7). Degraded means "static limit," never "unbounded," never "everything blocked."
2. **Every decision carries reason codes.** Borrowed from adverse-action notices in consumer credit. A decline states *why*, actionably. No opaque scores.
3. **The human never approves a number they can't interpret.** Show the request, the capacity, and the factors that closed the gap.
4. **Escalation is a feature, not an error.** Measured as ops cost, never as model failure.
5. **Override is allowed and logged.** A control nobody can override gets disabled by week two. The override feeds re-underwriting.
6. **The LLM never sets a limit.** It requests. The engine sizes. The chain enforces. The human handles exceptions.

---

## 7. Architecture — the two-layer split

| Layer | Where | Function | Guarantee |
|---|---|---|---|
| **Hard gates** | On-chain, in the ERC-7715 grant / validator | TTL, remaining budget, target+selector scope, per-tx ceiling, degraded floor | Bounds **maximum possible loss**. Cryptographic. Independently verifiable. |
| **Risk engine + attestation** | Off-chain engine; on-chain as mandatory EIP-712 attestation | Multiplicative haircuts shrinking capacity *inside* the envelope; signed attestation bound to the exact call | Reduces **expected loss**. Statistical, fallible, overridable — but **the attestation is mandatory, not advisory.** |

**The chain caps what can be lost; the risk engine minimises what is likely to be lost; the attestation binds the two at execution time.**

### Why on-chain (verifiability, not folklore)

The stated reason for on-chain enforcement is **verifiability**: the authority envelope (grant scope, budget, expiry, and the attestation that authorised each spend) is **independently verifiable and non-repudiable** by a vendor, auditor, or insurer who does not trust the operator's logs. A pure off-chain policy file can be rewritten after the fact; a grant hash and attestation on-chain cannot.

This is not a claim that soft controls are useless. Soft controls work on employees because employees face consequences; agents don't. The point of the chain here is an audit-grade envelope, not a slogan about un-bypassability.

### Layer 2 — mandatory attestation

The attestation is **mandatory, not advisory.** The account validator requires a fresh, signed risk-engine attestation as a **condition of execution** — nonced, short-expiry (~60s), and bound to the exact call (`target`, `selector`, `value`). Without this, the agent's session key alone would satisfy the validator and the haircuts would never bind.

Typed payload (EIP-712), conceptually:

```
RiskAttestation {
  agentId, grantHash,
  target, selector, value,
  accTx, accWin,
  runId, bandVersionHash,
  nonce, expiry
}
```

Verdicts `AUTONOMOUS` / `ESCALATE` / `BLOCK` are produced off-chain; only an `AUTONOMOUS` (or human-approved override) path yields a signable attestation the validator will accept. The attestation commits to the **run ID** and **band-version hash** so the policy in force at decision time is provable.

### Degraded-mode floor

If the risk engine is unreachable, transactions **below a conservative floor** (default: **15% of `per_tx_ceiling`**) may execute on hard gates alone. Anything at or above the floor **requires a live attestation**. This preserves principle 1 — engine down means "static limit," never "unbounded," never "everything blocked."

### Position in the stack

| Layer | Examples | Function |
|---|---|---|
| Execution rail | AIsa, x402, MPP, Circle Nanopayments | Moves the money |
| Authority envelope | ERC-4337 smart account + ERC-7715 grant | Bounds what *can* be spent |
| **Underwriting** | **this project** | **Sizes what *should* be spent, right now** |

We sit between the rail and the treasury and are **rail-agnostic by design**: the risk engine consumes
transaction metadata and emits an attestation, and does not care which rail settles the payment. Any
rail that can present a target, amount, and counterparty can be underwritten.

### Objects

```
Agent          agent_id, persona, created_at
Grant          purpose, allowed_targets[]  (address, selector),
               budget_total, ttl_expires_at, per_tx_ceiling,
               degraded_floor_bps          ← on-chain artifact (ERC-7715)
Counterparty   cp_id, category, first_seen, tx_count, cum_spend
TxRequest      amount, target, selector, category, ts, grant_id
Attestation    EIP-712 RiskAttestation over (target, selector, value, acc*, nonce, expiry)
```

### Hard gates — deterministic, evaluated first

| Gate | Rule | Where | Catches |
|---|---|---|---|
| `G1 TTL` | `now < ttl_expires_at` | On-chain | zombie subscriptions |
| `G2 Budget` | `amount ≤ budget_total − spent` | On-chain | cumulative drain |
| `G3 Scope` | **On-chain:** `(target, selector) ∈ grant.allowed_targets`. **Off-chain:** "category" is the abstraction used to populate that allowlist at grant issuance (via **VendorAllowlist**). | Split | **prompt injection** |
| `G4 Ceiling` | `amount ≤ per_tx_ceiling` | On-chain | single large loss |
| `G0 Attestation` | Fresh valid attestation present, or `amount < degraded_floor` | On-chain | haircut bypass / stale capacity |

No model touches G1–G4. That's deliberate: the injection demo is contained by scope, so containment does not depend on the scorecard being right.

### Open problem — VendorAllowlist

Grants must enumerate vendor **addresses and function selectors** up front. You cannot authorise "any data vendor" as a category string on-chain — categories are an issuance-time abstraction only. The likely path is a curated registry, **VendorAllowlist**, mapping `(category → {(address, selector)})` that Priya (or Dev) selects when composing a grant. Cold vendors require an explicit allowlist update before the agent can pay them under G3. This is a product constraint, not a footnote: Stage 2 must ship VendorAllowlist (even if stubbed) alongside the grant composer.

---

## 7a. Why an agent

Hard gate G3 enforces an allowlist of contract addresses. But a grant is written by a human in intent language — *"datasets and API credits for the Q3 competitor study."* Something must decide whether a given counterparty belongs inside that intent.

That judgment is irreducibly linguistic and irreducibly operator-specific. Whether a vendor counts as "infrastructure" depends on how this company categorises spend. Whether a novel counterparty fits a stated purpose requires reading the purpose, understanding the task the agent is performing, and reasoning about whether a legitimate version of that task would involve this vendor. No lookup table generalises: the same address is in-scope for one grant and out-of-scope for another.

**Without the agent, Underwritten Autonomy works on exactly one grant — the one whose allowlist was hand-authored. With it, it works on any grant a human can express in plain language.**

That is the Track 2 claim. The risk engine is statistics. The gates are deterministic. The agent is the component that makes the product general — the same structural role as mutability elicitation in systems that must turn operator intent into enforceable structure.

Secondary agent responsibilities (never producing a capacity number):

- proposing a category taxonomy from observed spend
- drafting the grant struct from intent language
- resolving categories → VendorAllowlist `(address, selector)` proposals with one-line rationales
- annotating a proposed grant against behavioural history (*"requested budget is 3.4× trailing monthly spend"*)
- translating reason codes into consumer-readable escalation text

**Human gate on scope resolution.** The agent proposes the address allowlist; **a human confirms it before the grant is signed.** One gate, at grant issuance — not per transaction. Agent payments happen at machine speed; gating every spend defeats the product. Gate the assumptions, not the executions.

The LLM never sets a limit. It proposes scope. The engine sizes. The chain enforces. The human confirms scope and handles exceptions.

---

## 8. Risk engine

### 8.1 Base capacity — robust, from the agent's own history

```
B_tx  = P90(tx_amounts, trailing 30d)
B_win = min( P95(daily_spend), 3 × median(daily_spend) )
```

Median/MAD throughout. Spend is right-skewed; a mean/σ z-score is wrong in exactly the cases that matter. The `min()` stops one legitimate spike permanently inflating the envelope.

### 8.2 Haircuts — multiplicative, banded, frozen before generation

```
ACC_tx = B_tx × Π(hᵢ)        ACC_win = B_win × Π(hᵢ)
```

Multiplicative so factors compound and capacity can never go negative or exceed base. This is an **expert-judgment scorecard**, not a fitted model, and is described as such at all times.

| Factor | Feature | Bands → multiplier |
|---|---|---|
| Deviation | `(amt − median)/(1.4826 × MAD)` | `<2 → 1.00` · `2–4 → 0.70` · `4–8 → 0.40` · `>8 → 0.15` |
| Burn rate | `spend_24h / median_daily` | `<1.5 → 1.00` · `1.5–3 → 0.60` · `3–6 → 0.30` · `>6 → 0.10` |
| Frequency | `count_1h / P95(hourly_count)` | `<2 → 1.00` · `2–5 → 0.65` · `>5 → 0.25` |
| Grant pacing | `(spent/budget) ÷ (elapsed/ttl)` | `<1.5 → 1.00` · `1.5–3 → 0.75` · `>3 → 0.45` |
| CP novelty | prior tx with this counterparty | `≥5 → 1.00` · `2–4 → 0.85` · `≤1 → 0.50` |
| Concentration | share of 30d spend to this cp | `<0.4 → 1.00` · `0.4–0.7 → 0.80` · `>0.7 → 0.60` |
| Stability | `MAD(daily)/median(daily)` | `<0.3 → 1.00` · `0.3–0.7 → 0.85` · `>0.7 → 0.65` |
| History depth | days observed | `<7 → 0.40` · `7–30 → 0.75` · `>30 → 1.00` |

**History depth replaces any invented "confidence" figure.** Thin history → smaller capacity. That is the whole cold-start story, and it is visible in the UI rather than hidden.

**The freeze is evidence.** Bands are committed in dated commit `d927759` (`bands-v1.0`) *before* the generator exists. A judge can check the log.

**Band version hash.** The frozen table is hashed (`bandVersionHash`, derived from `engine/bands.py` at freeze). The hash appears in the demo header, every run record, and every attestation — so "which scorecard decided this" is always answerable.

### 8.3 Decision and run records

```
any hard gate fails            → BLOCK
amt > ACC_tx                   → ESCALATE
spend_24h + amt > ACC_win      → ESCALATE
otherwise                      → AUTONOMOUS  (+ sign attestation)
```

Every assessment gets a **run ID** (`ACC-YYYY-MMDD-NNNN`) recording: input request, full feature vector, `bandVersionHash`, all eight multipliers, resulting capacity, verdict. The ID appears in the ledger row. An underwriting decision that cannot be reconstructed six months later is not auditable — and auditability is the pitch.

**Reason codes dereference to computed values.** Each code carries its own evidence — never LLM prose as the source of truth:

```
{
  factor: 'deviation',
  feature: 'robust_z',
  value: 7.42,
  band: '4–8',
  multiplier: 0.40,
  text: '7.4σ robust — band 4–8 → ×0.40'
}
```

Render the text; keep `value` / `band` / `multiplier` in the object and expose them on hover. A displayed justification must be re-derivable from a recorded feature value.

### 8.4 Tightness knob `τ`

One scalar shifting all bands proportionally. Exists to sweep the frontier. Tuned on the trade-off curve, never on attack labels. **Kept off the 90-second demo path; offered in Q&A.**

---

## 9. Data strategy — three distinct populations

Naming these separately is what makes the study non-circular.

**Reference population — CreditTransAct** (Mendeley, DOI 10.17632/y64bbnm2s3.1, CC BY 4.0, 15M transactions, parquet 487MB). Independently generated by another team. Used to check whether our features *discriminate at all* on data we didn't produce. Output is a **feature shortlist**, not band values.

*Honest limitation, stated in the deck:* CreditTransAct is itself synthetic, with baseline spending and merchant category as generator inputs. It gives us cross-generator independence, not empirical ground truth. Its segment fraud rates (2.5/4.0/7.0/12.0%) are authored assumptions and **must not** be cited as evidence for our history-depth tiering.

*Practical:* use parquet with duckdb/polars, sample stratified by segment, drop device/network/geo features (no agent analogue), and run a leakage check first — a trivial model scoring ~0.99 AUC means a field encodes the label.

**Agent population — our simulator.** No public dataset contains autonomous agent spending. Parameterised, not scripted:

```
amount        ~ LogNormal(μ_p, σ_p)
inter-arrival ~ Exponential(λ_p) × diurnal(t)
counterparty  ~ CRP(α_p)              persistent vendors, occasional novel
category      ~ Categorical(θ_p)
```

*The CRP stays under the hood.* It exists so vendor-novelty rate is emergent rather than chosen. On a slide it's "persistent vendor relationships with occasional new counterparties."

| Persona | Character | Purpose |
|---|---|---|
| **Procurement** | moderate amounts, low σ, low novelty | easy case; should run near-100% autonomous |
| **Research** | moderate, **high σ**, high novelty | the honest hard case — where false escalations live |
| **Micro-ops** | small, **very high frequency** | separates velocity detection from amount detection |

**Adverse processes** (not "fraud" — we manage loss exposure under behavioural uncertainty, we do not predict a labelled event):

| Process | Mechanism | Should be caught by |
|---|---|---|
| Runaway loop | rate ×20, amounts at baseline | velocity only — deviation sees nothing |
| **Injection hijack** ★ | 1–3 large tx, novel cp, off-allowlist target | `G3` scope gate + deviation |
| Zombie subscription | small recurring, in-scope, post-task | `G1` TTL — no model involved |
| Low-and-slow drain | 0.9 × ceiling, in-scope, known cp, spaced | **built to evade us** |

**Confounders — mandatory.** Without these, escalation rate is meaningless: quarter-end bulk buy (large, established cp, in-scope); genuine sustained growth; real new supplier onboarding.

**Control evaluation — the experiment.** Leakage, containment, escalation, autonomy.

### Sequencing, and it matters
`reference study → freeze bands → build generator → evaluate`. If the freeze commit lands after the generator, the circularity defence collapses.

---

## 10. Evaluation

**Framing: controls effectiveness, not predictive accuracy.** We claim no calibrated probability of anything. We claim a behaviour-aware limit contains a compromised agent faster and cheaper than the alternatives, and we measure it.

**Baselines:** (1) static cap, set as a human would — round, ≈1.5× observed mean; (2) **static + circuit breaker** — alert at 80% of daily max, confirm the last 20%; (3) ACC; (4) ablations — velocity-only, deviation-only, gates-only.

Beating (1) alone is worthless. (2) is the real incumbent.

**Primary:** leakage (unauthorised $ executed between onset and first block); time-to-containment (transactions elapsed); loss reduction vs each baseline.
**Cost side:** escalation rate on clean traffic, per persona, with Research reported separately and honestly; autonomy rate.

**Two headline artifacts:**
- **Per-agent underwritten limit table** — same infrastructure, three different capacities, nothing typed. Two seconds to understand.
- **Leakage-vs-escalation frontier** — sweep `τ`, one curve per arm. ACC below-and-left. Frames the problem as a trade-off, which is what limit management is.

**Ablation table (deck artifact).** Which of the eight factors earns its keep — velocity-only, deviation-only, gates-only vs full ACC. Already produced by the harness (`artifacts/ablation.png`). Promote to a deck slide; ~disproportionate credibility for the lines of code.

### Band sensitivity study

"You picked those cutoffs arbitrarily" is the most likely technical objection. Convert it into a finding:

- Perturb every band cutoff **±25%** (runtime only — frozen table untouched), re-run the full evaluation.
- Plot leakage and escalation as a **band**, not a point.
- Report which factors the result is sensitive to and which barely matter.

A factor the result is insensitive to is a factor you can drop (feeds the cut list). Artifact: `artifacts/sensitivity.png` / `eval/sensitivity.py`.

**Robustness:** sensitivity across a grid of generator parameters (ordering must hold); ablation + band-cutoff sensitivity as above.

---

## 10a. Figure discipline

Only numbers reproducible from `python -m eval.harness` (and named companion scripts such as `eval/sensitivity.py`) may appear in the deck, the demo, or the submission. Where two similar figures exist from different runs, both are named and their sample definitions stated; they are never used interchangeably.

**Known collision risk:** leakage figures from the persona-level sweep and from the single-scenario walkthrough differ by construction (different *n*, different adverse mix). Never quote one as the other. Counterfactual strip in the demo counts **adverse traffic only** and therefore flatters the engine — state that in the caption before a judge finds it.

---

## 11. Surfaces

| Screen | Purpose | Stage |
|---|---|---|
| **Fleet view** | Every agent, capacity, utilisation, status | S1 ✅ built |
| **Capacity waterfall** | base → each haircut → current. The signature screen. | S1 ✅ built |
| **Grant composer** | Intent in → proposed allowlist with rationales + checkboxes + risk annotation; human confirms before sign. Makes the agent visible. | S1 mock |
| **Decision ledger** | Every request, verdict, run ID, evidence-bearing reason codes | S1 ✅ |
| **Counterfactual strip** | What a static cap would have released (adverse-only caveat in caption) | S1 ✅ |
| **On-chain grant panel** | Smart account, session key, ERC-7715 grant hash, remaining budget, expiry — labelled *specification — not live state* | S1 display |
| **EIP-712 attestation view** | Typed struct per decision (collapsed); includes run ID + bandVersionHash | S1 display |
| **Approval inbox** | Escalations with three actions: approve once / raise / decline | S1 ✅ |
| **Incident timeline** | What it tried, where it stopped, what it saved | S2 |
| **Policy frontier** | Interactive `τ` dial | S2 stretch |

### Journeys worth calling out

**Cold start.** New agent, no history, capacity capped at 40%. The UI *says so*: "capacity is limited until 7 days of behaviour is observed." Turning "we have no data" into a visible feature beats hedging in Q&A.

**Grant issue (scope resolution).** Priya writes intent in plain language. The agent proposes a structured grant and a VendorAllowlist-resolved `(address, selector)` set — each row with a one-line rationale and accept/reject. **A human confirms the allowlist before the grant is signed** (one gate at issuance, not per tx). The risk engine annotates the draft (*"requested budget is 3.4× trailing monthly spend"*). The LLM drafts scope; it never commits and never sets a capacity number.

**Escalation.** Request, capacity, ranked reason codes (with feature/band/multiplier evidence), three actions: approve once / approve and raise capacity / decline. Thirty seconds on a phone. That is the entire UX bet.

---

## 12. Scope

### P0 — Stage 1, by 14 Aug
Submission is **evidence**, not a deployment. Stage 1 explicitly does not require a finished product.

- ✅ Risk engine with frozen bands (real computation, not mock)
- ✅ Fleet, waterfall, ledger, counterfactual
- ✅ Reference study on CreditTransAct → feature shortlist (**before** the freeze)
- ✅ Simulator: 3 personas × 4 adverse processes × 3 confounders
- ✅ Evaluation: leakage, containment, escalation, autonomy vs both baselines
- ✅ Limit table + frontier chart
- ✅ Approval card + grant/attestation display
- ☐ Architecture diagram, deck
- ✅ `DISCLOSURE.md`

### P1 — Stage 2, by 21 Aug (on-site, NTU)
Grant contract enforcing G1–G4 + G0 attestation via ERC-7715 scoped delegation on ERC-4337; live agent loop on testnet stablecoin; real signing; **live prompt-injection demo**; incident timeline; VendorAllowlist stub.

### P2 — stretch
Interactive `τ`; multi-agent fleet with cross-agent concentration; override feedback into re-underwriting.

### Non-goals
Not building: a wallet, a treasury manager, accounting integrations, fiat rails, or counterparty reputation oracles. **Counterparty scoring uses endogenous history only** — wallet age and on-chain reputation are sybil-able and would be a weak limb on a strong argument. VendorAllowlist is an issuance allowlist, not a reputation oracle.
- Not building a payment rail, an API marketplace, or a settlement network. We underwrite exposure on rails that already exist.

---

## 13. Stack

| Component | Choice | Why |
|---|---|---|
| Engine + simulator | Python (numpy, polars/duckdb) | Fast iteration; duckdb handles 15M rows without pain |
| Demo UI | **Single-file HTML/JS** (built) | Opens anywhere, records cleanly, hosts free on GitHub Pages, no rerun lag |
| Charts | matplotlib → static PNG for deck | Deterministic; no live-render risk on stage |
| Smart account | **ERC-4337** | Session-key / UserOp substrate for agent execution |
| Permissions grant | **ERC-7715** (`wallet_requestExecutionPermissions`) | Scoped, expiring permissions from wallet → session account. **Status: Draft** ([EIP-7715](https://eips.ethereum.org/EIPS/eip-7715)) — **must re-verify against the chosen account stack** (MetaMask Delegation Toolkit / Coinbase Smart Wallet / Biconomy / ZeroDev Kernel differ in redeem path and companion ERCs such as 7710) before locking Stage-2 interfaces |
| Attestation payload | **EIP-712** typed data | Nonced, short-TTL, call-bound risk attestation (includes run ID + band-version hash) |
| Settlement asset | **USDC** (testnet in Stage 2) | Stable unit of account for agent spend demos |
| Contract (**P1 only**) | Solidity + Foundry, testnet | Deliberately after 16 Aug |

**Rejected: Streamlit.** Rebuilding a working console costs days, and the rerun model makes a 90-second demo laggy.

---

## 14. Demo — 90 seconds

| Time | Beat |
|---|---|
| 0:00 | Fleet: three agents, three capacities, identical infrastructure. *"Nobody typed these numbers."* |
| 0:15 | Capacity waterfall: base → each haircut labelled → current. |
| 0:30 | Normal purchase, known vendor, executes silently. *"This is 97% of traffic."* |
| 0:40 | **Inject.** Poisoned input persuades the agent to buy a $900 course. Show it reasoning itself into it. |
| 0:55 | **Blocked** — not on amount. Purpose mismatch (off-allowlist target), novel counterparty, 7× deviation. Reason codes on screen. |
| 1:05 | Priya's phone: escalation card, one tap. |
| 1:15 | Counterfactual: a static $1,000/day cap would have paid it. Leakage chart. |
| 1:25 | *"The agent is allowed to be intelligent. It is not allowed to be financially unconstrained."* |

**0:40 is the whole pitch.** The agent is not malfunctioning — it is reasoning correctly from poisoned inputs. That's why the control must live outside the agent, in an envelope a third party can verify.

---

## 15. Timeline

| Day | Work |
|---|---|
| **11 Aug** | Reference study on CreditTransAct. Freeze bands → dated commit. |
| **12 Aug** | Simulator: personas, adverse processes, confounders. Sanity plots. |
| **13 Aug** | Evaluation harness, baselines, limit table, frontier, ablation. Approval card. |
| **14 Aug** | Deck, architecture diagram, `DISCLOSURE.md`, submit. |
| **15–16 Aug** | Screening. **Start Singapore visa paperwork now, not on the 17th.** |
| **17–20 Aug** | Contract (ERC-4337 + ERC-7715 + EIP-712 attestation), live agent loop, injection demo end-to-end. Re-verify 7715 status vs chosen stack. |
| **21–23 Aug** | On-site final at NTU. |

---

## 16. Risks

| Risk | Response |
|---|---|
| "This is just Ramp with extra steps" | Transfer, not invention: a mature risk discipline applied to an actor with no loss history that can be hijacked by its own inputs. Ramp's controls assume the spender wasn't compromised mid-task. |
| "Your evaluation is circular" | Bands frozen in commit `d927759` before the generator; features checked on an independent dataset; one adverse process built specifically to evade us, reported as our weak case. |
| "Where's your default definition?" | There isn't one, and that's the point. Controls must exist before losses accumulate — standard practice for a new portfolio. We measure containment, not calibration. |
| "Why blockchain?" | **Verifiability.** The grant + attestation envelope is independently verifiable and non-repudiable by a vendor, auditor, or insurer who does not trust the operator's logs. Off-chain policy alone is not an audit-grade authority record. |
| "Session key alone is enough" | No — attestation is mandatory. Without a fresh call-bound attestation (or degraded-floor path), the validator rejects. Haircuts bind at execution, not as a suggestion. |
| Scope overrun | Load-bearing: velocity, purpose-binding (VendorAllowlist → G3), deviation, the waterfall, mandatory attestation. Cut order: sensitivity grid → concentration → stability → third persona → grant pacing. |
| Contract bleeds into Stage 1 | P1. Nothing on-chain ships before 16 Aug. Demo grant panel is labelled *specification — not live state*. |
| ERC-7715 still Draft | Flagged in §13. Stage 2 picks an account stack and re-verifies method names / redeem path before locking ABIs. |
| Counterfactual flatters us | It counts adverse traffic only. State this in the caption before a judge finds it. |
| "Why is this Track 2?" | §7a: without the agent, the product works on one hand-authored allowlist; with it, any grant expressible in plain language. G3 is linguistic at issuance. |
| "You picked cutoffs arbitrarily" | Band sensitivity study (±25% cutoffs): leakage/escalation as a band; factors that don't move the needle are cut candidates. |
| "Isn't this AIsa's problem to solve?" | Per-call budgets are a *cap* — a fixed number checked per transaction. We compute *capacity* from observed behaviour and recompute it on every request. Complementary layers: they move the money, we size the exposure. |

---

## 17. Rules compliance

- **One track.** Track 2. No cross-track framing anywhere in the submission.
- **Prior work disclosure.** Fresh public repo, daily commits. `DISCLOSURE.md` names every library, dataset, and boilerplate, with an explicit statement of what was built inside the hackathon window. Teams that state this plainly are almost never challenged.
- **Attribution.** CreditTransAct is CC BY 4.0 — cite the DOI.
- **IP and privacy.** Synthetic data only. No scraped or real transaction records anywhere in the demo.
- **Sponsor materials.** Check Devpost Updates, Discussions, and Discord for SNZ/CCTF SDKs or credits before building.
- **Stage 2.** At least one member must attend in person at NTU, 21–23 Aug.

---

## 18. Boundaries

- Underwritten Autonomy **does not make payment decisions**. It sizes capacity and produces evidence; a human resolves every escalation and may override with the override logged.
- **Adverse-process findings are defender findings.** The low-and-slow evasion is disclosed to the operator as a known limitation, not published as a recipe. *(An operator whose controls can be walked past in 90%-of-ceiling increments is already being walked past — silently.)*
- **Reason codes are lender-side.** They explain a decision to the operator. They are never exposed to a counterparty, and never promise that a modified request would be approved.
- Demo data is **synthetic**; every planted mechanism is documented in the generator. No real transaction data anywhere.
- The system reads transaction metadata and grant state. It requires no PII and no access to the treasury key.
- Findings are **diagnostic**. Limit policy remains with the operator.
- The LLM **never produces a capacity number**. Scope proposals and escalation text only; the engine sizes; the chain enforces.
