# 账号轮换 BUGFIX 日志（2026-12-04 至 2026-12-10）

> 整体架构：[ARCHITECTURE.md](../ARCHITECTURE.md) · 模块：[agylib](_ARCH.md) · 相关方案：[ACCOUNT_ROTATION_SYSTEM.md](ACCOUNT_ROTATION_SYSTEM.md)
>
> 记录规则：每 7 天一个文件，自该组第一条记录当天起算，同一功能模块的 bug 记在一起；下一组从 2026-12-11 起，文件名 `ACCOUNT_ROTATION_20261211_20261217_BUGFIX_LOG.md`。条目只写当前结论，被推翻或过时的描述随时改掉。

## 总览

| 编号 | 问题 | 出现版本 | 修复版本 | 修复轮次 | 状态 |
| --- | --- | --- | --- | --- | --- |
| ROT-01 | 自动换号误报「其余账号额度均不足」，另一个轮换账号明明有额度 | `b56094d`（App 1.0.2，出问题时本机运行的构建）；拒绝跳过部分由 `bc3977d`（2026-11-21）引入 | `a3ccc97`、`93bc20e`、`67460ee`、`96111db`、`9134f4a`（均 2026-12-04）；`1f240ee`、`8f9b886`（2026-12-05，放弃时的日志细节） | 2 | 已修复，2026-12-04 装入本机，随 1.0.3 发布；日志细节已合入 main，随 v1.0.4 发布（2026-12-05），2026-12-06 随 v1.0.5 装入本机 |
| ROT-02 | AUTO 启动会话时轮换池账号都被缓存标为已拒绝，`choose_account` 抛 `IndexError` | `bc3977d`（2026-11-21），`b56094d` 同样含有 | `a3ccc97` | 1 | 已修复，2026-12-04 装入本机，随 1.0.3 发布 |
| ROT-03 | 测试 `test_sigterm_while_probing_stops_without_relaunching` 在机器繁忙时偶发 `143 != 0` | `263fd40`（2026-11-27） | `96111db` | 1 | 已修复（仅测试） |
| ROT-04 | agy 自己更新后，自动切换还能不能用没人检查：终端只有一行要手动跑自检才会消失的提示，桌面会话什么提示也没有 | `9cf7ff0`（2026-11-16，只有手动自检和「尚未通过自检」提示）；`1df7752`（2026-11-27，桌面会话入口 `cli_sessions.py` 没有接入） | `d59a6e7`（2026-12-05） | 1 | 已合入 main，随 v1.0.5 发布（2026-12-06），当日装入本机 |
| ROT-05 | 官方报告只列出部分额度窗口（如只有 Gemini 每周）的账号：汇总处的 Gemini 与「最低」显示 `—`，轮换里记为没有额度 | `9cf7ff0`（2026-11-16，核心 `score`）、`09c8fee`（2026-11-18，桌面端 `remaining`），均随 v1.0.0 起发布 | `735c145`（2026-12-06），补测试 `eca176d`，没有数字的分窗口加悬停说明 `3741297` | 1 | 已合入 main，2026-12-06 随 v1.0.5 装入本机；悬停说明随 v1.0.6 发布（2026-12-07）；本机应用 2026-12-08 重装，核心与 `e8a1ba9` 一致，界面未核实 |
| ROT-06 | 探测已读到完整的额度报告，却被记成失败 `(-1, 'exited')`：agy 在探测最后一次查看与清理之间退出，macOS 对这个还没被回收的进程组拒绝终止信号（`EPERM`），异常把成功的结果改写了；表现为测试 `test_other_open_calls_do_not_fail_the_probe` 偶发失败 | `410fb7c`（2026-11-25，`kill_process_tree` 只忽略「进程组不存在」），首个标签 `v1.0.3`，v1.0.4、v1.0.5 同样含有 | `6a0df28`（2026-12-06） | 1 | 已合入 main，随 v1.0.6 发布（2026-12-07）；本机应用 2026-12-08 重装，核心与 `e8a1ba9` 一致，已含修复 |
| ROT-07 | 添加账号的伪终端子进程在 exec 之前收到终止信号，会在子进程里解开调用方栈的副本；表现为测试 `test_the_app_going_away_counts_as_cancelling` 偶发失败（v1.0.5 发布提交的 CI 上出现过一次） | `cd0d0c1`（2026-11-18，添加账号在 `exit_on_termination` 下用 `pty.fork()`，同一提交加入该测试），首个标签 `v1.0.0` | `2fa2905`（2026-12-06） | 1 | 已合入 main，随 v1.0.6 发布（2026-12-07）；本机应用 2026-12-08 重装，核心与 `e8a1ba9` 一致，已含修复 |
| ROT-08 | agy 已提示「Third-party quota reached … Resets in 4h59m45s」，账号卡片上该账号的 Claude • GPT 却仍显示 5 小时、每周「已重置」100%，用户以为还有额度 | `9cf7ff0`（2026-11-16，`events.py` 只认 `Individual quota reached`，别的 429 措辞只当「没能确认原因」）；`60e6767`（2026-12-04，状态栏载荷整份覆盖缓存）；桌面端会话汇报状态时从不重读账号（`wiring.ts`） | `318697b`、`83ba3b6`（2026-12-07）；`e8a1ba9`（2026-12-08，Claude / GPT 限额改为换号） | 2 | 已修复，随 v1.0.11 发布（2026-12-08）；本机应用 2026-12-08 重装（版本标着 1.0.10），核心与 `e8a1ba9` 一致，界面未核实 |
| APP-01 | 安装后启动应用，界面停在「没有找到 Antigravity」，账号为空 | `09c8fee`（2026-11-18）起：`shell_env.rs` 以启动者的环境为底，`HOME` 跟着启动者走 | `5610a0f`（2026-12-04） | 1 | 已修复，随 1.0.3 发布并装入本机，2026-12-05 端到端验证通过；界面补充「已查找」路径（`4c699c4`）2026-12-05 装入本机，随 v1.0.4 发布（2026-12-05） |

这些修复（ROT-01 的第 2 轮、ROT-04 至 ROT-08 除外，见状态列）随 App 1.0.3 发布。应用的版本号分不出构建（同一版本号可以装着不同的修复），所以本文的「版本」都指提交。APP-01 不是选号问题，而是安装 ROT-01、ROT-02 的修复时碰到的桌面端启动问题，同一次安装里暴露，记在同一组。ROT-04 也不是选号错误，是用户问「agy 升级会不会提醒」时查出的缺口，属于同一个自动切换功能，记在同一组。ROT-05 是用户问「这个账号的额度显示不对吧」时查出的：同一个额度判断在桌面端与核心里各有一份，两份读「缺数据」的规则一致地偏严，也记在同一组。ROT-06 是 ROT-05 验证时撞上、当时没查出原因的偶发测试失败，ROT-07 是 v1.0.5 发布提交的 CI 上的一次偶发失败；两者都是早就存在的竞态，不是选号逻辑，但前者会让一次成功的探测变成失败，也记在同一组。ROT-08 是用户看到 agy 报额度用尽、而额度卡片仍显示 100% 时查出的：额度用尽的事实在报错当场没有进入额度缓存，选号与展示读的正是这份缓存，所以也记在同一组。

## ROT-01 自动换号误报「其余账号额度均不足」

### 现象

自动轮换会话额度耗尽后，界面提示「其余账号额度均不足，保持当前会话」，没有切换，而另一个轮换账号当时有额度（用户反馈，2026-12-04）。

### 出现版本与时间

- 出问题时用户所在的构建是 `b56094d`（App 1.0.2，`agy-manager` 装入时间 2026-12-03 13:32:59）。依据：旧构建现存于 `~/.cache/agy-tools/app-backup/Agy 管家.app.pre-rotation-fix-20261204-185622`，其 `Contents/Resources/core/agylib` 与 `git archive b56094d agylib` 做 `diff -rq`，只差没有打进包的 `.md`。
- 事件日志（`~/.cache/agy-tools/events.log`）里的记录：`2026-12-04 17:22:30 [pid 93658] qyayun2023: 其余账号额度均不足，保持当前会话`。24 分钟后另一个会话也在 qyayun2023 额度用尽时换号，选中了 qyayun2020（剩余 65%，`17:46:21 [pid 16310]`）。17:22 那一次候选账号各自是什么状态，当时没有记录。
- 「跳过缓存里已拒绝账号」由 `bc3977d`（2026-11-21 19:39，提交说明写明 `rank` 跳过已拒绝账号）引入；备份目录 `Agy 管家.app.pre-quota-tiers-20261121-201916` 标明该构建约在 2026-11-21 20:19 装入本机。
- 「换号当时的询问失败或被拒绝就当没额度」在 `b56094d` 里同样成立（回放见下），更早的提交没有逐个回放。
- 「退避期内的失败不再询问」只存在于 `0a53d8c`（2026-12-04 11:56，选号改走 `refresh_stale`）之后、`a3ccc97` 之前的提交；用户那次运行的 `b56094d` 早于 `0a53d8c`，没有它。
- 用户那一次具体属于哪种情形无法确定：`b56094d:agylib/supervisor.py:309` 的 `self._give_up(need.shortage(candidates))` 不带任何细节，日志里没有候选账号的状态。

### 修复版本与时间

2026-12-04：`a3ccc97`（核心）、`93bc20e`（桌面端缓存有效期与核心保持一致）、`67460ee`（旁修一处 win32 类型检查错误）、`96111db`（兜底只认显示过额度的报告，SIGTERM 测试去掉定时器）、`9134f4a`（文档与本日志）。同日构建并装入 `/Applications/Agy 管家.app`（核心文件与最终提交逐个一致，`codesign -v --deep --strict` 通过）；被替换的旧构建留在 `~/.cache/agy-tools/app-backup/Agy 管家.app.pre-rotation-fix-20261204-185622`。

### 根因

一个候选账号只按缓存里「最新一次回答」判断，回答不是额度报告（拒绝、失败、没登录）时，一律当作「没额度」。五种情形都落到同一个出口：

