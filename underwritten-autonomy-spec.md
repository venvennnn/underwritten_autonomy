# Underwritten Autonomy — Technical Spec (Stage 1)

Companion to `underwritten-autonomy-PRD.md`. Narrower: objects, gates, attestation, freeze.  
Bands frozen **2026-08-11** · commit `d927759` · tag `bands-v1.0` · see `BANDS_FROZEN.md` / `engine/bands.py`.

---

## 0. Framing

| Question | Answer |
|---|---|
| What is this? | A risk layer between agent intent and spend authority |
| What sizes capacity? | Expert-judgment scorecard over the agent's own history (median/MAD) |
| What enforces? | ERC-7715 grant hard gates **plus** a **mandatory** EIP-712 risk attestation |
| Why on-chain? | **Verifiability** — the authority envelope is independently verifiable and non-repudiable by a vendor, auditor, or insurer who does not trust the operator's logs |
| What it is not | Wallet, treasury manager, fitted fraud model, advisory-only policy sidecar |

The attestation is **mandatory, not advisory.** If the validator accepted the session key alone, haircuts would never bind.

---

## 1. Objects

```
Agent          agent_id, persona, created_at
Grant          purpose,
               allowed_targets[]   // (address, selector) — on-chain G3
               budget_total, spent,
               ttl_expires_at, per_tx_ceiling,
               degraded_floor      // default 0.15 × per_tx_ceiling
Counterparty   cp_id, category, first_seen, tx_count, cum_spend
TxRequest      amount, target, selector, category, ts, grant_id, agent_id
Attestation    EIP-712 RiskAttestation
```

**Category** exists off-chain. At grant issuance it is resolved through **VendorAllowlist** into concrete `(address, selector)` pairs written into the grant. On-chain G3 never sees a free-text category.

---

## 2. Hard gates (deterministic, first)

| Gate | Rule | Layer | Notes |
|---|---|---|---|
| `G1 TTL` | `now < ttl_expires_at` | On-chain | Zombie subscriptions |
| `G2 Budget` | `amount ≤ budget_total − spent` | On-chain | Cumulative drain |
| `G3 Scope` | **On-chain:** `(target, selector) ∈ allowed_targets`. **Off-chain:** category → VendorAllowlist populates that set at issuance. | Split | Injection containment |
| `G4 Ceiling` | `amount ≤ per_tx_ceiling` | On-chain | Single large loss |
| `G0 Attestation` | Valid fresh attestation **or** `amount < degraded_floor` | On-chain | Binds haircuts; degraded mode |

### Degraded mode

Risk engine unreachable → amounts **below** `degraded_floor` (suggest **15% of `per_tx_ceiling`**) may proceed on G1–G4 alone; amounts at/above the floor require a live attestation. Preserves: fail to static limit, never unbounded, never fully closed.

### Open problem — VendorAllowlist

Grants must enumerate vendor addresses (and selectors) up front. You cannot authorise "any data vendor." Curated **VendorAllowlist** is the issuance path; call it out before a judge does.

---

## 3. Risk engine (off-chain)

```
B_tx  = P90(tx_amounts, trailing 30d)
B_win = min( P95(daily_spend), 3 × median(daily_spend) )
ACC_* = B_* × Π(hᵢ)     // frozen bands in engine/bands.py
```

```
hard gate fail                 → BLOCK
amt > ACC_tx                   → ESCALATE
spend_24h + amt > ACC_win      → ESCALATE
otherwise                      → AUTONOMOUS → sign attestation
```

Do **not** edit frozen band tables after `d927759`.

---

## 4. EIP-712 attestation (mandatory)

```
RiskAttestation {
  bytes32  agentId;
  bytes32  grantHash;
  address  target;
  bytes4   selector;
  uint256  value;
  uint256  accTx;
  uint256  accWin;
  bytes32  runId;
  bytes32  bandVersionHash;
  uint256  nonce;
  uint256  expiry;      // ~ now + 60s
}
```

Validator checks: signature from risk-engine key, `expiry > now`, nonce unused, `(target, selector, value)` match the UserOp call, `value ≤ accTx`, and commits to `runId` + `bandVersionHash`. Session key alone is insufficient.

See PRD §7a (why an agent), §10a (figure discipline), §18 (boundaries).

---

## 5. Stack pointers

| Piece | Spec |
|---|---|
| Smart account | ERC-4337 |
| Permissions grant | ERC-7715 (**Draft** — re-verify vs chosen stack) |
| Attestation | EIP-712 |
| Scorecard | `engine/bands.py` (frozen) |

---

## 6. Demo / Stage-1 honesty

On-chain grant fields in the HTML demo are labelled **"specification — not live state"**. Engine numbers are real; chain state is not.
