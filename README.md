# Claim Parity

Vendors make promises on one page and sign something different on another. The marketing or security page says "we never sell customer data"; the legal terms say "we may sell aggregated data to partners". Claim Parity compares the two, topic by topic, and records exactly where they agree, contradict each other, or leave a promise unbacked.

The opener picks 1–8 topics from a closed catalog of 11 vendor assertions (`ENCRYPTS_AT_REST`, `NO_DATA_SALE`, `UPTIME_GUARANTEE`, ...), marks some as required, and names two documents on different domains: the public claims page and the legal terms. Other contracts read the result through `get_parity`, whose `consistent` flag is true only after a check found full parity.

## Mechanism

| Stage | Who may call | Stored consequence |
|---|---|---|
| `open_pair` | anyone | subject, topics, required topics, claims page, legal terms |
| `check_pair` | anyone | one check appended to a bounded history, with receipt and document fingerprint |
| `retire_pair` | pair owner | stops further checks |
| `get_parity` / `get_pair` | view | latest status, contradictions, gaps; full history |

Per document and topic the stance is `AFFIRMS`, `DENIES` (including disclaiming or reserving a right to do the opposite), `SILENT` or `UNCLEAR`. Code compares the two stances:

| Claims page | Legal terms | Topic status |
|---|---|---|
| same stance | same stance | `CONSISTENT` |
| `AFFIRMS` | `DENIES` (or reverse) | `CONTRADICTION` |
| stance | `SILENT` | `ONLY_IN_CLAIMS`: a promise nothing contractual backs |
| `SILENT` | stance | `ONLY_IN_TERMS` |
| both `SILENT` | | `ABSENT` (a gap only if the topic is required) |
| either `UNCLEAR` | | `UNRESOLVED` |

Check classification, by priority: `CONTRADICTION`, then `INCONCLUSIVE`, then `GAP`, else `CONSISTENT`. Re-checking is allowed only when the last result was `INCONCLUSIVE` or `SOURCE_UNAVAILABLE`, or when the documents changed since the last check (compared by SHA-256 fingerprint), so the history records drift rather than repeats. History holds 6 checks; older checks keep their outcome and drop quotes.

## Why GenLayer is necessary

"Encrypted at rest and in transit" and "data may be shared with commercial partners" never share vocabulary with the catalog statements they bear on. Mapping prose to a fixed assertion, including a disclaimer such as "provided without any uptime guarantee", is a semantic judgment. GenLayer validators make it, one document at a time. The comparison, the gap rules and every state change stay deterministic.

## Where consensus is used

- **Snapshot:** both documents are fetched under `strict_eq`, so every validator reasons over identical bytes.
- **Judgment:** one `prompt_comparative` round. The compared object is the derived per-topic status and position, not free text. Validators never compare the documents with each other; code does.
- **Result:** the agreed cells are re-verified and the comparison recomputed by code before anything is stored, so every validator-compatible result gives the same classification.

## Fail-closed rules

- `AFFIRMS` and `DENIES` survive only with a quote found, token-aligned, in that same document. Anything else becomes `UNCLEAR`.
- A missing, duplicated or malformed cell becomes `UNCLEAR`, never `SILENT`. A failed extraction can neither manufacture a gap nor hide a contradiction, and `UNCLEAR` on one side makes the topic unresolved whatever the other side says.
- Both documents are required. If either is unreachable the model is not called and the result is `SOURCE_UNAVAILABLE`.
- Documents must be public HTTPS URLs on different domain families.
- Page text is passed as frozen, untrusted data; the model runs once with no tools.

## Files

```
contracts/claim_parity.py   the contract
tests/                      direct-mode tests (22)
demo/                       a claims page and terms that contradict (one contradiction, three gap types)
scripts/                    deploy.mjs, smoke.mjs (Studio Next)
deployment.json             filled in by the deploy and smoke scripts
```

## Reproduce locally

```bash
pip install -r requirements.txt
pytest -q
npm install
```

The tests cover topic and document validation, every one of the 16 stance pairings, check priority, required versus optional absence, unavailable documents, the change-detection rule for re-checks, history compaction and its cap, receipts, owner-only retirement, and the evidence-binding rules (fabricated, wrong-document, partial-token, duplicate and malformed output, idempotent cleaning).

## Target network

GenLayer Studio Next · chain `61997` · RPC `https://studio-next.genlayer.com/api`

```bash
GENLAYER_PRIVATE_KEY=0x… npm run deploy
GENLAYER_PRIVATE_KEY=0x… DEMO_REPO=yourname/claim-parity npm run smoke
```

## Limits and fixture honesty

Parity is not truth. Two documents can agree and both be false, and the contract checks consistency, not whether the vendor keeps its promises. The files in `demo/` are synthetic and owner-controlled, so their separate hosts prove retrieval plumbing, not independence. Pages must be stable between fetches, because the snapshot is compared byte for byte.