| 情形 | 发生了什么 | 代码位置（修复前） |
| --- | --- | --- |
| S1 区域拒绝 | 缓存写着 `unsupported_region`，24 小时内不再询问，`rank` 直接把它排除 | `b56094d:agylib/selection.py:129` |
| S1b 账号拒绝 | `ineligible` 同上 | 同上 |
| S2 退避 | 失败还在 60 秒到 30 分钟的退避期内不再询问，之前的好报告也被忽略（仅 `0a53d8c` 之后、修复之前的提交） | `fd8c64e:agylib/usage_cache.py` 的 `needs_probe` |
| S3 换号时询问失败 | 超时或断连得到 -1 分，被跳过 | `b56094d:agylib/selection.py:140` |
| S4 换号时询问被拒绝 | 区域或资格被拒得到 -1 分，被跳过 | 同上 |

没有任何候选得分时 `pick_account` 返回 `None`，监管器把它说成「其余账号额度均不足」（`b56094d:agylib/selection.py:82`）。

导致本 bug 的改动是 `bc3977d`（2026-11-21）：为省探测，它让 `rank` 跳过缓存里已拒绝的账号，并把拒绝缓存 24 小时。它的前提「拒绝跟着账号走，再问只会再听一遍」（`b56094d:agylib/selection.py` 里 `rank` 的注释）对区域拒绝没有验证过。

区域拒绝的一部分判定来自连接本身：旧探测把 `UNSUPPORTED_LOCATION`、`UNKNOWN_LOCATION`、`RESTRICTED_NETWORK` 映射成同一状态（`0a53d8c^:agylib/cloud_parse.py:27`），本机代理客户端也为 agy 记录了固定节点和被拒节点（`~/Library/Application Support/sparkle/sparkle-agy-state.json` 的 `pin`、`rejections`）。据此推断，区域拒绝会随代理出口变化；这一点没有实测。

### 修复了什么

- `agylib/selection.py`：除新鲜的 `ok` 报告外，候选账号的任何回答（失败、拒绝、没登录，无论多新）都用 `refresh_stale(need_report=True)` 重新询问；重问仍失败时，用最后一份显示过额度的好报告兜底（`Choice.confirmed=False`，切换提示写明「这次没能确认」），登录失效（`auth_failed`）与「上次显示已用完」不兜底（`selection.py:172-186`）；没有可用账号且有候选没查清时抛 `UnjudgedAccountsError`，「额度均不足」只在每个候选都给出新鲜报告且都没额度时才说（`selection.py:246-250`）；`rank` 把已拒绝账号排到最后而不是丢掉。
- `agylib/usage_cache.py`、`agylib/quota.py`：`unsupported_region` 不再按 24 小时缓存，和报告一样 30 分钟，只有 `ineligible` 保持 24 小时；`needs_probe` 新增 `need_report`（`usage_cache.py:130`）。
- `agylib/supervisor_settings.py`：放弃后的冷却从 600 秒降到 60 秒（`supervisor_settings.py:32`）。
- `agylib/supervisor_messages.py`：切换提示区分「剩余 X%」与「上次查到剩余 X%，这次没能确认」。
- `desktop/src/domain/quota.ts`：`unsupported_region` 与核心保持同一有效期（`quota.ts:298-299`）。
- 第 2 轮（`1f240ee`、`8f9b886`，2026-12-05）：`agylib/selection.py` 的 `pick_account` 在每个候选都给出新鲜报告且都没额度时返回 `Shortfall`（原来返回 `None`），`detail` 逐个写出候选在该模型家族各窗口的剩余额度，报告里没有数据的窗口写「无数据」（`selection.py:50-54`、`189-194`、`250`）；`agylib/supervisor.py` 把它写进事件日志，接在照旧的提示后面（`supervisor.py:328`）。桌面通知和会话状态里的提示文字不变，选号结果与询问顺序不变。四个窗口的显示名收进 `agylib/quota.py` 的 `BUCKET_LABELS`，终端的额度视图 `render.py` 共用；`BUCKET_KEYS` 由它推出（`8f9b886`），两处不会分叉，否则放弃时拼日志会因缺显示名抛 `KeyError`。

### 回放结果

同一组场景在三棵树上回放：旧构建 `b56094d`、修复前一个提交 `fd8c64e`（都用 `git archive` 解到临时目录）、修复后的工作树。候选只有账号 b，b 此刻被询问会回答 30%。`b56094d` 的选号不经过缓存刷新而是实时探测，用的是按它的接口写的等价脚本。

| 场景 | `b56094d` | `fd8c64e` | 修复后 |
| --- | --- | --- | --- |
| S0 对照：b 的回答是 `ok` 30%（后两棵树里是 5 秒前的新鲜报告） | 选中 b（实时探测 1 次） | 选中 b | 选中 b，不询问 |
| S1 区域拒绝 5 秒前入缓存 | `None`（0 次询问） | `None` | 询问 1 次，选中 b（30%） |
| S1b `ineligible` 5 秒前入缓存 | `None`（0 次询问） | `None` | 询问 1 次，选中 b（30%） |
| S2 `ok` 报告之后 5 秒前超时 | 不适用（每次都实时探测） | `None` | 询问 1 次，选中 b（30%） |
| S3 过期 `ok` 报告，换号时探测超时 | `None` | `None` | 选中 b（30%，标明未确认），询问 2 次 |
| S4 无缓存，换号时探测被区域拒绝 | `None` | `None` | 抛 `UnjudgedAccountsError`「没能确认其余账号的额度…」 |

### 解决了什么

- S1、S1b、S2、S3、S4 五种情形不再被说成「额度均不足」：能再问的再问，问不到时用上次显示过额度的报告，再不行就如实说「没能确认」，并把每个候选的状态写进日志。
- 「其余账号额度均不足」现在只在每个候选都给出新鲜报告、且报告里这个模型家族没有可用额度时才出现。「没有可用额度」包括用尽，也包括报告里根本没有该家族的额度行（`score` 记为 -1，`selection.py:139-148`）：2026-12-05 本机缓存里 `yululiu2018`（Trial）的 Claude 两行就是这样，按这条规则它不会被选去接 Claude 会话。
- 区域拒绝不再被锁 24 小时；放弃后 60 秒内就会重新判断。
- 「其余账号额度均不足」再次出现时，事件日志同一行的括号里写着每个候选在该家族各窗口剩多少，能当场分清是真用尽（0%）还是该家族没有额度行（无数据），不必再拿事后会被刷新覆盖的缓存去核对。格式例（按本机 2026-12-05 的缓存生成，不是真实事件）：`yululiu2018@gmail.com: Gemini 每周 0%, Gemini 5小时 100%`。

### 验证

最终工作树（`96111db` 与 `9134f4a` 都已提交时）：

- `ruff check agylib/ tests/ bin/` 通过；`mypy agylib/ tests/` 与 `mypy --platform win32 agylib/ tests/` 都通过（113 个文件）；改动过的 15 个 Python 文件 `ruff format --check` 通过。
- `pytest`：622 通过，3 跳过，1 个 warning。warning 是 `test_add_account` 里 `forkpty` 的 `DeprecationWarning`，在 `fd8c64e` 树上单独运行同样出现，与本次改动无关，未处理。
- 桌面端：`tsc`、`eslint` 无输出，`vitest` 32 个文件 336 个用例通过。
- 变异验证：对新规则做 8 处变异（不重问、不兜底、拒绝仍缓存 24 小时、`rank` 又丢掉已拒绝账号、不抛 `UnjudgedAccountsError`、`need_report` 被忽略、登录失效后仍兜底、显示已用完的旧报告仍兜底），每一处都被新用例抓住。
- 真实账号冒烟（2026-12-04，本机三个账号，实时槽位账号被排除）：Gemini 家族两个候选都给出新鲜报告且都没有 Gemini 额度（一个 5 小时窗口 0%，一个每周窗口 0%），返回 `None`，13.7 秒；Claude 家族选出 `qyayun…`，100%，已确认，5.1 秒。

第 2 轮（`8f9b886` 提交时的工作树，2026-12-05）：

- `ruff check agylib/ tests/ bin/ scripts/`、`ruff format --check` 通过；`mypy agylib/ tests/` 与 `mypy --platform win32 agylib/ tests/` 都通过（115 个文件）。
- `pytest`：633 通过，3 跳过，1 个 warning（同上，`forkpty`，与本次无关，未处理）。Windows：手动触发 CI（`workflow_dispatch`，只跑 Python 任务）在 `5200e2a` 上通过，`ruff`、`mypy`（host 与 win32，115 个文件）、`pytest`（585 通过，51 跳过）；`8f9b886` 在本机重跑 `ruff`、`mypy`（host 与 win32）、完整 `pytest` 通过。
- 变异验证：8 处变异（监管器丢掉细节、`pick_account` 返回空细节、缺失窗口按 0% 算、细节不分家族、0% 当作有额度、窗口显示名改写、没查清的候选记成没额度、有候选没查清时仍返回 `Shortfall`），每一处都被用例抓住；显示名改写还会被 `test_render.py` 的字节级对照抓住。
- 旧提交对照：`git archive 95a06fd agylib` 的旧选号与新选号在同一个脚本里回放 6000 个随机场景（随机的候选回答、缓存里的拒绝与失败、缺失的窗口、三种家族），结果与询问顺序逐字节相同（2531 选中、2629 抛 `UnjudgedAccountsError`、840 额度均不足）；840 条细节格式都符合，列出的候选与询问顺序一致。
- 只读演示：用本机真实缓存生成文字，`yululiu2018@gmail.com` 的 Gemini 是 `Gemini 每周 0%, Gemini 5小时 100%`，Claude 是 `Claude 每周 无数据, Claude 5小时 无数据`。没有重新探测真实账号，也没有触发真实的额度耗尽。

### 遗漏了什么

