"""Carrying a migration out: accounts and settings come over, then agy管家 replaces agy-bar.

The order is what keeps the user safe. Accounts and settings come first and only add; agy管家
is wired in next; agy-bar is taken out last. If any step fails, agy-bar is still as it was (or
the migration can be undone from its record), and no login of agy-bar is ever deleted.

[INPUT]
- agylib.account_aliases::set_alias (POS: 账号别名)
- agylib.account_weights::set_weight (POS: 账号权重)
- agylib.agy_bar_files::SHELL_MARKERS, SKILL_NAMES, Layout, read_object_file
  (POS: agy-bar 的文件布局与账号库)
- agylib.agy_bar_wiring (POS: agy-bar 接入 agy 的位置)
- agylib.cli_env::Environment, install_hook, keyring_marker (POS: agy-core 命令的共用底座)
- agylib.display_switch::set_enabled (POS: 会话显示开关)
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.migrate_journal::Journal, Watch, new_stamp, recording (POS: 迁移记录)
- agylib.migrate_plan::Action, Plan (POS: 迁移计划)
- agylib.proxy::save (POS: 代理设置与注入)
- agylib.roster::add_account (POS: 账号名单编辑)
- agylib.rotation_groups::assign, load_rotation_groups (POS: 轮换分组)
- agylib.shell_rc (POS: shell 启动文件)
- agylib.skills::SKILLS (POS: 会话命令的技能登记)
- agylib.terminal_setup::install (POS: 终端命令)
[OUTPUT]
- apply: 执行一份迁移计划，返回迁移记录的名字
- MigrationError: 迁移中途停下，已做的改动记在记录里
[POS] 执行迁移。先加后换：账号与设置只增不改，再接入 agy管家，最后才拿掉 agy-bar 的接入；全程记录
      改动，随时可以撤销。
"""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

from agylib import account_aliases, account_weights, display_switch, proxy, roster, rotation_groups
from agylib import skills as agy_auto_skills
from agylib.agy_bar_files import SHELL_MARKERS, SKILL_NAMES, Layout, read_object_file
from agylib.agy_bar_wiring import (
    bar_skills,
    has_bar_shim,
    hooks_without_bar,
    settings_without_bar,
    shell_files,
)
from agylib.cli_env import Environment, install_hook, keyring_marker
from agylib.errors import UserFacingError
from agylib.migrate_journal import Journal, Watch, new_stamp, recording
from agylib.migrate_plan import Action, Plan
from agylib.shell_rc import current_shell, read_rc, strip_block, write_rc
from agylib.terminal_setup import install

_WRITE_FAILED = "有文件没能写入，请确认磁盘与目录可以写入后再试"


class MigrationError(UserFacingError):
    """The migration stopped half way."""

    def __init__(self, message: str, detail: str = "", *, recorded: bool) -> None:
        super().__init__(message, detail)
        # Whether what it had changed is kept in a record that can be undone.
        self.recorded = recorded


def _watch(env: Environment, plan: Plan) -> Watch:
    """Every place the migration may write; the record is the difference it finds there."""
    layout = plan.layout
    shell = current_shell(env.terminal.home, env.terminal.environ, darwin=env.terminal.darwin)
    # A start-up file that links into the user's dotfiles changes where the link points.
    rc_files = [path.resolve() for path in dict.fromkeys([shell.rc, *plan.shell_files])]
    marker = keyring_marker(env)
    files = (
        layout.settings_file,
        layout.hooks_file,
        layout.previous_settings_file,
        env.accounts_file,
        env.account_aliases_file,
        env.account_weights_file,
        env.rotation_groups_file,
        env.proxy_file,
        env.title_file,
        *rc_files,
        *((marker,) if marker is not None else ()),
    )
    skills = (
        tuple(env.skills_dir / skill.folder for skill in agy_auto_skills.SKILLS)
        if env.skills_dir is not None
        else ()
    )
    folders = dict.fromkeys([env.terminal.command_dir, env.hook_bin.parent])
    return Watch(
        files=files,
        trees=(layout.app_dir, *(layout.skills_dir / name for name in SKILL_NAMES), *skills),
        # agy-bar's command and the scripts and links of agy管家 sit side by side in one folder.
        patterns=tuple((folder, "agy-*") for folder in folders),
    )


