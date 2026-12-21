"""agy-core's `migrate` command: bringing in the setup of another status-bar tool.

[INPUT]
- agylib.cli_env::Environment, emit, log_error (POS: agy-core 命令的共用底座)
- agylib.errors::UserFacingError (POS: 面向用户的错误)
- agylib.migrate_apply::MigrationError, apply (POS: 执行迁移)
- agylib.migrate_journal::undo, undoable (POS: 迁移记录)
- agylib.migrate_plan::Options, build_plan (POS: 迁移计划)
- agylib.migrate_report (POS: 迁移报告)
[OUTPUT]
- add_migrate_command: 把 migrate 命令登记到命令行解析器
- run_migrate: `migrate [--apply] [--accounts-only] [--group NAME] [--rollback [STAMP]] [--json]`
[POS] agy-core 的迁移命令。默认只预览，加 `--apply` 才真的迁移，`--rollback` 撤销；给人看的是
      文字，`--json` 给桌面应用。
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Mapping
from datetime import datetime

from agylib.cli_env import Environment, emit, log_error
from agylib.errors import UserFacingError
from agylib.migrate_apply import MigrationError, apply
from agylib.migrate_journal import undo, undoable
from agylib.migrate_plan import Options, build_plan
from agylib.migrate_report import plan_json, render, render_undone, undone_json

_MACOS_ONLY = "从 agy-bar 迁移目前只支持 macOS"
_EITHER = "--rollback 不能和 --apply 一起用"
_UNDO_HINT = "已经做的改动可以撤销：agy-core migrate --rollback"


def _show(args: argparse.Namespace, data: Mapping[str, object], text: str) -> None:
    if args.json:
        emit(data)
    else:
        print(text, flush=True)


def _migrate(args: argparse.Namespace, env: Environment) -> int:
    if not env.terminal.darwin:
        raise UserFacingError(_MACOS_ONLY)
    if args.rollback is not None:
        if args.apply:
            raise UserFacingError(_EITHER)
        undone = undo(env.migrations_dir, args.rollback or None, env.store)
        _show(args, undone_json(undone), render_undone(undone))
        return 0
    # A preview never reads the logins agy-bar keeps in the keychain: macOS would ask about each.
    options = Options(accounts_only=args.accounts_only, group=args.group, ask_keychain=args.apply)
    plan = build_plan(env, options)
    applied = args.apply and plan.found
    record = apply(env, plan, datetime.now()) if applied else ""
    _show(
        args,
        plan_json(plan, applied=applied, record=record, undoable=undoable(env.migrations_dir)),
        render(plan, applied=applied, record=record),
    )
    return 0


def _failed(args: argparse.Namespace, env: Environment, error: UserFacingError) -> int:
    log_error(env, error)
    undoable = isinstance(error, MigrationError) and error.recorded
    if args.json:
        emit({"error": str(error), "undoable": undoable})
    else:
        print(error, file=sys.stderr)
        if undoable:
            print(_UNDO_HINT, file=sys.stderr)
    return 1


def run_migrate(args: argparse.Namespace, env: Environment) -> int:
    try:
        return _migrate(args, env)
    except UserFacingError as exc:
        return _failed(args, env, exc)


def add_migrate_command(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    migrate = commands.add_parser(
        "migrate",
        help="bring in another status-bar tool's setup: a preview unless --apply is given",
    )
    migrate.add_argument(
        "--apply", action="store_true", help="really migrate (the default only shows)"
    )
    migrate.add_argument(
        "--accounts-only",
        action="store_true",
        help="bring the accounts and settings over and leave the other tool installed",
    )
    # `--group=<name>` keeps a name that starts with a dash from being read as an option.
    migrate.add_argument(
        "--group",
        default="",
        help="the rotation group the accounts that take part in switching join",
    )
    migrate.add_argument(
        "--rollback",
        nargs="?",
        const="",
        default=None,
        metavar="STAMP",
        help="undo a migration: the latest one, or the one with this name",
    )
    migrate.add_argument("--json", action="store_true", help="print JSON, for the app")
    migrate.set_defaults(run=run_migrate)
