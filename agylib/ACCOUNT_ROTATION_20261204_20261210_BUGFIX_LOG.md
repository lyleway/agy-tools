# 账号轮换 BUGFIX 日志（2026-12-04 至 2026-12-10）

> 整体架构：[ARCHITECTURE.md](../ARCHITECTURE.md) · 模块：[agylib](_ARCH.md) · 相关方案：[ACCOUNT_ROTATION_SYSTEM.md](ACCOUNT_ROTATION_SYSTEM.md)
>
> 记录规则：每 7 天一个文件，自该组第一条记录当天起算，同一功能模块的 bug 记在一起；下一组从 2026-12-11 起，文件名 `ACCOUNT_ROTATION_20261211_20261217_BUGFIX_LOG.md`。条目只写当前结论，被推翻或过时的描述随时改掉。

## 总览

| 编号 | 问题 | 出现版本 | 修复版本 | 修复轮次 | 状态 |
| --- | --- | --- | --- | --- | --- |
| ROT-01 | 自动换号误报「其余账号额度均不足」，另一个轮换账号明明有额度 | `b56094d`（App 1.0.2，出问题时本机运行的构建）；拒绝跳过部分由 `bc3977d`（2026-11-21）引入 | `a3ccc97`、`93bc20e`、`67460ee`、`96111db`、`9134f4a`（均 2026-12-04）；`1f240ee`、`8f9b886`（2026-12-05，放弃时的日志细节） | 2 | 已修复，2026-12-04 装入本机，随 1.0.3 发布；日志细节已合入 main，随 v1.0.4 发布（2026-12-05），未装入本机 |
| ROT-02 | AUTO 启动会话时轮换池账号都被缓存标为已拒绝，`choose_account` 抛 `IndexError` | `bc3977d`（2026-11-21），`b56094d` 同样含有 | `a3ccc97` | 1 | 已修复，2026-12-04 装入本机，随 1.0.3 发布 |
| ROT-03 | 测试 `test_sigterm_while_probing_stops_without_relaunching` 在机器繁忙时偶发 `143 != 0` | `263fd40`（2026-11-27） | `96111db` | 1 | 已修复（仅测试） |
| APP-01 | 安装后启动应用，界面停在「没有找到 Antigravity」，账号为空 | `09c8fee`（2026-11-18）起：`shell_env.rs` 以启动者的环境为底，`HOME` 跟着启动者走 | `5610a0f`（2026-12-04） | 1 | 已修复，随 1.0.3 发布并装入本机，2026-12-05 端到端验证通过；界面补充「已查找」路径（`4c699c4`）2026-12-05 装入本机，随 v1.0.4 发布（2026-12-05） |

这些修复（ROT-01 的第 2 轮除外，见状态列）随 App 1.0.3 发布；装入本机的构建在修复前后都标着 1.0.2，所以本文的「版本」都以提交为准。APP-01 不是选号问题，而是安装 ROT-01、ROT-02 的修复时碰到的桌面端启动问题，同一次安装里暴露，记在同一组。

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