def _import_accounts(env: Environment, plan: Plan, journal: Journal) -> None:
    additions = [item for item in plan.accounts if item.action is Action.ADD]
    if not additions:
        return
    # Settled before the list grows: an account that joins no group must not be put in the
    # default one by the first reading of a groups file that does not exist yet.
    rotation_groups.load_rotation_groups(env.accounts_file, env.rotation_groups_file)
    for item in additions:
        # A login agy管家 already holds for the address is the newer one: it stays.
        if env.store.backup_raw(item.email) is None:
            env.store.write_backup(item.email, item.payload)
            journal.keep_login(item.email, env.store.backup_raw(item.email) or "")
        roster.add_account(item.email, env.accounts_file)
        if item.alias:
            account_aliases.set_alias(item.email, item.alias, env.account_aliases_file)
        if item.weight:
            account_weights.set_weight(item.email, item.weight, env.account_weights_file)
        if item.group:
            rotation_groups.assign(
                item.email, item.group, env.accounts_file, env.rotation_groups_file
            )


def _carry_settings(env: Environment, plan: Plan) -> None:
    if plan.proxy is not None:
        proxy.save(env.proxy_file, plan.proxy)
    if plan.title_off:
        display_switch.set_enabled(env.title_file, False)


def _remove_skill(path: Path) -> None:
    path.unlink()
    # Stays when the user keeps something else beside the skill.
    try:
        path.parent.rmdir()
    except OSError:
        return


def _take_out_agy_bar(layout: Layout, env: Environment) -> None:
    settings = read_rc(layout.settings_file)
    cleaned = settings_without_bar(settings, read_object_file(layout.previous_settings_file))
    if cleaned != settings:
        write_rc(layout.settings_file, cleaned)
    layout.previous_settings_file.unlink(missing_ok=True)
    hooks = read_rc(layout.hooks_file)
    remaining = hooks_without_bar(hooks)
    if remaining is None:
        layout.hooks_file.unlink(missing_ok=True)
    elif remaining != hooks:
        write_rc(layout.hooks_file, remaining)
    for path in bar_skills(layout):
        _remove_skill(path)
    if has_bar_shim(layout):
        layout.shim.unlink()
    # Start-up files the terminal setup did not look in.
    for path in shell_files(layout, env.terminal.environ, darwin=env.terminal.darwin):
        write_rc(path, strip_block(read_rc(path), SHELL_MARKERS))
    if layout.app_dir.is_symlink():
        layout.app_dir.unlink()
    else:
        shutil.rmtree(layout.app_dir, ignore_errors=True)
    if layout.app_dir.exists():
        raise OSError(f"cannot remove {layout.app_dir}")


def _switch_over(env: Environment, plan: Plan) -> None:
    # agy管家 goes in before agy-bar comes out: a failure in between leaves agy-bar as it was.
    install_hook(env)
    install(env.terminal, replacing=[SHELL_MARKERS])
    _take_out_agy_bar(plan.layout, env)


def _stopped(error: OSError | UserFacingError) -> str:
    reason = str(error) if isinstance(error, UserFacingError) else _WRITE_FAILED
    return f"迁移没有做完：{reason}"


def apply(env: Environment, plan: Plan, now: datetime) -> str:
    """Carry `plan` out; the name of the record that can undo it ("" when nothing changed).

    Raises UserFacingError when it must not start (a login that could not be read) and
    MigrationError when it stopped half way.
    """
    if plan.blocked:
        raise UserFacingError(plan.blocked)
    stamp = new_stamp(env.migrations_dir, now)
    try:
        with recording(env.migrations_dir, _watch(env, plan), stamp) as journal:
            _import_accounts(env, plan, journal)
            _carry_settings(env, plan)
            if plan.switch_over:
                _switch_over(env, plan)
    except (OSError, UserFacingError) as exc:
        detail = exc.for_journal() if isinstance(exc, UserFacingError) else str(exc)
        recorded = (env.migrations_dir / stamp).is_dir()
        raise MigrationError(_stopped(exc), detail, recorded=recorded) from exc
    return stamp if (env.migrations_dir / stamp).is_dir() else ""
