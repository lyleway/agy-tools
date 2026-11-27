# domain — Domain Rules

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [desktop/src — Frontend](../_ARCH.md)

## Overview

Pure functions and types for ACP chat state reduction (`acp`, `acpReducer`, `acpEvents`), quota & health semantics, per-account model catalogs, New Session candidates & model options, proxy URL validation & credential masking, session phase states, Gemini 4 Neon/Carbon capability detection, and display formatting.
Zero dependency on React or the backend, enabling isolated unit testing.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `acp.ts` | Core | Pure ACP domain interfaces (`TimelineItem`, `ToolCallRecord`, `Attachment`, `PendingPermission`, `PendingElicitation`, `AcpEvent`, `AcpCommand`, `AcpSessionPayload`). | ✅ |
| `acpEvents.ts` | Core | Pure ACP lifecycle reducer mapping `ready`, `replay_start`/`replay_done`, `turn_start`/`turn_done`, `permission_request`, `elicitation_request`, `status`, `notice`, and `exit` to immutable state & desktop notification metadata. | ✅ |
| `acpReducer.test.ts` | Test | Unit tests for ACP timeline accumulation, thinking/tool-call merging, quota chunk stripping, and `turn_done` cleanup. | — |
| `acpReducer.ts` | Core | Pure reducer handling ACP `session/update` notifications (`agent_thought_chunk`, `agent_message_chunk`, `tool_call`, `tool_call_update`, `plan`, `config_option_update`, `available_commands_update`, `usage_update`) and quota-error tail suppression. | ✅ |
| `catalog.test.ts` | Test | Per-account model catalog compatibility rule tests. | — |
| `catalog.ts` | Core | Checks whether an account can run a given model ID; avoids false negatives when catalog is unknown. | ✅ |
| `format.test.ts` | Test | Tests for reset countdowns, compact durations, freshness ages, and path formatting. | — |
| `format.ts` | Helper | Presentation helpers formatting timestamps, countdown durations, filesystem paths, and account display labels. | ✅ |
| `gemini4.test.ts` | Test | Tests for Gemini 4 Neon/Carbon capability checks and aggregate account counts. | — |
| `gemini4.ts` | Core | Determines whether an account's model catalog supports both Gemini 4 Neon and Gemini 4 Carbon (`null` when unknown). | ✅ |
| `modelChoices.test.ts` | Test | Tests for New Session candidate filtering and grouped model option generation. | — |
| `modelChoices.ts` | Core | Computes eligible candidate accounts and per-family model choices with supporting account counts. | ✅ |
| `palette.test.ts` | Test | Account color assignment and persistence parsing tests. | — |
| `palette.ts` | Helper | Deterministic per-account color palette assignments consistent across sessions and quota bars. | ✅ |
| `proxy.test.ts` | Test | Proxy URL validation, scheme normalization, and credential masking tests. | — |
| `proxy.ts` | Core | Pure proxy address validation/normalization (`http`/`https`/`socks5`/`socks5h`) and credential-safe UI label formatting. | ✅ |
| `quota.test.ts` | Test | Quota calculation, health classification, auto-pick scoring, and refresh gating tests. | — |
| `quota.ts` | Core | Health/stale semantics, refresh cooldown/due checks, and auto-rotation account picking matching the core's rules. | ✅ |
| `region.test.ts` | Test | Region restriction mapping, country check URLs, and egress IP mark tests. | — |
| `region.ts` | Core | Google account region restriction detection, official country check URL builder, and recent egress IP display helpers. | ✅ |
| `session.test.ts` | Test | Tests for session lifecycle phases, effective model/mode/thought selectors, active indicators, title fallback, and connection errors. | — |
| `session.ts` | Core | Session lifecycle semantics mapping process/status payloads into UI phase, execution animation state, effective ACP config values, title, errors, and live account-switch eligibility. | ✅ |
| `tier.test.ts` | Test | Subscription tier parsing tests (`Ultra` / `Pro` / `Free`). | — |
| `tier.ts` | Core | Normalizes Cloud Code tier metadata into display badges and labels. | ✅ |
| `tray.test.ts` | Test | Tray summary formatting tests for active slot, quotas, and update labels. | — |
| `tray.ts` | Helper | Formats active slot and per-account health/quota summaries into compact lines for the OS tray tooltip. | ✅ |
| `types.ts` | Core | Canonical domain interfaces (`Account`, `Quota`, `Model`, `Session`, `SessionRequest`, `Health`) matching `agy-core` JSON and ACP payloads. | ✅ |
| `updateCheck.test.ts` | Test | Release version parsing and update availability comparison tests. | — |
| `updateCheck.ts` | Helper | Semver release parsing and current app version constant (`CURRENT_VERSION`). | ✅ |

## Module Dependencies

- Depends on: None
- Used by: [`desktop/src/bridge`](../bridge/_ARCH.md), [`desktop/src/components`](../components/_ARCH.md), [`desktop/src/components/dialogs`](../components/dialogs/_ARCH.md), [`desktop/src/components/ui`](../components/ui/_ARCH.md), [`desktop/src/state`](../state/_ARCH.md)