- `agylib/selection.py`：除新鲜的 `ok` 报告外，候选账号的任何回答（失败、拒绝、没登录，无论多新）都用 `refresh_stale(need_report=True)` 重新询问；重问仍失败时，用最后一份显示过额度的好报告兜底（`Choice.confirmed=False`，切换提示写明「这次没能确认」），登录失效（`auth_failed`）与「上次显示已用完」不兜底（`selection.py:149-163`）；没有可用账号且有候选没查清时抛 `UnjudgedAccountsError`，「额度均不足」只在每个候选都给出新鲜报告且都没额度时才说（`selection.py:223-227`）；`rank` 把已拒绝账号排到最后而不是丢掉。
- `agylib/usage_cache.py`、`agylib/quota.py`：`unsupported_region` 不再按 24 小时缓存，和报告一样 30 分钟，只有 `ineligible` 保持 24 小时；`needs_probe` 新增 `need_report`（`usage_cache.py:126`）。
- `agylib/supervisor_settings.py`：放弃后的冷却从 600 秒降到 60 秒（`supervisor_settings.py:32`）。
- `agylib/supervisor_messages.py`：切换提示区分「剩余 X%」与「上次查到剩余 X%，这次没能确认」。
- `desktop/src/domain/quota.ts`：`unsupported_region` 与核心保持同一有效期（`quota.ts:259-262`）。
- 第 2 轮（`1f240ee`、`8f9b886`，2026-12-05）：`agylib/selection.py` 的 `pick_account` 在每个候选都给出新鲜报告且都没额度时返回 `Shortfall`（原来返回 `None`），`detail` 逐个写出候选在该模型家族各窗口的剩余额度，报告里没有数据的窗口写「无数据」（`selection.py:47-51`、`166-171`、`227`）；`agylib/supervisor.py` 把它写进事件日志，接在照旧的提示后面（`supervisor.py:330`）。桌面通知和会话状态里的提示文字不变，选号结果与询问顺序不变。四个窗口的显示名收进 `agylib/quota.py` 的 `BUCKET_LABELS`，终端的额度视图 `render.py` 共用；`BUCKET_KEYS` 由它推出（`8f9b886`），两处不会分叉，否则放弃时拼日志会因缺显示名抛 `KeyError`。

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
- 「其余账号额度均不足」现在只在每个候选都给出新鲜报告、且报告里这个模型家族没有可用额度时才出现。「没有可用额度」包括用尽，也包括报告里根本没有该家族的额度行（`score` 记为 -1，`selection.py:111-125`）：2026-12-05 本机缓存里 `yululiu2018`（Trial）的 Claude 两行就是这样，按这条规则它不会被选去接 Claude 会话。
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
6. 第 2 轮的日志细节没有装入本机：本机运行的 1.0.3 放弃时仍只写固定文案。它不改变选号结果（上面 6000 个场景的新旧对照一致），所以没有为它单独重装；随 v1.0.4（2026-12-05 发布）生效。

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
- 出现版本：`bc3977d` 起（`rank` 开始丢掉已拒绝账号），`b56094d` 同样含有。桌面端在这种状态下不会提供 AUTO（`desktop/src/components/dialogs/AccountChoice.tsx:114`、`NewSessionDialog.tsx:231-233` 要求 `autoPick` 非空），所以只有命令行直接启动，或界面与核心对拒绝的判断不一致时才会碰到。
- 修复：`a3ccc97` 让 `rank` 把已拒绝账号排到最后而不是丢掉，由 agy 自己判断（`agylib/launch.py:84` 不变）；用例 `test_auto_still_starts_when_every_pool_account_is_known_refused`。修复前的 `fd8c64e` 树上运行该用例、旧构建 `b56094d` 的代码上直接调用 `choose_account`，都得到 `IndexError: list index out of range`。
- 经验：过滤掉候选之后，调用方取 `[0]` 之前必须保证非空；「过滤」和「排序」放在同一个函数里时，过滤会悄悄改变调用方的前提。

## ROT-03 SIGTERM 测试偶发失败

