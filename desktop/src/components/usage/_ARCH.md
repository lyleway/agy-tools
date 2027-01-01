# usage — Usage Panel Parts

> Overall Architecture: [ARCHITECTURE.md](../../../../ARCHITECTURE.md) · Parent Module: [components — UI Components](../_ARCH.md)

## Overview

The parts of the usage statistics dialog (`dialogs/UsageDialog`): one period switch for the whole panel, the summary, the account table, the experimental quota-estimate card, the chart, the models, the activity heatmap and the notes.
Every part draws what `domain` prepared from the report (windows, bars, rows, cells and wording); none looks at the browser's clock and none reads anything itself — the panel gets all four period reports at once, so a switch is instant.

## File Inventory

| File | Role | Responsibility | I/O/P |
| --- | --- | --- | --- |
| `UsageAccounts.test.tsx` | Test | The account table: accounts with their four fixed windows and tokens (unused as a dash), alias, colour and avatar, cell hover details, the unattributed record last with its explanation, the empty and no-attribution-yet states, and accessible window labels. | — |
| `UsageAccounts.tsx` | Core | The account usage table: one row per account with its account colour/avatar and alias or local-part, columns for a rolling 5 hours, 7 days, 30 days and all time with exact counts in hover and assistive labels; the unattributed record last, the empty state, and the rolling-window and attribution notes. | ✅ |
| `UsageCards.test.tsx` | Test | The model list (each model with its tokens and share, the busiest first; a share too small to round to 1% kept visible; a hover saying what a model did; the models beyond the busiest few gathered into one row; the card kept in place, saying so, when no model was used), the heatmap (at least a quarter of a year with a cell per day, the busiest day brightest and an unused day dimmest, months named, the facts of the whole history with no busiest day when there was none) and the notes (where the numbers come from, what they leave out one line each). | — |
| `UsageChart.test.tsx` | Test | The chart: a bar for every day with today last, days without use marked, a gridline of a neat number at every step, the busiest day read out until a bar is looked at, today drawn against its week, a long history by the week so every day is counted, the card kept in place when nothing was used (the days bare, with a line saying so), and keyboard traversal of the bars with arrows, Home and End reading each day out. | — |
| `UsageChart.tsx` | Core | Daily or weekly bar chart on neat gridlines: the heading reads out the busiest bar, or the bar under the pointer or keyboard focus; one bar is in the tab order, with ←/→/Home/End moving and focusing bars in step; the bars rise with CSS alone and no timer runs; with nothing used it draws the days bare and says so, so the card keeps its place and size. | ✅ |
| `UsageHeatmap.tsx` | Core | Activity heatmap of the recent weeks (a cell per day, a column per week, the busiest brightest, a legend) with the facts of the whole history; it looks at the whole history, so a switch of period leaves it where it is. | ✅ |
| `UsageModels.tsx` | Core | Model rows: name, share bar, tokens and share, with the requests, cache, wait and estimated cost on hover; when no model was used the card stays in place and says so. | ✅ |
| `UsageNotes.tsx` | Core | What the numbers leave out, one line each (records not recognised, models without a price, …), and a last line saying the data comes from this machine alone. | ✅ |
| `QuotaEstimates.test.tsx` | Test | The experimental quota table: calibrated models with weights and three window values, headers and hover/assistive labels, formula and calibration source, uncalibrated models, missing-sample dashes and the empty state. | — |
| `QuotaEstimates.tsx` | Core | The experimental quota-estimate card of the usage panel: one row per calibrated model with per-token weight and 5h/week/month raw-token estimates, weighted/range hover details, and explicit non-official, formula and uncalibrated-model notes. | ✅ |
| `UsagePanel.tsx` | Core | One report's whole panel: the toolbar, the warning for conversations not read yet, the summary, the account table, the experimental quota-estimate card, the chart (restarted for each period), the models beside the heatmap, and the notes. | ✅ |
| `UsageSummary.test.tsx` | Test | The total with its unit and the exact count on hover, the period and the days it covers, the three parts in plain words with their numbers and hover explanations (a zero part not drawn but still listed), the four indicators (a dash and no unit where there is nothing to work out, each explaining itself on hover), and a period without use said in one line. | — |
| `UsageSummary.tsx` | Core | A large total in tokens with the bar of what it is made of, beside four indicators (requests, cache hits, wait for the first text, speed); a period without use says so in one line. | ✅ |
| `UsageToolbar.test.tsx` | Test | The period switch (the four periods named and the chosen one marked, a click, one tab in the tab order, the arrow keys around both ends with the focus, Home and End, other keys ignored) and the update status (when the numbers were read, an update under way that cannot be asked for again, a failure with its reason visible and on hover and forgotten when the next update starts, the refresh button). | — |
| `UsageToolbar.tsx` | Core | The one period switch with a sliding thumb (a tab list: arrows, Home and End), and on the right when the numbers were read, an update under way or failed (with the reason said in the visible status), and the refresh button, which is off while reading. | ✅ |

## Module Dependencies

- Depends on: [`desktop/src/components/ui`](../ui/_ARCH.md), [`desktop/src/domain`](../../domain/_ARCH.md), [`desktop/src/state`](../../state/_ARCH.md)
- Used by: [`desktop/src/components/dialogs`](../dialogs/_ARCH.md)
- External libraries: `react`
