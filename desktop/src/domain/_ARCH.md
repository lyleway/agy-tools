# domain — Domain Rules

> Overall Architecture: [ARCHITECTURE.md](../../../ARCHITECTURE.md) · Parent Module: [desktop/src — Frontend](../_ARCH.md)

## Overview

Pure functions and types for quota & health semantics, per-account model catalogs, rotation groups, account weight and alias rules (reading a typed weight), New Session candidates & model options, network proxy rules (address validation, credential masking, how the setting reads on screen), session phase states, Gemini 4 Neon/Carbon capability detection, display formatting, release-notes reading, and the data behind the update prompt.
The usage statistics live here too: the report's types, how its numbers are written (the same words and rounding as the text report), and the windows, bars, rows and cells the panel draws from it.
Zero dependency on React or the backend, enabling isolated unit testing.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `accountTraits.test.ts` | Test | Reading a typed weight: whole numbers with or without surrounding spaces, and nothing else (signs, decimals, text, empty, numbers too long to mean anything); a number out of range is still a number, left to the core to refuse. | — |
| `accountTraits.ts` | Core | The limits an account's weight and alias keep (weight 1 to 100, 50 until set; alias up to 32 characters) and `parseWeight`, which reads what was typed; whether a weight or an alias is acceptable stays with the core. | ✅ |
| `calendar.test.ts` | Test | Calendar days as whole numbers: counted from 1970-01-01 and written back, over the end of a month and of a year, the weekday with Monday as 0, the Monday of a week (a Sunday still belonging to the week before the next Monday), and the same answers in the zones furthest east and west. | — |
| `calendar.ts` | Helper | Calendar days as whole numbers, independent of the time zone and of daylight saving: reading and writing `YYYY-MM-DD`, the weekday and the Monday of a week. | — |
| `catalog.test.ts` | Test | Per-account model catalog compatibility rule tests. | — |
| `catalog.ts` | Core | Checks whether an account can run a given model ID; avoids false negatives when catalog is unknown; `capable` keeps the accounts of a pool that offer a model, deciding whether the model is held over the whole roster like the core does. | ✅ |
| `format.test.ts` | Test | Tests for reset countdowns, compact durations, freshness ages, path formatting, and the label naming the account being refreshed. | — |
| `format.ts` | Helper | Presentation helpers formatting timestamps, countdown durations, filesystem paths, account display labels, and the label naming the account being refreshed. | ✅ |
| `gemini4.test.ts` | Test | Tests for Gemini 4 Neon/Carbon capability checks and aggregate account counts. | — |
| `gemini4.ts` | Core | Determines whether an account's model catalog supports both Gemini 4 Neon and Gemini 4 Carbon (`null` when unknown). | ✅ |
| `migration.test.ts` | Test | The move from the other tool as the window reads it: account counts (a login waiting in the keychain comes over), when there is anything to move or offer, the lines said about an account and the settings, and what agy管家 takes over and what goes. | — |
| `migration.ts` | Core | Types of the plan and the undo result as the core reports them, the judgments the window needs (`worthOffering`, `nothingToDo`, `canStart`, `tally`), and the lines said to the user about accounts, carried settings, takeover and removal. | ✅ |
| `modelChoices.test.ts` | Test | Tests for New Session candidate filtering (an account or a rotation group), where a group starts and whether it can start on the model chosen, and grouped model option generation. | — |
| `modelChoices.ts` | Core | Computes eligible candidate accounts (one account, or the usable members of a rotation group), where a group starts (`groupStart`: on the chosen model, else on the default one unless the model is fixed), whether a choice can start (`canStartChoice`), and per-family model choices with supporting account counts. | ✅ |
| `palette.test.ts` | Test | Account color assignment and persistence parsing tests. | — |
| `palette.ts` | Helper | Deterministic per-account color palette assignments consistent across sessions and quota bars. | ✅ |
| `proxy.test.ts` | Test | Proxy URL validation, scheme normalization, credential masking, how the setting reads on screen (off, manual, found, nothing found, the terminal environment going first, an address that does not answer), and the hosts that skip the proxy as typed and as read. | — |
| `proxy.ts` | Core | Pure proxy address validation/normalization (`http`/`https`/`socks5`/`socks5h`), credential-safe UI label formatting, the types of the core's network proxy setting, and the one sentence that says which proxy sessions will use. | ✅ |
| `quota.test.ts` | Test | Quota calculation, health classification, quota-first ordering, refresh gating, and stale-reason tests. | — |
| `quota.ts` | Core | Health/stale semantics (timeout, query error, and login failures read differently), refresh cooldown/due checks including accounts flagged `recheck`, auto-rotation account picking within a rotation group matching the core's rules (`autoPick` needs two accounts in the group, `bestAccount` ranks a pool), and `orderByQuota`, the display order that lists accounts with quota left first (stable, clock-aware, never fed back into picking); `verifyUrlOf` is the one place that decides when Google's verification link is offered; `unlistedWindowNote` is the one place that decides when a window without a figure is explained as left out of the report; `isSpent` is the one place that decides when an account counts as having used up every family (certain answers only). | ✅ |
| `quota.autoPick.test.ts` | Test | Picking within a rotation group: the member with the most left in the family, list order on ties, never another group's account, two accounts needed, only accounts that can run the model once it is known, unknown quota and partly listed windows, refused accounts never picked, and the best usable account of a pool. | — |
| `quota.spent.test.ts` | Test | When an account counts as spent: every family has a read, empty window; never while a family can run, after a window has reset, for a family the report does not list, or while the quota was not read. | — |
| `quota.window.test.ts` | Test | The hover note for a window without a figure: given only for a quota that was read and whose report leaves the window out, never before the quota is read or for a window that has a figure. | — |
| `region.test.ts` | Test | Region restriction mapping and country check URL tests. | — |
| `region.ts` | Core | Google account region restriction detection (from the quota answer) and the official country check URL builder. | ✅ |
| `releaseNotes.test.ts` | Test | Release-notes reading tests: headings, list grouping, bold/code spans (code allowed inside bold), Windows line endings, and everything else staying plain text. | — |
| `releaseNotes.ts` | Core | Turns a release description into headings, lists, and paragraphs of plain-text spans (bold, code, text) so the update prompt can render it without ever injecting markup or links. | ✅ |
| `rotation.test.ts` | Test | Tests for the `auto:<group>` session target (written and read back, an account's e-mail is none), a stored bare `auto` read as `auto:默认` with every other target left alone, the groups in use in first-seen order, a group's accounts, the groups with at least two accounts, and the snapshot with the Antigravity app's group set or cleared. | — |
| `rotation.ts` | Core | Rotation groups as the window reads them: the `auto:<group>` session target (and a stored bare `auto` read as the group `默认`, where the core puts the whole pool), the groups in use, a group's accounts, the groups with at least two accounts (the ones the Antigravity app can switch within), and the snapshot with the app's group set or cleared; the core alone names, stores and normalizes them. | ✅ |
| `session.test.ts` | Test | Tests for session lifecycle phases, the presentation of every activity (working, subagents, waiting for the user, failed, idle, stopped), what each state means for switching and unread, title fallback, account/mode labels (including the group an automatic session rotates in), connection errors, and which status reports bring news of a quota running out. | — |
| `session.ts` | Core | Session lifecycle semantics mapping process/status payloads into UI phase, the display state (what a running session is doing or waiting for) with its label, tone and mark, whether a turn is under way or the user is wanted, title, errors, whether and in which group a session rotates, and whether a status report brings news that a quota ran out. | ✅ |
| `terminal.test.ts` | Test | How the link states and the `agy` function state read as a whole (on, off, partial, custom, unsupported), the commands all linked, and those something else blocks. | — |
| `terminal.ts` | Core | Types of the terminal commands' status as the core reports it, their reading as one setup (`setupOf`), and the display switches (`DisplayItem`, `DisplaySettings`). | ✅ |
| `tier.test.ts` | Test | Subscription tier parsing tests (`Ultra` / `Pro` / `Plus` / `Free`, the free plan under each name agy gives it). | — |
| `tier.ts` | Core | Normalizes the plan name `agy` reports for an account into display badges and labels (`Ultra`, `Pro`, `Plus`, `Free`; a plan it does not know keeps its own name). | ✅ |
| `tray.test.ts` | Test | Native tray summary tests covering slot label, quota-first account lines, unavailable reasons, and the update label. | — |
| `tray.ts` | Core | Formats the active slot and each account (accounts with quota left first) into menu bar tray lines with tier, quotas, or the reason an account cannot be used. | ✅ |
| `types.ts` | Core | Canonical domain interfaces (`Account` with its rotation group, weight and alias, `Quota`, `Model`, `Session`, `SessionRequest`, `Health`, and the snapshot with the account the Antigravity app uses, present only where it can be switched, and the group it switches within by itself, present only while one is chosen and has an account) matching `agy-core` JSON payloads and IPC payloads. | ✅ |
| `updateCheck.ts` | Core | The release the backend found (`ReleaseUpdate`, including its notes), the official agy CLI version report (`AgyCliVersion`; a null version is unknown), the running app version, and the background/focus update-check intervals (a failed check retrying on the next focus after a short interval instead of the full cooldown). | ✅ |
| `usage.ts` | Core | The usage report as `agy-core stats --all-periods` gives it (periods with their names, totals, models, cost, overview, coverage), reduced to the fields the panel reads. | ✅ |
| `usageChart.test.ts` | Test | The neat scale (a top above the largest bar, a bar that is exactly a top kept under it, the tallest bar never under two thirds of the chart) and the days a period draws: a week or a month ending at the report's today and not the clock's, today against its week, labels and titles, all time by the day while short and by the week after with every day counted once, a week of one day, the year of an older day, and nothing used. | — |
| `usageChart.ts` | Core | Which days or weeks a period draws, their tokens, labels and readouts, and the neat scale that frames them; the window comes from the report's own dates, never the browser's clock. | ✅ |
| `usageFormat.cases.json` | Helper | What the text report writes for borders, exact halves and random sizes, generated by the core (`python -m tests.usage_sample`). | — |
| `usageFormat.test.ts` | Test | Number, money, percentage, wait, speed, share, date and clock writing, and every case the text report wrote (exact halves round to even as there). | — |
| `usageFormat.ts` | Core | How the panel writes numbers: the text report's words and rounding (万 and 亿, exact halves to even), plus a share that never rounds a small part away and the time of day. | ✅ |
| `usageHeatmap.test.ts` | Test | Brightness levels by the logarithm of the day's tokens, at least twelve weeks and up to half a year, columns from Monday with days to come left empty, brightness by the busiest day shown (an older day not counting), and the month names that fit. | — |
| `usageHeatmap.ts` | Core | The activity heatmap's weeks, cells and month labels from the whole history, drawn by the same rules as the text report's. | ✅ |
| `usageModels.test.ts` | Test | Model families by id or name in any letter case, rows with their share of the period and hover detail, the models beyond the fifth merged into one row so that nothing is lost, no share when nothing was used, and what was never measured left out of the hover. | — |
| `usageModels.ts` | Core | The model rows of a report: the busiest few, the rest as one, each with its share of the period, the family that decides its colour, and a hover detail. | ✅ |
| `usageNotes.test.ts` | Test | Why a report is empty (a first-time user; a layout this version cannot read only when every conversation is in one), a period's dates, the unread-conversations warning and only then, what the numbers leave out (unreadable records, models without a price, prices that do not work), and the cost line (what it is made of, not a bill, a saving too small to name left out, no price for any model). | — |
| `usageNotes.ts` | Core | What the panel says beside the numbers: why there are none, what they leave out, and what the cost is made of. | ✅ |
| `usageParts.test.ts` | Test | The three parts of the total in drawing order, adding up to it, with the thinking named only when there was some. | — |
| `usageParts.ts` | Core | What a period's tokens are made of: newly read, written, served from the cache. | ✅ |

## Module Dependencies

- Depends on: [`desktop/src/bridge`](../bridge/_ARCH.md) (only the `TraySummary` type, in `tray.ts`)
- Used by: [`desktop/src/bridge`](../bridge/_ARCH.md), [`desktop/src/components`](../components/_ARCH.md), [`desktop/src/components/dialogs`](../components/dialogs/_ARCH.md), [`desktop/src/components/ui`](../components/ui/_ARCH.md), [`desktop/src/components/usage`](../components/usage/_ARCH.md), [`desktop/src/state`](../state/_ARCH.md)