- 现象：全量测试中 `test_sigterm_while_probing_stops_without_relaunching` 失败一次，`AssertionError: 143 != 0`；单独运行与分组运行都通过。
- 根因：测试用 0.5 秒的定时器发 SIGTERM，而假 agy 要先启动 Python 才装上 SIGTERM 处理器（`tests/fake_agy.py:210-215`）；机器繁忙时 0.5 秒内没装好，agy 被信号直接杀掉（143）。定时器自 `263fd40`（2026-11-27）起一直是这样。
- 复现：`PYTHONPATH` 指向一个只含 `sitecustomize.py`（`import time; time.sleep(1.0)`）的目录，让每个 Python 子进程慢启动 1 秒。旧测试在修复前的工作树 3/3 失败、在 `fd8c64e` 树 1/1 失败，报错同上。
- 修复：`96111db` 让测试等到选号真正开始（`Scenario.pick_calls` 非空，此时假 agy 的处理器早已装好）再发信号（`tests/test_supervisor_process.py:50-59`）。同一慢启动条件下 5/5 通过，常规条件 20/20 通过；把选号对停止请求的响应拿掉（变异）后，该测试因耗时 30.8 秒不小于 10 秒而失败，说明它仍能抓住原本要保护的行为。
- 经验：测试里用固定延时去撞进程内部状态，机器繁忙时有偶发的风险；要等一个可观察的状态。
- 同类排查：`tests/test_conversation_meta.py` 里有两个用 `threading.Timer`（0.25、0.35、0.55 秒）的用例（`test_supervisor_stays_busy_while_background_task_not_fully_idle`、`test_supervisor_stays_busy_while_detached_script_runs_after_db_clears`）。两个用例一起各跑 24 次：常规 12 次、每个 Python 进程启动先睡 1 秒 4 次、8 个满载循环同时占用 CPU 8 次（负载均值最高 26），全部通过，没有改动。固定延时的窗口仍在；它们在繁忙的机器上失败时，照上面的做法改成等待可观察的状态。

## APP-01 安装后启动应用报「没有找到 Antigravity」

### 现象

装完新构建，从 Cursor 的工具终端用 `open` 启动应用，界面停在「没有找到 Antigravity，请先安装 Antigravity 命令行工具（agy），再重新打开本应用」，账号为空。用户问「每次重装后都报错这个？」（2026-12-04）。

### 出现版本与时间

- `shell_env.rs` 以启动者的环境为底：`09c8fee`（2026-11-18，桌面端脚手架）的 `shell_env.rs:39` 和 `5610a0f^` 的 `shell_env.rs:62` 都是 `std::env::vars().collect()`，再用登录 shell 补 `PATH` 与 locale，`HOME` 一直跟着启动者走。
- 触发条件：启动者的 `HOME` 不是账号主目录。Cursor 的工具终端把 `HOME` 设成 `/Users/yululiu/.cursor-latest`，`open` 把调用者的环境交给被打开的应用，应用和它启动的核心就都以那个目录为家：核心在那里找不到 `~/.local/bin/agy`（`agylib/_platform/darwin.py:70-76`），`agy_installed` 为假（`agylib/cli_core.py:55`），账号库也是空的。
- 这次出现在 2026-12-04 装入 ROT-01、ROT-02 的修复版之后，从该终端启动应用时。此前几次重装是不是同一个原因无法核实（当时的进程已经不在）。
- 2026-12-05 用户又问「为什么老是出现」。1.0.3（`8372de7`）在这样的终端里启动，核心拿到的是真实 `HOME`（见「验证」），`agy` 在 `~/.local/bin/agy` 就找得到；同 bundle id 的旧构建（如 `~/.cache/agy-tools/app-backup/` 里 `b56094d` 的备份）会停在这个界面。这一次看到的是哪个实例无法核实：没有截图，也没有进程记录。

### 修复版本与时间

`5610a0f`（2026-12-04 20:55）：`shell_env.rs` 先把环境里的 `HOME` 换成系统登记的账号主目录，再去取登录 shell 的环境。随 1.0.3 发布（`v1.0.3` 指向的 `8372de7` 含它）。2026-12-04 22:35:34 装入本机的 1.0.3 二进制已在 2026-12-05 15:25 被 `c57ceca` 的构建取代；`shell_env.rs`、`core.rs`、`commands.rs` 在 `v1.0.3..c57ceca` 之间没有改动，修复原样保留。

### 根因

应用把启动者给的 `HOME` 当成账号主目录；agy 的登录、账号库、`~/.local/bin/agy` 都在账号真正的主目录里。

### 验证