1. 首版修复（`a3ccc97`）里，探测失败后「最后一份好报告」即使显示 0% 也会兜底，探测失败时仍会说「额度均不足」。同日自查发现，`96111db` 改为只有显示过额度的报告才兜底，新增 2 个用例；把 `if remembered > 0` 改成恒真后这 2 个用例都失败。
2. 没有在真实的出口变化下复现过「区域拒绝随出口消失」，上面的结论是依据代码与本机代理状态的推断。
3. 没能确定用户那一次具体属于哪种情形（旧日志不留细节）。现在两条放弃路径都留细节：「没查清」由 `UnjudgedAccountsError.detail` 写每个候选的状态，「额度均不足」由 `Shortfall.detail` 写每个候选各窗口的剩余额度（第 2 轮）。后一种格式只经用例、旧新对照和本机缓存的只读演示验证，还没有在真实的额度耗尽事件里见到。
4. 没有 Windows 物理机上的使用验证，Windows 上只有 CI 的结果：`56fa197` 的 windows-latest 任务里 `ruff`、`mypy`（host 与 win32）、`pytest`、桌面端 `cargo test` 与 `clippy -D warnings` 都通过。没有在桌面端界面上点按验证（桌面端只跑了 `tsc`、`eslint`、`vitest`）。
5. 修复版 2026-12-04 装入本机后，`events.log` 没有再出现换号或放弃的记录（最后一条是 17:46:21，早于安装；2026-12-05 12:19 查看），额度耗尽后的真实换号还没有被复核。
6. 第 2 轮的日志细节不改变选号结果（上面 6000 个场景的新旧对照一致），所以没有为它单独重装；随 v1.0.4（2026-12-05 发布）发布，2026-12-06 装入 v1.0.5 后在本机生效（此前本机的 1.0.3 放弃时只写固定文案）。

### 导致了什么（代价与行为变化，不是缺陷）

- 换号时每个候选最多多问一次 agy，失败时再重试一次；探测超时 60 秒，网络异常时一个候选最长约 2 分钟（按超时设置推算，没有实测整体耗时）。
- `unsupported_region` 从 24 小时缓存改为 30 分钟：区域被拒的账号 24 小时内最多被探测 48 次，原来是 1 次。`bc3977d` 为省探测做的分档优化因此让出一部分（它的实测：探测总次数 1728 降到 346，拒绝账号 96 次降到 1 次）。
- 放弃后的冷却 60 秒：网络持续异常时每分钟最多重新判断一轮，每轮每个候选至多两次 agy 进程。
- 「额度均不足」那一行事件日志变长：每个候选一段，按 6000 个随机场景里的 1293 段统计平均 47 个字符，最长 66 个；场景里的邮箱只有 1 个字符，本机真实邮箱约 20 个字符，据此推算真实每段约 67 个字符（推算，没有实测）。没有新增询问或文件读写。

### 踩坑经验

1. 缓存里的「拒绝」「失败」是对当时那一次询问的回答，不是账号的属性。凡是据此做「没有」的决定（换号、跳过），必须在决定当下重新询问。同一类错误已出现两次：`9338885`（2026-11-28）把 `UNSUPPORTED_CLIENT` 误判成 `ineligible` 并缓存 24 小时，这次是选号信任缓存里的拒绝与失败。
2. 做「省探测」的优化时，先写明被省掉的那次询问原本在保证什么，并配用例。`bc3977d` 的用例只验证了「跳过了」，没有验证「跳过之后换号仍然正确」。
3. 用脚本化的选号函数测监管器，测不出选号函数自己的判断错误；需要「真实的刷新逻辑加脚本化的 agy」的用例（`PickWithRefreshTest`）。
4. 放弃路径必须留下原因。旧的 `_give_up` 只写固定文案，所以这次无法判断用户碰到的是哪种情形。第 1 轮只补了「没查清」一路，「额度均不足」一路到第 2 轮才补：改放弃路径时，要把它所有出口一起过一遍。
5. 「没查清」和「没额度」是两件事，不能共用 `None`。现在是三种结果：选出账号（`Choice`）、`Shortfall`（每个候选都有新鲜报告且都没额度）、`UnjudgedAccountsError`（有候选没查清）。
6. 验证修复要拿旧提交做对照：`git archive <旧提交> agylib tests | tar -x -C /tmp/old`，同一份回放脚本在新旧两棵树上各跑一遍，旧的出错、新的通过，才算证据。

### 修复统计与根治反思

- 修复轮次 2；提交 7 个（`a3ccc97`、`93bc20e`、`67460ee`、`96111db`、`9134f4a`、`1f240ee`、`8f9b886`，之后只改本日志的补充提交不计）；首版遗漏 1 处，同日补上；第 2 轮补上「额度均不足」一路的日志细节。
- 同类错误（把一次拒绝或失败当作账号事实）第 2 次出现。第一次靠升 `CACHE_VERSION` 让所有旧结论重问，这次把「决定当下重问」写进 `needs_probe(need_report=True)` 的接口语义，并把「没查清」从返回值里拆成独立异常，不再依赖调用方各自记得。
- 仍需留意：以后任何改缓存有效期、探测频率的优化，都要先跑 `tests/test_selection.py::PickWithRefreshTest`。

## ROT-02 轮换池账号都被缓存标为已拒绝时 AUTO 启动崩溃

- 现象：`agy-core launch --account auto` 在轮换池内每个账号都被缓存标为已拒绝时，`choose_account` 的 `rank(...)[0]` 抛 `IndexError: list index out of range`（`b56094d:agylib/launch.py:84`）。
- 出现版本：`bc3977d` 起（`rank` 开始丢掉已拒绝账号），`b56094d` 同样含有。桌面端在这种状态下不会提供 AUTO（`b56094d:desktop/src/components/dialogs/AccountChoice.tsx:114`、`b56094d:desktop/src/components/dialogs/NewSessionDialog.tsx:231-233` 要求 `autoPick` 非空），所以只有命令行直接启动，或界面与核心对拒绝的判断不一致时才会碰到。
- 修复：`a3ccc97` 让 `rank` 把已拒绝账号排到最后而不是丢掉，由 agy 自己判断（`agylib/launch.py` 的 `choose_account` 不变）；用例 `test_auto_still_starts_when_every_pool_account_is_known_refused`。修复前的 `fd8c64e` 树上运行该用例、旧构建 `b56094d` 的代码上直接调用 `choose_account`，都得到 `IndexError: list index out of range`。
- 经验：过滤掉候选之后，调用方取 `[0]` 之前必须保证非空；「过滤」和「排序」放在同一个函数里时，过滤会悄悄改变调用方的前提。

## ROT-03 SIGTERM 测试偶发失败

- 现象：全量测试中 `test_sigterm_while_probing_stops_without_relaunching` 失败一次，`AssertionError: 143 != 0`；单独运行与分组运行都通过。
- 根因：测试用 0.5 秒的定时器发 SIGTERM，而假 agy 要先启动 Python 才装上 SIGTERM 处理器（`tests/fake_agy.py:246-249`）；机器繁忙时 0.5 秒内没装好，agy 被信号直接杀掉（143）。定时器自 `263fd40`（2026-11-27）起一直是这样。
- 复现：`PYTHONPATH` 指向一个只含 `sitecustomize.py`（`import time; time.sleep(1.0)`）的目录，让每个 Python 子进程慢启动 1 秒。旧测试在修复前的工作树 3/3 失败、在 `fd8c64e` 树 1/1 失败，报错同上。
- 修复：`96111db` 让测试等到选号真正开始（`Scenario.pick_calls` 非空，此时假 agy 的处理器早已装好）再发信号（`tests/test_supervisor_process.py:50-59`）。同一慢启动条件下 5/5 通过，常规条件 20/20 通过；把选号对停止请求的响应拿掉（变异）后，该测试因耗时 30.8 秒不小于 10 秒而失败，说明它仍能抓住原本要保护的行为。
- 经验：测试里用固定延时去撞进程内部状态，机器繁忙时有偶发的风险；要等一个可观察的状态。
- 同类排查：`tests/test_conversation_meta.py` 里有两个用 `threading.Timer`（0.25、0.35、0.55 秒）的用例（`test_supervisor_stays_busy_while_background_task_not_fully_idle`、`test_supervisor_stays_busy_while_detached_script_runs_after_db_clears`）。两个用例一起各跑 24 次：常规 12 次、每个 Python 进程启动先睡 1 秒 4 次、8 个满载循环同时占用 CPU 8 次（负载均值最高 26），全部通过，没有改动。固定延时的窗口仍在；它们在繁忙的机器上失败时，照上面的做法改成等待可观察的状态。

## ROT-04 agy 更新后，自动切换还能不能用没人检查

### 现象

用户问「antigravity cli 是最新版本吗？如果不是最新版本会提醒用户升级吗？」（2026-12-05）。核对代码与本机后：

- 本机 `agy` 是 1.5.25（`agy --version`），可执行文件 262077584 字节、修改时间 2026-12-05 14:38:08。2026-12-04 12:02 写下的旧标记 `~/.cache/agy-tools/verified.json` 记的是 234095040 字节、修改时间 2026-12-03 15:54:42 的构建，所以 `agy` 在这两次之间被替换过。`agy` 带自动更新（设了 `AGY_CLI_DISABLE_AUTO_UPDATE=true` 后，它的日志写 `auto_updater.go:285] Auto-update disabled via environment variable`）；更新过程没有实测，「替换是它自己完成的」是按这一点推断的。
- agy-tools 对这种升级没有提醒。唯一的机制是 `agy-auto` 启动时的一行「当前 agy 版本尚未通过自检，建议运行 agy-auto --selftest」（`1eb1955:agylib/cli_auto.py:117`，判断在 `1eb1955:agylib/selftest.py:209-218`），用户手动跑通自检才会消失（记录只在通过时写，`1eb1955:agylib/selftest.py:191`）；桌面会话（`agy-core launch`）既不检查也不提醒（`1eb1955:agylib/cli_sessions.py` 里没有 `selftest`、`verified` 的任何引用）。桌面端前端、Rust 外壳和核心里也没有别处读取 agy 的版本（在 `desktop/src`、`desktop/src-tauri/src`、`agylib`、`bin` 里搜过 `--version`、`agy_version`、`selftest`）。
- 风险：自动切换依赖 agy 的 Stop 钩子送出什么、额度错误怎么分类。`agy` 一升级这些就可能变，切换会悄悄失效，用户要等到某次额度用尽却没换号才会发现。本机这次升级后这些行为是否还成立，修复前没人检查；修复后的检查在 1.5.25 上全部通过（见验证）。

### 出现版本与时间

- `9cf7ff0`（2026-11-16）：加入 `agy-auto --selftest` 与 `unverified_hint`。自检只能手动运行，提示只在 `agy-auto` 的启动路径上。
- `1df7752`（2026-11-27）：加入桌面会话入口 `cli_sessions.py`，没有接上这条提示。此后经桌面会话使用的人，在 `agy` 升级后没有任何提示。
- 触发条件：`agy` 自己升级（本机 2026-12-05 14:38 一次）。

### 修复版本与时间

`d59a6e7`（2026-12-05）：代码、测试和文档在同一个提交。

