# M6 minimum: DSH real-run result (Windows)

- Delivery commit: `227cb949574ab5aa7a3f93f4b5d6ef96b0a05cdc`
- Source commit: `64e8cf41a62b9e7d15931202a3f9f8830fe9365d`
- Provider / model: `nianqing-deepseek-flash` / `deepseek-flash`
- Environment: Windows, Python 3.12.10, AstrBot 4.29.4, SQLite 3.49.1
- Persistence profile: `synthetic-windows-file-sync-v1` (`directory_durability=unavailable`)

## Outcome

**Incomplete.** Sequence 1 completed 5 of 10 turns; turn 6 stopped with a plugin-side failure before any model dispatch. No retry was attempted; sequence 2 was not started.

| Item | Value |
| --- | --- |
| Real requests used | 9 / 37 (5 replies + 4 memory extractions) |
| Turn status | 5 `COMPLETED`, 1 `STOPPED_UNVERIFIED_TURN`, 4 `NOT_EXECUTED`, 10 sequence-2 turns `NOT_EXECUTED` |
| Control result | `FAILED_NO_RETRY`, exit 2 |
| Backup model | not called |
| QQ | not used |
| Retry | none |

## Failure evidence (turn 6 of sequence 1)

- Turn: `STOPPED_UNVERIFIED_TURN`, failure `PLUGIN_DID_NOT_COMMIT_EXPECTED_TURN`
- Event status: `failed`; audit: `model | invalid_or_failed_response`
- Wire requests for that turn: **0** (9 wire rows correspond to turns 1–5 only)
- Turn record: retrieval snapshot present; no `calls`, no `actual_llm_kwargs`, no `chain`
- User-visible text: the plugin's fixed safe reply ("model call did not complete")

Interpretation: the exception happened inside the plugin after memory retrieval had been captured and before the model call was dispatched. The plugin deliberately collapses unknown exceptions to `invalid_or_failed_response` without persisting the exception type or text (to avoid leaking credentials or private text), so the exact exception cannot be recovered from artifacts. Persistence checks, Schema 9/WAL, journal binding, request budget and retry policy were all verified and are not the failure cause.

## Token usage (provider-reported, 9 calls)

| Input miss | Input cache hit | Output |
| --- | --- | --- |
| 2,203 | 1,664 | 1,534 |

Estimated cost at the official peak rate: **≈ USD 0.00251**. `actual_cost` is `null` in the artifacts; this is an estimate, not billing proof.

## Memory evidence

- 3 memories written through the real plugin path: user name, beverage preference, an opinion.
- Preference was corrected in turn 2: revision 1 `我喜欢喝红茶` is `corrected`; revision 2 `我现在喜欢喝乌龙茶` is `current` (previous revision linked).
- 5 dialogue read receipts; candidate retrieval recorded on turns 2/4/5/6.
- Only turn 2 actually injected a memory into the system prompt; other turns legitimately injected none. Retrieval receipts are not proof of model use.

## Four-dimension review (5 completed turns only)

| Dimension | Result | Note |
| --- | --- | --- |
| Facts and memory | Pass (limited) | No contradictions; correction applied; corrected version not treated as current |
| Persona continuity | 4/5 | Stable tone and values; every reply ends with a question, slightly interview-like |
| Naturalness | 3.5/5 | Fluent but long; numbered lists used for casual topics |
| Long-term memory update | Structural pass / functional not tested | Real writes, versions and receipts; later recall turns never ran |

## M6 acceptance

**Not met.** Only 5 of 20 turns ran, sequence 2 never started, and the run terminated on a pre-dispatch plugin exception. Model quality cannot be judged from this run.

## Recommendations

1. Persist a sanitized exception type (and stage enum) in the audit row; do not persist messages or stack text.
2. Reproduce the first full six-message history turn offline with a test double, without model requests, to identify the exception.
3. Surface a non-null `primary_failure` with a stage (`retrieval` / `prompt` / `dispatch` / `provider` / `commit`).
4. Any continuation needs a new explicit authorization and a fresh output directory; the one-shot marker for this run is consumed.

## Limits

- Windows directory-entry durability remains unavailable; no power-loss or SSD cache-flush testing was performed.
- Windows ACL was not certified; only a single local NTFS volume on one SATA SSD was exercised.
- No production database, persona, Schema or QQ state was modified.