- 单变量对照（修复前的代码）：只换 `HOME`，`agy-core health` 报 `agy_installed: false`、账号 0 个；用真 `HOME` 报 `true`、账号 3 个。
- `5610a0f` 带 5 个用例，3 处变异都被抓住：不固定 `HOME`（复现事故，取到 `/Users/yululiu/.cursor-latest`）、登录 shell 仍用启动者的环境启动、固定时不覆盖已有的 `HOME`。
- 端到端（2026-12-05）：在 `HOME` 被重定向的终端里用 `open -n` 启动两份改了 bundle id 的副本（不碰正在运行的应用）。旧构建（`b56094d` 的备份）：应用与它启动的 Python 子进程的 `HOME` 都是 `/Users/yululiu/.cursor-latest`。当时已装的 1.0.3：应用的 `HOME` 同样是被重定向的值，它启动的 Python 子进程是 `/Users/yululiu`，并接着启动了读钥匙串的 `security` 进程（`agylib/_platform/darwin.py:99-105`），旧构建没有。
- CI：`56fa197` 的 `desktop (macos-latest)` 与 `desktop (windows-latest)` 里「Test and lint Rust shell」都通过。
- 查找路径的提示（`4c699c4`，2026-12-05）：`health` 多带 `agy_path`，没找到时界面写出「已查找：<路径>，以及 PATH 中的 agy」，检测逻辑不变。真实 `bin/agy-core health` 只换 `HOME`：`/Users/yululiu/.cursor-latest` 时 `agy_installed: false`、`agy_path: /Users/yululiu/.cursor-latest/.local/bin/agy`；`/Users/yululiu` 时 `true`、`/Users/yululiu/.local/bin/agy`。
- 新增 4 个用例：核心 `tests/test_cli_core.py` 的 `test_health_names_the_agy_it_found`、`test_health_names_where_it_looked_when_agy_is_missing`，界面 `desktop/src/state/wiring.test.ts` 与 `desktop/src/App.test.tsx` 的未安装用例。在上一个提交 `95a06fd` 的代码上都失败（核心 `KeyError: 'agy_path'`，界面少了「已查找」一句），在 `4c699c4` 上通过。
- 装入本机（2026-12-05 15:25）：从 `c57ceca` 的干净导出构建，不含当时工作区里其它会话的改动。干净导出上前端 345 个用例、Python 629 个用例（3 个按平台跳过）通过；包内 55 个 `.py` 与 `bin/agy-core` 同该提交的源码逐字节一致，签名为 ad-hoc 且校验通过。用 `env -i HOME=/Users/yululiu … open …` 启动，采样时沿父进程链确认是新应用的子进程：先 `health`、后 `accounts`（PID 递增），没有崩溃报告。`health` 未通过时 `boot` 在 `desktop/src/state/wiring.ts:53-61` 返回，蓝屏状态下定时器也因 `boot.phase !== 'ready'` 不动（`wiring.ts:132`），应用不会去请求 `accounts`，所以这次启动没有停在这个界面；窗口内容本身没有直接看到（没有屏幕权限）。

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
- `4c699c4` 只补充提示、不改检测。`v1.0.3`（指向 `8372de7`）不含它，它随 `v1.0.4`（2026-12-05 发布）发布；2026-12-05 15:25 起本机装的是 `c57ceca` 的构建，界面仍标 1.0.3。相对 `v1.0.3`，它行为上只多两样：本条的提示、更新提示里显示发布说明（`7b3e31a`，只在检测到新版本时出现）；`603b66f` 与 `396731e` 只改排版、注释和导入写法；不含 `1f240ee` 起的 ROT-01 第 2 轮（`v1.0.4` 含）。原 1.0.3 的包存于 `~/.cache/agy-tools/app-backup/Agy 管家.app.pre-boot-path-20261205-152528`。
- 根治在应用里：不再依赖启动者的 `HOME`；启动方式的约定只是第二道防线。