### 根因

检查靠人想起来去做：自检是手动命令，提示又只挂在一个入口上。被检查的对象（`agy`）会自己更新，检查却不会跟着触发，所以「这个 `agy` 构建验证过没有」多数时候没人知道。

### 修复了什么

- 新增 `agylib/build_record.py`：用可执行文件的大小与修改时间标识一个 `agy` 构建；`build-record.json` 记最近一次自检的构建与结论（`passed` 或 `failed`），原子写入。
- 新增 `agylib/build_verifier.py`：会话启动时在后台线程里检查尚未通过的构建，会话不等它，也听不到它。终端会话（`agy-core launch`）和 `agy-auto` 都用 `with verify_in_background(...)` 包住 `Supervisor.run`，`supervisor.py` 没改。
  - 通过：写一行事件日志、记下结论，之后不再检查，对用户一个字也不说。
  - 第一次没通过：隔 3 秒再检一次（机器忙不算构建的错）；两次都没通过，先保存 `failed`，再发一条桌面通知（文案不含技术细节，`tests/test_user_copy.py` 审计），事件日志留下没通过的项。保存在先：存不下就只记日志，不会每次启动都通知。
  - 已经报告过的失败：之后每次启动再看一眼，不重试、不再通知；仍没通过记一行「仍未通过」，通过了就保存 `passed` 并记「已恢复通过」，不通知。失败不是终态，工具或 `agy` 修好后会自己恢复。
  - 没有结论（没有 `agy`、钩子脚本或登录，`agy` 要求重新登录，沙箱建不起来，检查期间 `agy` 被替换，被取消，以及 `agy` 没走到模型调用，例如没网络、代理不通、登录失效）：不记录、不通知，事件日志留一行原因（被取消的不记），下次启动再问。
  - 同一时间只有一个进程在检查（`build-record.lock`，不排队，拿不到锁就让开），拿到锁后再读一次记录；会话结束即取消检查，杀掉沙箱里的 `agy` 及其子进程，沙箱（含登录副本）整个删除。
- `agylib/selftest.py` 重写：`check_build(cancel)` 返回 `Report`（针对哪个构建，或没有结论）；沙箱里设 `AGY_CLI_DISABLE_AUTO_UPDATE=true`，检查中途 `agy` 不会替换自己；运行前后各取一次构建标识，不一致就不下结论；`agy-auto --selftest` 仍可手动运行并记录结论。删除 `unverified_hint`、`VERIFIED_FILE` 与 `agy-auto` 的启动提示。
- `agylib/fakecloud.py`：`Server` 公开，新增 `model_calls`；`handle_error` 保持静默（`http.server` 默认把对端中途断开的回溯打到 stderr，会打在会话终端上）。
- `agylib/probe.py`：`run_agy` 新增 `extra_env`、`cwd`，调用方覆盖不了 `TERM`、`PATH` 与 OAuth 拦截标记。
- `agylib/paths.py`（`BUILD_RECORD_FILE` 取代 `VERIFIED_FILE`）、`agylib/cli_env.py`（`Environment.build_record_file`，`None` 表示关闭，测试默认关闭，碰不到真实记录）。

### 验证

最终工作树（`d59a6e7` 提交前）：

- `ruff check agylib/ tests/ bin/ scripts/`、`ruff format --check` 通过；`mypy agylib/ tests/` 与 `mypy --platform win32 agylib/ tests/` 都通过（119 个文件）。
- `pytest`：695 通过，3 跳过，1 个 warning（`forkpty` 的 `DeprecationWarning`，与本次无关，未处理），103 个子测试通过，117.83 秒。
- 变异验证：46 处变异全部被用例抓住。覆盖：自检不要求走到模型调用、第二次运行借用第一次的调用、`problems()` 不压缩换行、没有结论被当成失败、失败不重检、已报告的失败再报告、已报告的失败仍重试、失败后不加锁/锁内不复查、先通知后保存、取消不生效、线程不是守护线程、异常漏出线程、两个入口不接入检查，等。变异用 `python -B` 跑，每轮后清掉被变异模块的 `.pyc`，还原后与备份逐字节一致。
- CI（手动触发，只跑 Python 任务，在推送后的 `8491179` 上，2026-12-05）：macos-latest 的 `ruff`、`mypy`（host 与 win32，119 个文件）、`pytest` 通过，695 通过、3 跳过，与本机一致；windows-latest 的 `ruff`、`mypy`（同上）、`pytest` 通过，647 通过、51 跳过（`8f9b886` 那次 Windows 结果也是 51 跳过）。桌面端任务没有跑，这次没有改桌面端。
- 真实 `agy` 1.5.25（本机；测试用的记录文件放在临时目录，没有碰 `~/.cache/agy-tools/`）：
  - 单次检查 3.56、3.65、3.55 秒，全部通过。`agy-auto --selftest`：9 项全过，退出码 0，记 `passed`，没有留下沙箱目录和残留进程。
  - 后台检查：第一次启动记 `passed`，通知 0 条，事件日志 1 行；第二次启动 1.00 秒结束，没有再检查。
  - 会话 1.2 秒就结束：检查被取消，会话 1.67 秒内退出，不记录、不通知，沙箱和进程都没有残留。
  - 把沙箱里的钩子换成什么都不报：第 1 次启动重试后记 `failed`，通知 1 条；第 2 次启动记「仍未通过」，通知仍是 1 条；钩子恢复后第 3 次启动记「已恢复通过」，通知仍是 1 条，结论变 `passed`；第 4 次启动不再检查。
  - 代理指向不通的地址（`http://10.255.255.1:9`）：`agy` 在身份检查处就退出（`Eligibility check failed: Get "https://www.googleapis.com/oauth2/v2/userinfo": unexpected EOF`），没走到模型调用，10.7 秒，判为没有结论；代理指向拒绝连接的端口（`http://127.0.0.1:9`）时 `agy` 重试后照常走完，15.1 秒，全部通过。
  - `AGY_CLI_DISABLE_AUTO_UPDATE` 有效：`agy` 日志写 `Auto-update disabled via environment variable`。
  - 手动跑 `tests/e2e_tui.py`（真实 `agy` 的终端界面，9 项）与 `tests/e2e_guard.py`（9 项），全过；这两个脚本因 `fakecloud.Server` 公开与 `model_calls` 改过。

### 遗漏了什么

1. 首版实现把「`agy` 在身份检查处就退出、没走到模型调用」也判成失败，用户一断网就会收到「兼容检查没通过」的误报。这是用真实 `agy` 切断网络后才发现的，改成「没有结论」，加了对应用例。
2. `http.server` 在对端中途断开时把回溯打到 stderr：实机跑后台检查才暴露，它会打在 `agy` 的界面上。`fakecloud.Server.handle_error` 改为静默，加了用真实套接字复位复现的用例。
3. 首版把「失败」当作该构建的最终结论，之后不再检查，工具修好后没有人确认；改成只有通过才是终态。
4. 变异验证里出现过一次误报：Python 的 `.pyc` 头只记整数秒的修改时间和大小，大小不变的变异体在同一秒内还原后，旧字节码被当成有效，导致后一轮测试失败。改为 `python -B` 并清掉被变异模块的字节码，之后所有变异重跑。
5. 没有 Windows 物理机验证，Windows 上只有 CI 的结果（见验证）。Windows 上 `agy` 的自动更新默认值没有改，也没有实测。
6. 这个功能随 v1.0.5 发布（2026-12-06），当日装入本机的 v1.0.5 才带有它；桌面会话里的行为只在进程内用例（`tests/test_cli_core.py` 的 `launch` 用例）和真实 `agy` 的后台检查场景里验证过，装入后也没有在界面里点按。
7. `fakecloud` 假冒的云端接口一旦变化，`agy` 可能一直走不到模型调用，检查会一直没有结论，只在事件日志里留一行，不会主动提醒。
8. 旧标记 `~/.cache/agy-tools/verified.json` 不再被读取；本机上留着的那份（41 字节）已删除，别的机器上的旧文件不会被清理，留着也无害。
9. 对已通过的构建，工具自己升级后不会重检：检查针对的是 `agy` 的行为，工具这边的解析由单元测试负责。

### 导致了什么（代价与行为变化，不是缺陷）

- `agy` 升级后的第一次会话启动，后台多跑 `agy` 的两个短进程（本机实测一次检查约 3.6 秒，不耗额度；沙箱里有一份 `0600` 的登录副本，检查结束即删）。
- 没网络时每次启动都会再问一次，直到走通一次：本机实测代理拒绝连接约 15 秒，代理不通约 11 秒（都在后台）。
- 构建没通过时，每次启动再检一次（约 4 秒，不重试）。
- 会话结束时检查还在跑，会多等取消的时间：本机实测 0.47 秒，上限 2 秒。
- `agy-auto` 启动时不再打印「尚未通过自检」那一行。

### 踩坑经验

1. 靠人记得去做的检查，在被检查的对象会自己变的时候等于没有；检查要由变化本身触发，并且挂在所有入口上。
2. 「没有结论」和「失败」必须分开：网络、登录这类外部条件造成的失败，不能算被检查对象的失败，否则一断网就误报。
3. 失败不能是终态，只有通过才值得记住；否则修好之后没人确认，也没有机会自愈。
4. 后台线程的任何异常、任何输出都不能漏到会话终端（界面会被打花）；线程边界要兜底，标准库默认的 `handle_error` 也要关掉。
5. 新功能要拿真实的外部程序跑一遍：测试用的假 `agy` 不会断网，也不会让 `http.server` 在对端断开时打印回溯，这两个问题都是实机跑才发现的。
6. 变异验证要用 `python -B` 并清掉字节码，否则大小不变的变异体会留下过期的 `.pyc`。

### 修复统计与根治反思

- 修复轮次 1（同日自查后多处修订，见「遗漏了什么」1–3）；提交 1 个（`d59a6e7`），之后只改本日志的补充提交不计。
- 之前把「是否验证过」做成要用户自己处理的提示，现在改成工具自己持续验证，只在失败时说话。仍需留意：以后 `agy` 的云端接口或 Stop 钩子有任何变化，先跑 `agy-auto --selftest`，再看事件日志里「兼容检查」的行。

## ROT-05 官方报告只列出部分额度窗口的账号，被当成「没有额度数据」

### 现象

