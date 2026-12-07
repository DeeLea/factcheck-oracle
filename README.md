# ClaimVerifier — on-chain Fact-Checking Oracle (GenLayer Builder track)

An Intelligent Contract that turns any factual claim into a consensus
verdict. Built for the GenLayer **Builder** track
([submit a contribution](https://portal.genlayer.foundation/submit-contribution)
→ Builder: "Ship Intelligent Contracts. Earn up to 20% of the points they
generate.").

## What it does

1. **`submit_claim(claim, source_url) -> u256`** (write, deterministic)
   — stores a claim + source URL, returns its id. Rejects claims shorter
   than 8 chars and non-http(s) URLs with a clear `UserError`.
2. **`evaluate_claim(claim_id)`** (write, non-deterministic) — renders the
   source page with `gl.nondet.web.render`, asks an LLM for a strict JSON
   verdict (`{verdict: SUPPORTED | REFUTED | UNVERIFIED, confidence: 0-100,
   summary: "..."}`), then reaches consensus with
   `gl.eq_principle.prompt_comparative` whose principle judges **the verdict
   field only** (confidence and summary wording may differ). The verdict is
   written on-chain only after validators agree; if consensus fails, the
   transaction goes undetermined and the claim stays `open` — just call
   `evaluate_claim` again.
3. **`get_verdict(claim_id) -> str`** (view) — returns `SUPPORTED`,
   `REFUTED`, `UNVERIFIED`, or `PENDING` if the claim hasn't been evaluated
   yet.
4. **`get_claim(claim_id) -> str`** (view) — full record as JSON.
   **`total_claims() -> u256`** (view) — number of claims submitted.

No funds are held: the contract never touches value, no escrow, no
frontend. The untrusted source page is fenced inside `<source>` tags and
the prompt instructs the model to treat it as data only (prompt-injection
mitigation, per the tutorial).

## Files

| File | What it is |
|---|---|
| `contracts/claim_verifier.py` | The contract (120 lines, Python, `from genlayer import *`, `# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }` pinned per the tutorial) |
| `tests/stub_genlayer.py` | Minimal stand-in for the GenVM `genlayer` module (see below) |
| `tests/test_claim_verifier.py` | 11 tests (stdlib only) |

Pattern follows the tutorial
[Building a Fact-Checking Oracle on GenLayer](https://dev.to/halfterlife/building-a-fact-checking-oracle-on-genlayer-2a99)
and the official docs
([first contract](https://docs.genlayer.com/developers/intelligent-contracts/first-intelligent-contract),
[equivalence principle](https://docs.genlayer.com/developers/intelligent-contracts/equivalence-principle)).
One deliberate difference from the tutorial: this contract uses
`gl.eq_principle.prompt_comparative` (verdict-only principle) instead of a
hand-written `run_nondet_unsafe` validator, and the verdict enum is
`SUPPORTED | REFUTED | UNVERIFIED`.

## Validation (done 7 Dec 2026)

```bash
cd ~/workspace/genlayer/builder/factcheck-oracle
~/workspace/genlayer/.venv/bin/python -m py_compile contracts/claim_verifier.py
~/workspace/genlayer/.venv/bin/python tests/test_claim_verifier.py
# 11 passed, 0 failed
```

**Honest limit:** there is no GenVM binary on this VM (no Docker, no
`genvm`/`gltest`), and the local `genlayer-py 0.19.0rc3` venv is only the
client SDK — the contract-side `genlayer` module lives inside GenVM. So
the tests run against `tests/stub_genlayer.py`, a faithful stand-in that
imports the real contract file and exercises the deterministic paths plus
the full evaluate flow with mocked web/LLM responses, plus an AST check
that all `gl.nondet.*` calls live inside the nondet closure and no storage
write happens inside it. The stub simulates `prompt_comparative` as
"leader agrees with itself" — **real multi-validator consensus is only
proven by deploying in Studio** (step 3 below) and calling
`evaluate_claim` on Studionet.

## Deploy in hosted Studio (Studionet)

Do this in the browser (Raedims' device Chrome). Nothing here deploys
itself.

1. Open <https://studio.genlayer.com> and connect the wallet
   (**MetaMask, main account `0x2847…0F2A`** — the Builder submission
   should belong to Raedims' main identity).
2. Create a new Intelligent Contract, paste the entire contents of
   `contracts/claim_verifier.py` — **keep the first line** (`# {
   "Depends": "py-genlayer:..." }`); it pins the runtime the contract was
   written against.
3. Deploy to **Studionet** (GenLayer testnet) from Studio. Studio compiles
   with GenVM; if it reports a lint/compile error, paste the error back
   here and the contract will be fixed.
4. Note the deployed contract address and save it here (or in the tracker)
   for the Builder submission.

⚠️ **Gas caveat — faucet NOT used.** A deploy transaction needs Studionet
GEN for gas in the deployer wallet. The public GenLayer faucet is
**blocked for this user** (it requires ≥ 0.01 ETH on Ethereum mainnet;
Raedims holds ~0.00007 ETH) — do not attempt it. Deploy only once the
deployer wallet already holds testnet GEN, or sort out gas first.

## Calling it (after deploy)

In Studio's contract panel (or any GenLayer client pointed at Studionet):

```
submit_claim("GenLayer Testnet Bradbury is live", "https://example.com/news")
# -> 0   (claim id)

evaluate_claim(0)
# -> runs web render + LLM + validator consensus; stores the verdict

get_verdict(0)
# -> "SUPPORTED" | "REFUTED" | "UNVERIFIED" | "PENDING"

get_claim(0)
# -> {"claim": "...", "source_url": "...", "submitter": "0x...",
#     "status": "resolved", "verdict": "SUPPORTED",
#     "confidence": 90, "summary": "..."}
```

Try it with a real news article as the source URL — e.g. a claim about a
GenLayer testnet milestone against a GenLayer blog/X post.

## Next step for the Builder track

After a successful Studionet deploy, register the contract as a Builder
contribution at
<https://portal.genlayer.foundation/submit-contribution> (Builder path) so
it can earn its share of the points it generates.
