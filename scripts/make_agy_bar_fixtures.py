#!/usr/bin/env python3
"""Regenerate tests/fixtures/agy_bar/<version>/ with the real agy-bar installer.

The migration from agy-bar is tested against what agy-bar itself leaves on a machine, so the
fixtures are not written by hand: each scenario runs agy-bar's own installer (and its own account
store and config commands) in a scratch home folder, and the tree it leaves is stored with the
home folder written as `{HOME}`. The accounts are made up; no real login is ever involved, and
agy-bar's keychain is replaced by an in-memory one.

[INPUT]
- PACKAGE_DIR: the unpacked agy-bar npm package (the folder holding `bin/` and `src/`)
- node on the PATH
[OUTPUT]
- tests/fixtures/agy_bar/v<version>/<scenario>/: the files under the scratch home
- tests/fixtures/agy_bar/v<version>/vault/_keychain.json: the secrets agy-bar kept in the keychain
[POS] agy-bar 迁移测试夹具的生成脚本。用 agy-bar 自带的安装器和账号库在临时家目录里生成它留下的
      真实文件，再把家目录换成 {HOME} 存成夹具。

Usage: python3 scripts/make_agy_bar_fixtures.py PACKAGE_DIR [OUT_DIR]
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE_PATH = "/usr/local/bin/node"
# What the installer wrote to the runtime folder is replaced by files this small: the tests only
# need the folder, and the script paths the installed commands name.
RUNTIME_STUBS = (
    "app/package.json",
    "app/bin/agy-bar.mjs",
    "app/src/statusline.mjs",
    "app/src/title.mjs",
    "app/src/tui-hook.mjs",
)

VAULT_SCRIPT = """
import { pathToFileURL } from 'node:url';
import { writeFileSync } from 'node:fs';
const [pkg, baseDir, home, keychainOut] = process.argv.slice(2);
const store = await import(pathToFileURL(`${pkg}/src/account-store.mjs`).href);
const secrets = {};
const keyring = {
  isAvailable: () => true,
  get: (service, account) => secrets[service]?.[account] ?? null,
  set: (service, account, value) => { (secrets[service] ??= {})[account] = value; },
  delete: (service, account) => { delete secrets[service]?.[account]; },
};
const b64u = (value) => Buffer.from(JSON.stringify(value)).toString('base64url');
const jwt = (claims) => `${b64u({ alg: 'none' })}.${b64u(claims)}.fake-signature`;
const token = (n, extra = {}) => ({
  access_token: `ya29.fake-access-${n}`,
  refresh_token: `1//fake-refresh-${n}`,
  token_type: 'Bearer',
  expiry: '2099-01-01T00:00:00Z',
  ...extra,
});
const native = (email, n) => JSON.stringify({
  auth_method: 'consumer',
  id_token_email: email,
  token: token(n, { id_token: jwt({ email, sub: `sub-${n}` }) }),
});
const candidate = (alias, email, tier, rawSecret) => ({
  alias,
  tier,
  rawSecret,
  maskedEmail: email ? store.maskEmail(email) : null,
});
const wire = (value) => `go-keyring-base64:${Buffer.from(value).toString('base64')}`;
const options = { baseDir, home, keyring };
store.upsertImportedAccounts([
  candidate('alice', 'alice@gmail.com', 'PRO', native('alice@gmail.com', 1)),
  candidate('lab', 'carol@example.com', null, native('carol@example.com', 3)),
  candidate('ghost', null, null, JSON.stringify({ auth_method: 'consumer', token: token(5) })),
  candidate('7', 'erin@example.com', null, wire(native('erin@example.com', 6))),
], { ...options, storage: 'file' });
store.upsertImportedAccounts([
  candidate('work', 'bob@example.com', 'ULTRA', native('bob@example.com', 2)),
  candidate('dave', 'dave@example.com', 'FREE', JSON.stringify({
    auth_method: 'consumer',
    token: token(4, { id_token: jwt({ email: 'dave@example.com', sub: 'sub-4' }) }),
  })),
], { ...options, storage: 'keychain' });
store.setAccountWeight('work', 90, { baseDir });
store.setAccountWeight('lab', 0, { baseDir });
writeFileSync(keychainOut, JSON.stringify(secrets, null, 2) + '\\n');
"""


def run(command: list[str], home: Path, shell: str = "/bin/zsh") -> None:
    environment = {"HOME": str(home), "SHELL": shell, "PATH": os.environ["PATH"]}
    subprocess.run(command, env=environment, check=True, capture_output=True, text=True)


@dataclass(frozen=True)
class Scenario:
    shell: str = "/bin/zsh"
    shell_hook: bool = True
    seed: Callable[[Path], None] | None = None
    after: Callable[[Path, Path], None] | None = None


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def seed_customized(home: Path) -> None:
    write(
        home / ".gemini/antigravity-cli/settings.json",
        json.dumps(
            {
                "model": "gemini-3-pro",
                "statusLine": {"type": "command", "command": "~/bin/my-status", "enabled": True},
                "title": {"type": "command", "command": "~/bin/my-title", "enabled": True},
            },
            indent=2,
        )
        + "\n",
    )
    write(
        home / ".gemini/config/hooks.json",
        json.dumps(
            {"my-logger": {"PreInvocation": [{"type": "command", "command": "~/bin/log-it"}]}},
            indent=2,
        )
        + "\n",
    )
    write(home / ".gemini/skills/stats/SKILL.md", "---\nname: stats\n---\nMy own stats skill.\n")
    write(home / ".zshrc", "export PATH=\"$HOME/bin:$PATH\"\nalias ll='ls -l'\n")


def seed_custom_agy(home: Path) -> None:
    write(home / ".zshrc", "# my setup\nalias agy='agy --yolo'\n")


def seed_bash_profile(home: Path) -> None:
    write(home / ".bash_profile", "export EDITOR=vim\n")


def after_vault(package: Path, home: Path) -> None:
    base = home / ".gemini/config/agy-bar"
    script = home.parent / "vault.mjs"
    script.write_text(VAULT_SCRIPT, encoding="utf-8")
    keychain = home.parent / "_keychain.json"
    run(["node", str(script), str(package), str(base), str(home), str(keychain)], home)
    agy_bar = [str(package / "bin/agy-bar.mjs")]
    run(["node", *agy_bar, "proxy", "set", "http://127.0.0.1:7890"], home)
    run(["node", *agy_bar, "proxy", "mode", "manual"], home)
    run(["node", *agy_bar, "proxy", "bypass", "localhost,.corp.example"], home)
    run(["node", *agy_bar, "config", "set", "autoSwitchOnLimit", "on", "tabTitle", "off"], home)
    (base / "accounts/.lock").unlink(missing_ok=True)


SCENARIOS = {
    "plain": Scenario(),
    "customized": Scenario(seed=seed_customized),
    "custom-agy": Scenario(seed=seed_custom_agy),
    "bash-profile": Scenario(shell="/bin/bash", seed=seed_bash_profile),
    "vault": Scenario(after=after_vault),
}


def stub_runtime(home: Path) -> None:
    base = home / ".gemini/config/agy-bar"
    package_json = (base / "app/package.json").read_text(encoding="utf-8")
    shutil.rmtree(base / "app")
    for stub in RUNTIME_STUBS:
        write(base / stub, "// stand-in for the agy-bar runtime\n")
    write(base / "app/package.json", package_json)


def stored(home: Path, node: Path, target: Path) -> None:
    """Copy the tree under `home` into `target`, with the machine-specific paths made generic."""
    for source in sorted(home.rglob("*")):
        if source.is_dir():
            continue
        destination = target / source.relative_to(home)
        destination.parent.mkdir(parents=True, exist_ok=True)
        text = source.read_text(encoding="utf-8")
        destination.write_text(
            text.replace(str(node), NODE_PATH).replace(str(home), "{HOME}"), encoding="utf-8"
        )
        shutil.copymode(source, destination)


def build(package: Path, name: str, scenario: Scenario, target: Path) -> None:
    node = Path(os.path.realpath(shutil.which("node") or "node"))
    with tempfile.TemporaryDirectory() as scratch_name:
        scratch = Path(os.path.realpath(scratch_name))
        home = scratch / "home"
        home.mkdir()
        if scenario.seed:
            scenario.seed(home)
        install = ["node", str(package / "bin/agy-bar.mjs"), "install", "-y"]
        run([*install, *(["--proxy-hook"] if scenario.shell_hook else [])], home, scenario.shell)
        stub_runtime(home)
        if scenario.after:
            scenario.after(package, home)
        stored(home, node, target / name)
        keychain = scratch / "_keychain.json"
        if keychain.exists():
            shutil.copy(keychain, target / name / "_keychain.json")


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    package = Path(argv[0]).resolve()
    version = json.loads((package / "package.json").read_text(encoding="utf-8"))["version"]
    out = Path(argv[1]) if len(argv) > 1 else ROOT / "tests/fixtures/agy_bar" / f"v{version}"
    shutil.rmtree(out, ignore_errors=True)
    for name, scenario in SCENARIOS.items():
        build(package, name, scenario, out)
        print(f"{name}: done")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