用户问「yululiu2018 这个账号的额度显示不对吧？怎么显示 - 呢」（2026-12-06）。核对后分成两件事：

- 分窗口的 `—` 没有错。本机缓存（2026-12-06）里这个账号只有 Gemini 每周 98%（重置 `2026-12-13T03:13:15Z`），Gemini 5小时、Claude 每周、Claude 5小时都没有数字，档位 `Antigravity Starter Quota`，模型只有 `Gemini 4 Hydrogen`。实机运行 `agy usage --json` 的原文与此一致：一个分组 `Gemini Models`、一个桶 `gemini-weekly`（`remaining_fraction` 0.9792），没有 5 小时窗口，也没有 Claude/GPT 分组（已存为 `tests/fixtures/usage_weekly_only.json`）。官方没给的数字，界面如实写 `—`。
- 汇总处是错的。选号弹窗（`f82311e:desktop/src/components/dialogs/AccountChoice.tsx:186`）、托盘（`f82311e:desktop/src/domain/tray.ts:29-30`）、卡片折叠摘要（`f82311e:desktop/src/components/dialogs/AccountCard.tsx:125-126`、`f82311e:desktop/src/components/PopoverAccountCard.tsx:89-90`）、紧凑行（`f82311e:desktop/src/components/AccountRow.tsx:113`）对这个账号的 Gemini 与「最低」都显示 `—`，而它唯一的窗口还剩 98%；面板折叠摘要的「最低」（`f82311e:desktop/src/components/AccountsPanel.tsx:65-72`、`109-115`）则把它排除在外。原因是 `remaining()` 在家族里有一个窗口没列出时就返回未知（`f82311e:desktop/src/domain/quota.ts:61-71`）。核心里的同一条规则（`f82311e:agylib/selection.py:120-125` 的 `score`）把这个账号记成 -1，选号会当它没有额度。
- 同一账号 2026-12-05 的缓存档位是 Trial，报告里有 `Gemini 5小时 100%`（见 ROT-01「解决了什么」）；12-06 变成 Starter，5 小时窗口不再列出。档位为什么变、官方对 Starter 的窗口还有没有别的说法，没有查（本机没有留下当时的完整报告）；修复不依赖这一点。

### 出现版本与时间

- 桌面端：`09c8fee`（2026-11-18）创建 `desktop/src/domain/quota.ts` 时，`remaining` 就是「任一窗口没列出即未知」（`09c8fee:desktop/src/domain/quota.ts:40-50`）；首个包含它的标签 `v1.0.0`。
- 核心：`9cf7ff0`（2026-11-16）创建 `selection.py` 时，`score` 就是 `-1 if min(pcts) < 0 else min(pcts)`（`9cf7ff0:agylib/selection.py:44`）；`1f240ee`（2026-12-05）把它改写成 `lowest` 形式，规则没变。首个包含 `9cf7ff0` 的标签 `v1.0.0`。
- 触发条件：账号的报告没有列出家族里的某个窗口。本机上是 12-05 到 12-06 之间档位从 Trial 变成 Starter：之前的报告带 5 小时窗口，之后只有每周。

### 修复版本与时间

`735c145`（2026-12-06）：代码、测试和文档在同一个提交；`eca176d`（同日）补了一条测试断言（见「验证」中的变异结果）；`3741297`（同日）给没有数字的分窗口加悬停说明（见「修复了什么」最后一条）。标签 `v1.0.5`（`f01c9c3`）含前两个提交，不含最后一个；`v1.0.6`（`9fe7a7a`）三个都含。

### 根因

「报告里没有这个窗口」被当成了「这个家族的额度未知」。一个账号可以没有某一类窗口（`agylib/live_quota.py:79` 写着试用档位只列 Gemini；本机 12-06 的 Starter 报告只列 Gemini 每周），没列出的窗口本来什么也不说明。仓库里别处早就这样读它：`desktop/src/domain/quota.ts:180` 的 `familyHasQuota` 注释写着「A window that cannot be read says nothing either way (a free account has no 5-hour one)」；只有 `remaining` 与 `score` 用了更严的规则，同一个概念在代码里有两种约定。

### 修复了什么

规则统一为：某个范围（一个家族，或不指定家族时的全部窗口）剩余的份额，取报告里列出的窗口中最小的一个；一个都没列出就是未知；账号状态不是 ok 也是未知。桌面端另把已过重置时间的窗口算作 100%（原有行为，没改）。

- `agylib/selection.py:139-148`：`score` 只在报告列出的桶里取最小值，一个都没有（或状态不是 ok）记 -1；不熟悉的模型仍看四个桶，取最紧的那个。
- `desktop/src/domain/quota.ts:63-79`：新增 `listedShares`，`remaining` 与 `familyHasQuota`（`:178-185`）共用，两处不会再各读各的。
- 新夹具 `tests/fixtures/usage_weekly_only.json`（实机 `agy usage --json` 的原文，不含账号信息）；用例在 `tests/test_selection.py`、`desktop/src/domain/quota.test.ts`、`tray.test.ts`、`AccountChoice.test.tsx`。
- `agylib/ACCOUNT_ROTATION_SYSTEM.md` 的 Selection 一条写明了这条规则。
- 没有数字的分窗口，悬停时说明原因（`3741297`）：`desktop/src/domain/quota.ts:81-88` 的 `unlistedWindowNote` 在账号额度已读到（状态 ok）而报告没列出该窗口（或列出但没有数字）时，给出「官方没有给出这项额度」；额度没读到时不给，那时 `—` 说明不了任何一个窗口。账号管理卡片（`AccountCard.tsx:74`）、托盘（`PopoverAccountCard.tsx:65`）、侧栏行（`AccountRow.tsx:64-65`，有数字的窗口仍显示重置时间）共用它。汇总处的 `—`（折叠摘要、选号弹窗、托盘文字）没有这条说明。

### 回放结果

本机真实缓存（2026-12-06）只读回放，旧规则 → 新规则：

- 这个 Starter 账号，桌面端 Gemini / Claude / 最低：`—` / `—` / `—` → 98% / `—` / 98%；核心 `score`（gemini / claude / 不熟悉的模型）：-1 / -1 / -1 → 98 / -1 / 98；托盘行变成 `G 98% · C —`。
- 另外三个账号四个窗口都列出，新旧结果相同。
- Claude 仍是未知：这个账号的报告里没有 Claude/GPT 分组，这是事实，不是缺陷。

### 验证

- 红绿：新增与改写的用例在旧规则上失败，在新规则上通过。
- 新旧规则回放：Python 20 万个、TS 10 万个随机场景，报告列出范围内全部窗口时新旧结果一致，只在有窗口没列出时不同。
- 变异（2026-12-06，逐个改、跑 `tests/test_selection.py` 或三个前端测试文件、再还原）：Python 5 处（`score` 取最大值、一个都没列出时给 100、没列出的桶重新按未知算、不看账号状态、不熟悉的模型只看 Gemini），TS 6 处（`remaining` 取最大值、一个都没列出时给 100、不看账号状态、`familyHasQuota` 把没列出窗口的家族算作有额度、`listedShares` 丢掉 0%、不指定家族时只看 Gemini）。第一次运行时最后一处存活：样本里最低值恰好在 Gemini，只看 Gemini 与看全部都是 35；`eca176d` 补了一条最低值在 Claude 的断言（`quota.test.ts:67`），之后 11 处全部被抓住。还原后源码与原文件逐字节一致（`git status` 干净）。
- 全量（本机）：`ruff check`、`ruff format --check`、`mypy`（主机与 `--platform win32`，131 个文件）、`tsc`、`eslint` 通过；`pytest` 781 通过、7 跳过；`vitest` 33 个文件 350 个用例通过。
- 干净导出：`735c145` 的 `git archive` 导出里，6 个相关 Python 测试文件 123 个用例、3 个相关前端测试文件 42 个用例通过，`ruff check` 通过，说明提交没有漏文件（新夹具在内）。
- CI（手动触发，Python 与桌面端任务，macOS 与 Windows，在推送后的 `735c145` 上，2026-12-06，run 47604856967）：四个任务全部通过。Python：`ruff`、`mypy`（主机与 win32，131 个文件）通过；macOS 的 `pytest` 781 通过、7 跳过，与本机一致，Windows 735 通过、53 跳过。桌面端：`tsc`、`eslint` 通过，前端 33 个测试文件通过，Rust 外壳的 `cargo test` 与 `clippy` 通过。
- 悬停说明（`3741297`）：新增 6 个用例（`quota.window.test.ts` 3 个，三个视图各 1 个）。本机 `tsc`、`eslint` 通过，`vitest` 34 个文件 356 个用例通过。变异 12 处（没读到额度时也给说明；有数字的窗口也给说明；状态判断取反；有数字判断取反；换了文字；账号管理卡片、托盘各去掉说明；侧栏行忽略说明、侧栏行丢掉重置时间；三个视图各读错窗口），每处改完跑 4 个相关测试文件（65 个用例），全部被抓住，还原后 `git status` 干净。
- CI（手动触发，只跑桌面端任务，macOS 与 Windows，在 `3741297` 上，run 47606250924）：两个任务通过，各自的前端为 34 个测试文件通过。
- 构建（本机，`3741297`，`cargo tauri build --bundles app`，退出码 0）：产物版本 1.0.5；包里 61 个 `.py` 与 `agy-core` 和仓库逐字节一致，`3741297:agylib/selection.py:130` 是新的 `score`；前端入口 `index-BZ99qmzm.js` 含说明文字，二进制里嵌的是同名入口；ad-hoc 签名与现装版一致，`codesign --verify --deep --strict` 通过。
- 装入本机（2026-12-06 16:08，装的是 v1.0.5 的发布包，不是上一条的本机构建）：下载的压缩包 sha256 与发布接口给出的 `digest` 一致（`10a7bba9…`）；包内 62 个核心文件与 `f01c9c3` 逐字节一致；ad-hoc 签名，`codesign -v --deep --strict` 通过。用 `env -i HOME=/Users/yululiu … open …` 启动：`lsappinfo` 显示版本 1.0.5，应用的 `HOME` 是真实主目录；包里的 `agy-core health` 报 `agy_installed: true`，`accounts` 读到 4 个账号。终端里的 `agy-who`、`agyq`（指向仓库）运行正常，`agyq` 用真实 agy 刷新了 2 个账号。

### 遗漏了什么

