# Per-Account Model Catalog Design

> Overall Architecture: [ARCHITECTURE.md](../ARCHITECTURE.md) · Module: [agylib](_ARCH.md) · Related Design: [ACCOUNT_ROTATION_SYSTEM.md](ACCOUNT_ROTATION_SYSTEM.md)

## Design Goals

- **Sessions must match accounts with supported models.** Available models vary by account subscription (for instance, only certain accounts include Gemini 4 Neon/Carbon). `agy` refuses to start on an account that lacks the requested model (`choose_account` in [launch.py](launch.py)), so catalogs are stored per account rather than globally.
- **Capability checked at every backend selection point**: initial auto-rotation pick (within the chosen rotation group), same-family exhaustion failover, cross-family fallback and wait recovery (within the exhausted account's group, target model listed by the candidate), proactive weekly-expiry moves, swap requests, conversation resume, and desktop New Session / Model pickers (eligibility and counts).
- **Never block when a catalog is unknown.** Accounts without a recorded catalog are treated as unchecked; UI surfaces distinguish "unknown yet" from "supports nothing".
- **No session slot involved.** The list is the output of the official `agy models`, run in the account's private probe home right after the quota probe (`agy usage --json`) whenever the account's catalog is due; sessions and `slot.lock` are never touched.

## Architecture

```mermaid
flowchart LR
    cc["agy models (probe home)"] -->|account_probe| learn["refresh: _Run._probe_one"]
    learn --> catalog["ModelCatalog<br/>~/.cache/agy-tools/models.json"]
    catalog --> inventory["inventory.snapshot<br/>available_models"]
    catalog --> need["selection: need_of / Need.capable"]
    need --> launch["launch.choose_account"]
    catalog --> failover["failover: select_failover / select_expiring / select_swap"]
    need --> failover
    failover --> resume["argv.resume_args --model"]
    inventory --> rust["Rust commands::accounts"]
    rust --> front["Frontend Account.available_models"]
    front --> domain["domain: catalog / modelChoices / quota.autoPick"]
    domain --> ui["NewSessionDialog / ModelField / AccountChoice"]
```

## Core Components

| Component | Location | Responsibility |
| --- | --- | --- |
| `ModelCatalog` / `Listing` / `Model` | [catalog.py](catalog.py) | Per-account model lists (id and display name), fetch timestamps, and failure backoff persisted to JSON |
| `retry_delay` | [backoff.py](backoff.py) | Exponential retry delay shared across quota probes and catalog refreshes |
| `parse_models` | [catalog.py](catalog.py) | Parses the output of `agy models` |
| `probe_account` | [account_probe.py](account_probe.py) | Runs `agy models` after the quota is known, when `models_due` says the list is due (and only for an account whose quota is ok); then runs the optional warm callback under the same held home |
| `_Run` | [refresh.py](refresh.py) | Decides when the list is due (catalog entry due, or quota members not covered by the cached catalog) and records the outcome |
| `need_of` / `Need` | [selection.py](selection.py) | Encapsulates required model ID and family constraints during handoff |
| `choose_account` | [launch.py](launch.py) | Validates or selects the starting account against model capability using `ranking.rank` |
| `select_failover` / `select_expiring` / `select_swap` | [failover.py](failover.py) | Restricts same-family handoffs to listed model capability, maps other-family targets to a listed default/fallback model, and checks swap targets |
| `resume_args` | [argv.py](argv.py) | Passes `--model` explicitly on resume and replaces it on cross-family fallback |
| `snapshot` | [inventory.py](inventory.py) | Exposes per-account catalogs to the desktop app |
| Frontend | [desktop/src/domain](../desktop/src/domain/_ARCH.md) | `catalog` and `modelChoices` mirror eligibility/count rules; `quota.autoPick` previews the start account by weight, earliest weekly reset and quota (the core `ranking.rank` adds cross-family fallback) |

## Technical Details

### Fetch Cadence & Failure Handling

- During `refresh_stale`, `_Run._models_due` says the list is due when the account's `ModelCatalog` entry is due (`CATALOG_TTL_SECONDS`, 24h, or its failure backoff) or lacks a model the fresh quota names as a member. `probe_account` judges that after the quota is known, so one `agy` probe round yields both the quota and, if due, the list. When the list is fetched in that round, unused-weekly warmup picks its family model from the fresh list before it is saved; otherwise (not due, `with_models=False`, or a failed fetch) it reads the cached catalog (`ranking.family_model`: preferred default, else the first listed same-family model) and skips a family with no usable listed model.
- Catalog TTL is 24 hours (`CATALOG_TTL_SECONDS`). A failed `agy models` keeps the previous list and backs off (`retry_delay`), without delaying active sessions; a forced quota refresh (`refresh --force`) still respects the 24h catalog TTL unless a member mismatch makes the list due.

### Persistence & Concurrency

- Stored in `models.json`: `{"accounts": {<email>: {"at": <epoch>, "models": [{"id", "name"}], "failures": <int>?}}}`, written via atomic replace; malformed entries are dropped individually rather than discarding the file.
- `refresh._Run` serializes cache/catalog writes under an in-process mutex (`_state_lock`), merges concurrent cross-process updates via `absorb` (keeping newest `at`), and prunes removed accounts via `retain` (respecting `retain_accounts` on single-account refreshes).

### Meaning of "Unknown"

- `ModelCatalog.models(email)` returns `None` when absent or empty.
- `inventory.snapshot` omits `available_models` when unknown; the frontend treats missing `available_models` as unknown rather than empty.

### Constraint Resolution

- `need_of(model_id, catalog, listed_on)`: constrains rotation (`Need.model`) only if at least one listed catalog includes `model_id`; unknown catalogs or unlisted CLI strings impose no extra constraint.
- `Need.capable(accounts, catalog)`: filters accounts whose catalog includes the constrained model (excluding accounts with unknown catalogs once a model constraint applies); every account when no model is constrained. At a start, whether the model is held is decided over the whole roster, so it does not change with the group chosen; at a handoff, by the exhausted account's own list.
- Stop event `modelName` carries the raw model ID (fixture: [tests/fixtures/stop_quota_payload.json](../tests/fixtures/stop_quota_payload.json)).

### Behavior Across Scenarios

| Scenario | Rule |
| --- | --- |
| Pinned startup | Fails with `LaunchError` if the target account's known catalog excludes the model; allowed when catalog is unknown |
| Auto-rotation startup (`auto:<group>`) | Restricts candidates to the group's accounts supporting the model, failing if the group has fewer than two accounts or none qualifies; picks the first in `ranking.rank` (weight, earliest weekly reset, remaining quota; refused last) |
| Handoff on exhaustion | Derives constraint from the exhausted account's catalog and switches via `need.capable(peers.others, catalog)`, the other accounts of the exhausted account's group; when that family has no usable quota and the account has a group-mate, `failover.select_failover` tries the other family on the group including the current account, requiring a listed target model (`gemini-4-neon-xhigh` or `claude-sonnet-5-5-high`, else a listed same-family fallback) and any positive quota; keeps the session where it is, saying why, if neither family can take over (wait recovery includes the current account after a confirmed shortfall) |
| Proactive weekly-expiry move | `failover.select_expiring` keeps the session's model on the current family, or switches to the mapped target model of the other family for any target with positive quota; only accounts whose catalog lists the chosen target model are candidates |
| Resume | Explicitly passes `resume_args(..., model=need.model_id)` because the new account's default model may differ; a cross-family move writes the mapped model into `TurnTracker` and `SessionStatus.model` |
| Desktop UI | `startCandidates`, `modelChoices`, `canStartOn` and `groupStart` apply the same eligibility and count rules as the core; `quota.autoPick(…, group, …, modelId)` is a UI start-account preview (weight, earliest weekly reset and quota), while actual backend selection uses `ranking.rank` |

### UI Presentation

- Model dropdown lists only models offered by eligible candidates; under auto-rotation the candidates are the usable accounts of the chosen group, and partially supported models show "N accounts only" (or warn when only 1 account of the group offers it, meaning rotation won't switch).
- Mid-conversation account switches fall back to the target account's own default model (chosen by `agy`) with an explanation when the active model isn't available; unknown catalogs fall back to default selection.
- Unsupported accounts appear disabled with reasons in `AccountChoice`; pinned model stays locked during conversation resume, filtering compatible accounts only. A rotation group whose accounts cannot run the chosen model is treated the same way: while the model can still change, the group stays selectable and starts on the default model with a note; once the model is locked by a resume, it is disabled and says so.
- Gemini 4 Neon / Gemini 4 Carbon badge checks `available_models` for both Neon and Carbon IDs (ignoring Hydrogen, which all accounts already have); hidden when catalog is unknown.

## References

- Tests: [test_catalog.py](../tests/test_catalog.py), [test_warmup.py](../tests/test_warmup.py), [test_refresh_models.py](../tests/test_refresh_models.py), [test_ranking.py](../tests/test_ranking.py), [test_selection.py](../tests/test_selection.py), [test_selection_need.py](../tests/test_selection_need.py), [test_launch.py](../tests/test_launch.py), [test_supervisor_models.py](../tests/test_supervisor_models.py), [test_supervisor_cross_family.py](../tests/test_supervisor_cross_family.py), [test_supervisor_expiring.py](../tests/test_supervisor_expiring.py); frontend `desktop/src/domain/*.test.ts` and `NewSessionDialog*.test.tsx`.
- Fixtures: [agy_models_standard.txt](../tests/fixtures/agy_models_standard.txt), [agy_models_gemini4.txt](../tests/fixtures/agy_models_gemini4.txt).