1. 没有真实的「额度用尽 → 自动换号」端到端演练，只有用例、回放和真实缓存的只读核对。
2. 2026-12-06 16:08 把 v1.0.5 的发布包装入本机，替换原来的 1.0.3：旧包在 `~/.cache/agy-tools/app-backup/Agy 管家.app.pre-v1.0.5-20261206-160833`，会话登记的备份在同目录的 `sessions-pre-v1.0.5-20261206-160833`。包里的核心文件与 `f01c9c3` 逐字节一致，所以含这个修复、不含悬停说明（`3741297`）。装入时 `agy-manager` 托管的两个会话被结束，其中一个在 1.5 分钟前还在生成回复，重新打开用 `agy-core launch --resume <对话 id>`。界面里没有点按确认过 98%（本机没有给终端授予辅助功能权限）。
3. 档位从 Trial 变成 Starter 的原因、Starter 窗口规则的完整说法没有查到（只有一份报告样本，加官方说明里「Within each group, models share a weekly limit」一句）；规则不依赖这一点，报告列出什么就按什么判断。
4. 汇总处的 `—`（折叠摘要、选号弹窗、托盘文字）仍没有说明，只有分窗口的 `—` 悬停时会解释。悬停说明用原生 `title`，用例只核对了属性值，没有在真实窗口里看过提示是否出现。
5. 预先存在的偶发失败：`tests/test_probe.py::QueryUsageTest::test_other_open_calls_do_not_fail_the_probe`，`f82311e` 的干净导出上 1/20 失败，本次改动后同样 1/20，报错相同（`(-1, 'exited') != (0, 'exited')`），与本次改动无关；当时没有改它，之后查出是 ROT-06 并修复。

### 导致了什么（代价与行为变化，不是缺陷）

- 只列出部分窗口的账号，现在按它列出的窗口判断：Gemini 会话会把它当作有额度的候选（原来记 -1 被跳过）；它没有 Claude/GPT 分组，Claude 会话对它仍记 -1，不会被选去接。
- 取舍：官方报告偶发缺窗口时（本机真实缓存里没见到，另外三个账号四个窗口都在），会按剩下的窗口判断，可能偏乐观；旧规则则对只列部分窗口的档位一直当没有数据。
- 面板折叠摘要的「最低」现在把这个账号算进去（98%），之前排除在外。
- 本机这个账号当时在 `agy-manual-only.txt`（`735c145:agylib/paths.py:19`）里，不参与自动轮换，所以本机的自动换号行为没有因此改变。

### 踩坑经验

1. 同一个概念（「这个家族还剩多少」）在代码里有两种约定时，它们对「缺数据」的读法迟早分叉：`familyHasQuota` 早已把没列出的窗口当作什么也不说明，`remaining` 与 `score` 却当作未知。改额度判断时，同类函数要一起核对。
2. 用「某一份报告里有哪些窗口」去推断「所有账号都有这些窗口」不可靠：同一账号一天之内档位变了，窗口就变了。
3. 数据判对了，呈现还会让人起疑：`—` 同时像「读取失败」与「没有这一项」。分窗口现在悬停说明，汇总处还没有。
4. 变异验证的样本要让最低值在每个家族里各出现一次；最低值恰好落在某一个家族，会让「只看这个家族」的错误活下来。

### 修复统计与根治反思

- 修复轮次 1；提交 3 个（`735c145`、`eca176d`、`3741297`），之后只改本日志的补充提交不计。
- 同一症状的另一个来源：轮换把有额度的账号当成没额度，进而误报「其余账号额度均不足」（ROT-01）也会从这里来。ROT-01 的根因是把一次拒绝或失败当成账号事实，这次是把「报告没列出」当成「额度未知」；本机因为这个账号不在轮换池里，没有碰到。仍需留意：以后改额度判断，先跑 `tests/test_selection.py` 与 `desktop/src/domain/quota.test.ts` 里「只列出部分窗口」的用例。

## ROT-06 探测已读到完整报告，清理时被拒绝的终止信号把它改写成失败

- 现象：探测拿到了完整的额度报告，结果却是 `AgyResult(-1, "", "[Errno 1] Operation not permitted")`，账号这一次的额度记为 `error`（`account_probe.py:60`）。测试里表现为 `test_other_open_calls_do_not_fail_the_probe` 偶发失败（ROT-05 验证时 `f82311e` 的干净导出上 1/20，当时没查出原因）。
- 出现版本：`410fb7c`（2026-11-25）加入 `kill_process_tree`，只忽略 `ProcessLookupError`；`v1.0.2` 里没有（`git grep` 无结果），首个包含的标签 `v1.0.3`，v1.0.4、v1.0.5 同样含有。
- 根因：`6a0df28^:agylib/probe.py:175-179`：清理（`finally` 里的 `kill_process_tree`）在 `except OSError → AgyResult(-1, "", str(exc))` 之内。agy 在探测最后一次查看与清理之间退出、还没被回收（`ps` 状态 `Z`）时，macOS 对这个进程组的 `killpg` 返回 `EPERM`（`PermissionError`），回收之后才是 `ESRCH`（本机直接验证）；`6a0df28^:agylib/_platform/darwin_pty.py:90`、`6a0df28^:agylib/_platform/darwin_proc.py:143` 早已同时忽略两者，`6a0df28^:agylib/_platform/darwin.py:272-273` 漏了。
- 复现：假 agy（`other_open` 场景）在 Python 3.14 下四路并发重复，180 次里 3 次失败，错误都是 `[Errno 1] Operation not permitted`。
- 修复：`6a0df28`，`kill_process_tree` 同时忽略 `PermissionError`（`agylib/_platform/darwin.py:291`）；用例 `test_a_kill_the_system_refuses_does_not_turn_a_whole_report_into_a_failure`（`tests/test_probe.py:138`）让 `killpg` 真的杀掉进程组再抛 `EPERM`，报告必须仍是 `(0, 'exited')`、四行。
- 验证：新用例在旧代码上失败（`(-1, 'exited') != (0, 'exited')`），新代码上通过；变异（把 `PermissionError` 去掉）被抓住；同样的重复运行 360 次 0 失败。全量结果见 ROT-07。
- 遗漏：没有在真实 agy 上观察到。`probe.py:120-121` 的注释说 agy 打印后还要拆几秒辅助进程，进程组那时多半还有活成员，不会碰到这条错误（推断，没验证）。`run_agy` 的 `except OSError` 仍同时包住启动与清理，清理里别的 `OSError` 仍会盖掉已拿到的结果（没有已知触发，没改）。
- 经验：把清理放进「把异常变成结果」的 `try` 里，清理的错误会盖掉已经拿到的结果；同一个系统调用的容错在各文件里要一致（pty、proc 都有，只有这一处漏）。

## ROT-07 添加账号的伪终端子进程在 exec 之前收到信号，解开了调用方栈的副本

- 现象：`test_the_app_going_away_counts_as_cancelling` 偶发失败：v1.0.5 发布提交 `f01c9c3` 的 CI（run 47606045707）第 1 次尝试里 macOS 的 Python 任务失败（`1 failed, 780 passed, 7 skipped`；取消本身按预期发生，`tests/test_add_account.py:160` 的 `assert_slot_untouched` 报 `AssertionError: None != '{"token":{"access_token":"backup",…`），重跑通过。本机重复运行 1/80 失败，有两份失败报告：副本的回溯是 `pty.py:95 in fork` → `termination.py:31 SystemExit: 143`，父进程的与 CI 相同（同一行、同样的值）；CI 日志里只有父进程那一份。
- 出现版本：`cd0d0c1`（2026-11-18）让添加账号在 `exit_on_termination` 下用 `pty.fork()`，同一提交加入该测试；首个标签 `v1.0.0`。
- 根因：`pty.fork()` 的子进程是调用方的完整副本，Python 层装的处理器一起复制。信号来自父进程自己：测试一开始就关掉命令管道（`tests/test_add_account.py:157`），读到管道结尾即取消（`add_account.py:89-90`），`session.stop()`（`darwin_pty.py:68`）紧接着给子进程发 SIGTERM，而子进程这时可能还没 exec。它继承的 `exit_on_termination()` 处理器抛 `SystemExit(128+signum)`（`termination.py:30-31`），在子进程里解开调用方栈的副本：测试里副本接着跑完 pytest 和它的清理，所以失败报告出现两份；父进程随后读到的槽位是 `None`（推断是副本的清理把文件删了）。
- 生产里的对应情形：刚拉起 agy 就被取消。窗口只有 fork 到 exec 之间的几行 Python；没有在生产里观察到，副本会经过 `with tempfile.TemporaryDirectory`（`add_account.py:130`）并删掉父进程还在用的临时目录，这一点是读代码得出的推断。
- 复现：测试加两个低优先级的满载循环，旧代码重复运行：最初 1/80，之后 6/160（那一轮期间机器 1 分钟负载均值 10 到 43），另一轮在前 153 次里失败 4 次；失败的回溯与 CI 一致。
- 修复：`2fa2905`，`spawn_pty` 在 fork 前屏蔽所有装了 Python 处理器的信号（`darwin_pty.py:95-122`）；子进程先把它们复位成默认动作，再恢复信号掩码，再 exec，提早到达的信号等到默认动作生效就直接结束子进程；父进程在 fork 返回后马上恢复自己的掩码。用例 `tests/test_pty_spawn.py`：在新解释器里让 `forkpty` 的子进程一出生就给自己发 SIGTERM，子进程必须被信号结束（不是带着解开后的状态退出），父进程的掩码事后为空；用新解释器是因为被复制的测试进程会接着跑别的测试。
- 验证：新用例在旧代码上失败（`'exit 3' != 'signal 15'`）；5 处变异（不屏蔽、子进程保留处理器、子进程不放行、父进程不放行、子进程先放行再复位）全部被抓住，还原后与原文件逐字节一致；原来失败的测试在新代码上重复 3 轮、每轮 160 次，0 失败（第 3 轮开始时机器 1 分钟负载均值 43）。Python 3.12.5 与 3.14.7 上，真实 agy 1.5.25 经 `spawn_pty` 运行 `--version` 退出 0 并打印版本；在非主线程里调用 `spawn_pty` 起一个 shell，子进程照常复位处理器并运行，退出码 7。
- 全量（本机，两个修复都在）：`ruff check`、`ruff format --check`、`mypy`（主机与 `--platform win32`，132 个文件）通过；`pytest` 783 通过、7 跳过；Python 3.14.7 的 `unittest` 运行 790 个、7 跳过。CI（手动触发，在 `2fa2905` 上，2026-12-06）：run 47614139569 只跑 macOS 的 Python 任务，`ruff`、`mypy`（主机与 win32，132 个文件）通过，`pytest` 783 通过、7 跳过，与本机一致；run 47613576594 默认只跑 Windows，Python 与桌面端任务通过，Windows 的 `pytest` 735 通过、55 跳过（比修复前多出的 2 个跳过，是这两条只在 POSIX 上跑的新用例）。
- 遗漏：fork 返回之后、`PosixPtySession` 建好之前，父进程自己收到信号的窗口没有动（也没有复现）；没有用真实账号走一遍完整的添加登录；`pytest` 里仍有一条既有的 `DeprecationWarning`（多线程进程里调用 `forkpty`，出在 `test_adding_account_runs_without_clearing_or_locking_active_slot`，旧代码上同样出现）。
- 经验：`fork` 出来的子进程在 exec 之前是调用方的副本，调用方装的处理器、`finally` 与 `with` 都跟着活着；要么在 fork 前屏蔽信号，要么让子进程先复位再放行。测试里要把这个窗口钉死，只能让子进程一出生就自己给自己发信号，并放在新解释器里跑，免得被复制的测试进程接着跑测试。

## ROT-08 额度报错当场，额度展示仍是用尽之前的样子

### 现象

用户在会话里看到 agy 提示「⚠ Third-party quota reached. Please switch to Gemini models or upgrade your subscription to increase your limits. Resets in 4h59m45s.」（2026-12-07 19:42），同时账号卡片上 jinxiayang2025 的 Claude • GPT 一行是 5 小时「已重置」、每周「已重置」，都是 100%（用户反馈）。

- 事件文件 `~/.cache/agy-tools/events/91698-1.jsonl`（2026-12-07 的文件，现已不存在）的第一条 `Stop`：`modelName` 为 `claude-opus-5-5-high`，`terminationReason` 为 `ERROR`，`fullyIdle` 为真，`error` 是 `generating and executing: transport error (ResourceExhausted, HTTP 429): Third-party quota reached. …Resets in 4h59m45s.: RESOURCE_EXHAUSTED (code 429): Third-party quota reached. …`。之后用户改用 Gemini，接着是两条 `NO_TOOL_CALL` 的 `Stop`（`gemini-4-hydrogen-xhigh`）。
- 事件日志 19:42:00 记了一行：「额度可能已用完，但没能确认原因，自动切换没有启动」。
- 事件时间 19:41:59.716（+08:00）加 4h59m45s 是 16:41:44Z，与同一会话状态栏载荷里 `3p-5h` 的重置时间 `2026-12-07T16:41:44Z`（2026-12-07 的 `~/.cache/agy-tools/live/91698.json`，现已不存在）一致。

### 出现版本与时间

- 识别：`9cf7ff0`（2026-11-16）创建 `events.py` 时，`_QUOTA` 只认 `RESOURCE_EXHAUSTED (code 429): Individual quota reached`（`318697b^:agylib/events.py:29`），Claude / GPT 的 `Third-party quota reached` 落到 `_SUSPECT`（`318697b^:agylib/events.py:30`），监管器只发一条「没能确认原因」的提醒（`318697b^:agylib/supervisor.py:238-239`），什么都不记。
- 展示：缓存里是报错之前的探测快照。这个账号的 Claude • GPT 两个窗口之前没用过，官方报告里它们的重置时间是 `1970-01-01T00:00:00Z`，界面把已过的重置时间读成「已重置」、100%。账号用起来之后，缓存要等下一次探测（30 分钟有效期）或状态栏载荷才会变。
- 载荷：`60e6767`（2026-12-04）让状态栏载荷进缓存，任何比缓存新的载荷整份覆盖对应账号的额度，没有「窗口结束前额度不会回来」的保护。
- 界面：桌面端只在刷新事件、定时器和窗口重新聚焦时重读账号，会话汇报状态时不读（修复前 `wiring.ts` 的 `onSessionStatus` 只转给 `sessions.applyStatus`）。

### 根因

报错当场没有任何一环把「这个窗口刚用完」写进缓存：措辞没被认出，认出了也没有记账，记了也可能被落后的载荷盖掉，写好了界面也不会去读。四环任何一环断开，用户看到的都是报错之前的数字。状态栏载荷在报错当时是否真的还给旧数字，没有抓到当时的载荷原文；防护按「窗口结束前额度不会回来」这条规则写，不依赖这个推断。

### 修复了什么

- 识别：`events.py` 新增 `Verdict.THIRD_PARTY`（`Third-party quota reached`）与 `reset_seconds`（读「Resets in 4h59m45s」，只认小时、分钟、秒）。
- 记账：新模块 `exhaustion.py`。`exhausted_by` 从报错读出哪个窗口、何时恢复（家族取自当时运行的模型，Claude / GPT 的限额错误固定为 Claude / GPT；倒计时不超过 5 小时 5 分钟是 5 小时窗口，不超过一周加 5 分钟是每周窗口，更长、读不出，或模型家族不认识，就不记）；`QuotaLedger.record` 经 `UsageCache.exhaust` 把该窗口写成 0%、恢复时间为报错时刻加倒计时，其余窗口保持上次所知；没列入账号清单、额度从未读到（`status` 不是 `ok`）或只有别的 `CACHE_VERSION` 写的记录的账号不改。`QuotaIncidents.handle` 是监管器处理事件的第一步，先于换号与状态汇报，因此缓存先于「正在切换 / 额度用尽」的状态写好；它不依赖 `LiveQuota`（Windows 上没有）。
- 防护：`live_quota._not_older`：缓存里仍在进行、重置时间还在将来的窗口，不被「显示未使用」的载荷盖掉，也不被同一窗口（重置时间相差一分钟内）里剩余更多的载荷盖掉；窗口已结束、载荷说的是另一个窗口，或任一方没有数字，照载荷。记账、载荷合并与刷新的保存都在 `usage_cache.changing` 这一个轮次里改缓存，同一进程里的线程排队进行：否则一方在另一方读出之后、保存之前写入，保存的一方会把对方刚写好的窗口盖回去（用例用线程把两种顺序钉死：载荷合并与记账，以及刷新的保存与记账；去掉轮次就失败）。
- 换号：Claude / GPT 限额与账号自己的限额一样换号：候选账号按 Claude / GPT 窗口（`cw`、`c5`）挑选；当前账号列出会话的模型时，候选也须列出它。没有账号能接手时，会话留在原账号，状态写「Claude / GPT 额度已用尽（约 4 小时 59 分钟后恢复），可输入 /model 改用 Gemini 继续」，日志里保留 agy 原话；Claude / GPT 限额的桌面通知每个账号每个窗口只发一次，窗口结束前不重复。`Individual quota reached` 照旧换号，切换提示的恢复时间写作「（约 33 分钟后恢复）」。整段对话不带缓存发给新账号，可能也会用掉它的额度（推断，没有实测）。
- 界面：`domain/session.ts` 的 `reportsQuotaLimit` 判断一次状态汇报是否带来新消息（进入 `exhausted` / `switching`，或同一状态下消息变了）；`state/wiring.ts` 在这时重读账号，同一份汇报重复、忙闲变化都不读。
- 接线：`cli_sessions.py`、`cli_auto.py` 给监管器接入 `QuotaLedger`；`accounts.listed_as`（账号清单里不分大小写找邮箱）与 `quota.bucket_key` / `reset_epoch` 是它们共用的小件。

### 验证

- 真实数据回放（2026-12-07，只读本机事件文件（现已不存在），写入的是临时缓存）：把当时的事件文件第一条放进新代码，`classify` 是 `THIRD_PARTY`，`reset_seconds` 是 17985，窗口 `c5`、恢复时间 `2026-12-07T16:41:44Z`，与上面载荷里 `3p-5h` 的重置时间相同；账号的 Claude • GPT 两个窗口先设成修复前那样（100%、重置时间 1970），记账后 `c5` 是 0%、`cw` 与 Gemini 各窗口不变。
- 最终复跑（2026-12-08，`e8a1ba9` 的代码，含文档字符串修订）：`ruff check`、`ruff format --check`、`mypy`（主机与 `--platform win32`，159 个文件）通过；`pytest` 1030 通过、7 跳过，1 个 warning（既有的 `forkpty` `DeprecationWarning`，与本次无关）。桌面端不在 `e8a1ba9` 的改动里（该提交不含 `desktop/`）。
- 变异验证（改一处、跑相关用例、还原）：第 1 轮（`318697b`、`83ba3b6`）的防护、记账、缓存改写排队、刷新的保存、界面重读，各被至少一个用例抓住（去掉刷新保存的顺序检查后，保存的窗口确实被盖回 100%）；第 2 轮（`e8a1ba9`）的换号判断做了 11 处注入缺陷的变异验证，全部被至少一个用例抓住。还原后没有留下变异代码。
- 变异还抓出一个自己写的假通过：监管器端到端用例的第一版里，状态栏载荷在会话启动时就送出，早于记账，被「比缓存新才合并」的判断挡掉，所以关掉防护也通过。`tests/fake_agy.py` 因此新增 `status_refreshes`（报错之后再送一次载荷），用例并断言同一次载荷里别的窗口确实被读进缓存。

### 遗漏了什么

1. 没有让真实 agy 撞一次限额：那会消耗真实额度，也不能按需触发。验证只有真实事件的离线回放、用例和真实载荷里的数字对照。
2. 探测没有同样的保护：上一次回答过了 30 分钟有效期后，一次探测会记下 `agy usage` 当时所说的；探测按写入的时刻记时（`advance` 不比较时间），取数在报错之前、写入在报错之后的探测，会把记账的 0% 盖回去，直到下一次探测或之后的状态栏载荷纠正。要堵住需要按取数时刻记时并拒绝更早的记录，这改变所有探测的新鲜度语义，本次不改，另作决定。
3. 倒计时只认小时、分钟、秒；别的写法（如带天数）读不出，那次不记账，仍会提示。目前只见过 `4h59m45s`、`33m32s`，每周窗口的真实写法没见过。倒计时不超过 5 小时 5 分钟一律判为 5 小时窗口：每周窗口恰好只剩这么久时会记在 5 小时窗口名下，时间是对的。
4. 跨进程的缓存改写没有锁，`changing()` 只在同一进程内排队。刷新在保存前合并磁盘上较新的记录（`absorb_disk_changes`），记账与载荷合并则只在轮次开始时读一次磁盘；两个进程在毫秒级的窗口里交错时，后保存的一方会把先保存的一方刚写的结果盖掉，记账的 0% 可能因此回到 100%，直到下一次记账、探测或载荷补上。
5. 报错里没有倒计时时每次都提醒一次（没有窗口可去重）；没有观察到这种报错。
6. 本机应用于 2026-12-08 18:54 装入（版本标着 1.0.10），核心与 `e8a1ba9` 一致，含这次修复。
7. 没有在界面里点按确认：桌面端只跑了 `tsc`、`eslint`、`vitest`。

### 导致了什么（代价与行为变化，不是缺陷）

- Claude / GPT 报错有桌面通知，会话状态写明何时恢复；不再只给一条「没能确认原因」的提醒。
- 额度报错当场多一次缓存读写和一次账号重读（桌面端多跑一次 `agy-core accounts`）。
- 自动轮换的会话碰到 Claude / GPT 限额时先换号；没有账号能接手时留在原账号，由用户决定：用 `/model` 改用 Gemini，或自行切换账号。

### 踩坑经验

1. 「报错被认出」与「界面跟着变」是两件事：事实要在报错当场写进缓存，并且在汇报状态之前写，界面才不会落后于用户刚碰到的事。
2. 防落后载荷的保护要对着「真正会晚到的载荷」测：只在启动时送一次载荷的用例，关掉防护照样通过。
3. 对外部程序的报错措辞做白名单识别，白名单之外要有出口；这次的出口（`SUSPECT` 提醒）让报错没有彻底沉默，但只提醒不记账，所以界面照样落后。
4. 同一进程里的写入方要排同一个队：只让记账与载荷合并排队，刷新照样能在两者之间保存一份旧副本，把记账的 0% 盖回去；用例走刷新的真实保存路径，去掉轮次就失败。

### 修复统计与根治反思

- 修复轮次 2；提交 3 个（`318697b`、`83ba3b6`、`e8a1ba9`），之后只改本日志的补充提交不计。
- 同一类问题此前出现过：把「一次回答」当成账号事实（ROT-01）。这次相反，是事实发生了、没人记。仍需留意：agy 的报错措辞一旦又变，会重新落入 `SUSPECT`，只有提醒、没有记账；`tests/test_events.py` 里的真实事件夹具（`stop_third_party_payload.json`）只能保证已见过的措辞。

## APP-01 安装后启动应用报「没有找到 Antigravity」

### 现象

装完新构建，从 Cursor 的工具终端用 `open` 启动应用，界面停在「没有找到 Antigravity，请先安装 Antigravity 命令行工具（agy），再重新打开本应用」，账号为空。用户问「每次重装后都报错这个？」（2026-12-04）。

### 出现版本与时间

- `shell_env.rs` 以启动者的环境为底：`09c8fee:desktop/src-tauri/src/shell_env.rs:39`（2026-11-18，桌面端脚手架）和 `5610a0f^:desktop/src-tauri/src/shell_env.rs:62` 都是 `std::env::vars().collect()`，再用登录 shell 补 `PATH` 与 locale，`HOME` 一直跟着启动者走。
- 触发条件：启动者的 `HOME` 不是账号主目录。Cursor 的工具终端把 `HOME` 设成 `/Users/yululiu/.cursor-latest`，`open` 把调用者的环境交给被打开的应用，应用和它启动的核心就都以那个目录为家：核心在那里找不到 `~/.local/bin/agy`（`5610a0f^:agylib/_platform/darwin.py:70-76`），`agy_installed` 为假（`5610a0f^:agylib/cli_core.py:55`），账号库也是空的。
- 这次出现在 2026-12-04 装入 ROT-01、ROT-02 的修复版之后，从该终端启动应用时。此前几次重装是不是同一个原因无法核实（当时的进程已经不在）。
- 2026-12-05 用户又问「为什么老是出现」。1.0.3（`8372de7`）在这样的终端里启动，核心拿到的是真实 `HOME`（见「验证」），`agy` 在 `~/.local/bin/agy` 就找得到；同 bundle id 的旧构建（如 `~/.cache/agy-tools/app-backup/` 里 `b56094d` 的备份）会停在这个界面。这一次看到的是哪个实例无法核实：没有截图，也没有进程记录。

### 修复版本与时间

`5610a0f`（2026-12-04 20:55）：`shell_env.rs` 先把环境里的 `HOME` 换成系统登记的账号主目录，再去取登录 shell 的环境。随 1.0.3 发布（`v1.0.3` 指向的 `8372de7` 含它）。2026-12-04 22:35:34 装入本机的 1.0.3 二进制已在 2026-12-05 15:25 被 `c57ceca` 的构建取代；`shell_env.rs`、`core.rs`、`commands.rs` 在 `v1.0.3..c57ceca` 之间没有改动，修复原样保留。

### 根因

应用把启动者给的 `HOME` 当成账号主目录；agy 的登录、账号库、`~/.local/bin/agy` 都在账号真正的主目录里。

### 验证

- 单变量对照（修复前的代码）：只换 `HOME`，`agy-core health` 报 `agy_installed: false`、账号 0 个；用真 `HOME` 报 `true`、账号 3 个。
- `5610a0f` 带 5 个用例，3 处变异都被抓住：不固定 `HOME`（复现事故，取到 `/Users/yululiu/.cursor-latest`）、登录 shell 仍用启动者的环境启动、固定时不覆盖已有的 `HOME`。
- 端到端（2026-12-05）：在 `HOME` 被重定向的终端里用 `open -n` 启动两份改了 bundle id 的副本（不碰正在运行的应用）。旧构建（`b56094d` 的备份）：应用与它启动的 Python 子进程的 `HOME` 都是 `/Users/yululiu/.cursor-latest`。当时已装的 1.0.3：应用的 `HOME` 同样是被重定向的值，它启动的 Python 子进程是 `/Users/yululiu`，并接着启动了读钥匙串的 `security` 进程（`c57ceca:agylib/_platform/darwin.py:99-105`），旧构建没有。
- CI：`56fa197` 的 `desktop (macos-latest)` 与 `desktop (windows-latest)` 里「Test and lint Rust shell」都通过。
- 查找路径的提示（`4c699c4`，2026-12-05）：`health` 多带 `agy_path`，没找到时界面写出「已查找：<路径>，以及 PATH 中的 agy」，检测逻辑不变。真实 `bin/agy-core health` 只换 `HOME`：`/Users/yululiu/.cursor-latest` 时 `agy_installed: false`、`agy_path: /Users/yululiu/.cursor-latest/.local/bin/agy`；`/Users/yululiu` 时 `true`、`/Users/yululiu/.local/bin/agy`。
- 新增 4 个用例：核心 `tests/test_cli_core.py` 的 `test_health_names_the_agy_it_found`、`test_health_names_where_it_looked_when_agy_is_missing`，界面 `desktop/src/state/wiring.test.ts` 与 `desktop/src/App.test.tsx` 的未安装用例。在上一个提交 `95a06fd` 的代码上都失败（核心 `KeyError: 'agy_path'`，界面少了「已查找」一句），在 `4c699c4` 上通过。
- 装入本机（2026-12-05 15:25）：从 `c57ceca` 的干净导出构建，不含当时工作区里其它会话的改动。干净导出上前端 345 个用例、Python 629 个用例（3 个按平台跳过）通过；包内 55 个 `.py` 与 `bin/agy-core` 同该提交的源码逐字节一致，签名为 ad-hoc 且校验通过。用 `env -i HOME=/Users/yululiu … open …` 启动，采样时沿父进程链确认是新应用的子进程：先 `health`、后 `accounts`（PID 递增），没有崩溃报告。`health` 未通过时 `boot` 在 `c57ceca:desktop/src/state/wiring.ts:53-61` 返回，蓝屏状态下定时器也因 `boot.phase !== 'ready'` 不动（`c57ceca:desktop/src/state/wiring.ts:132`），应用不会去请求 `accounts`，所以这次启动没有停在这个界面；窗口内容本身没有直接看到（没有屏幕权限）。

### 遗漏了什么

1. 这一轮读本机账号数据时已经发现工具终端的 `HOME` 被重定向（得加 `env HOME=…`），却没有把它用到「启动刚装的应用」这一步，直接用了 `open`。
2. 此前靠「启动时记得用干净环境」，而不是让应用自己保证。
3. 这个界面只写「没有找到」，没写查了哪里：没装 agy 和核心查错了目录是同一句话，只能靠复现来区分。现在写出查找的路径（`4c699c4`）。

### 踩坑经验

1. GUI 应用的环境来自启动它的进程；从 IDE、agent、CI 的终端启动时，`HOME`、`PATH` 都可能不是用户的。应用要自己决定它依赖的目录，不信任启动者。
2. 启动刚装的应用用 `env -i HOME=… open …`，不沿用工具终端的环境。
3. 失败提示要带上判断所依据的事实（这里是查找的路径）；同一句话对应几种原因时，只能靠复现来分辨。

### 修复统计与根治反思

- 修复轮次 1；修复提交 1 个（`5610a0f`），另有 1 个诊断提交（`4c699c4`）。用户说「每次重装后都报错」，此前的次数无法核实。
- `4c699c4` 只补充提示、不改检测。`v1.0.3`（指向 `8372de7`）不含它，它随 `v1.0.4`（2026-12-05 发布）发布；2026-12-05 15:25 起本机装的是 `c57ceca` 的构建（界面仍标 1.0.3），2026-12-06 16:08 换成 v1.0.5 的发布包。相对 `v1.0.3`，它行为上只多两样：本条的提示、更新提示里显示发布说明（`7b3e31a`，只在检测到新版本时出现）；`603b66f` 与 `396731e` 只改排版、注释和导入写法；不含 `1f240ee` 起的 ROT-01 第 2 轮（`v1.0.4` 含）。原 1.0.3 的包存于 `~/.cache/agy-tools/app-backup/Agy 管家.app.pre-boot-path-20261205-152528`。
- 根治在应用里：不再依赖启动者的 `HOME`；启动方式的约定只是第二道防线。
