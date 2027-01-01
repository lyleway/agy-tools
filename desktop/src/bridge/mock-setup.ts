/**
 * The terminal side of the simulated bridge: the terminal commands, what sessions show, and the
 * move from agy-bar, which changes the simulated machine the way the core would.
 *
 * [INPUT]
 * - bridge/mock-types::Answer, MockControls, MockOptions (POS: 模拟桥类型)
 * - bridge/types::Bridge (POS: 后端桥接口)
 * - domain/migration::MigrationPlan, nothingToDo, tally (POS: 从 agy-bar 迁移)
 * - domain/terminal::CompactionMode, DisplaySettings, LinkState, TerminalStatus (POS: 终端命令与设置语义)
 * [OUTPUT]
 * - bareTerminal / sampleMigration / noAgyBar: 样例：什么都没设置的终端、agy-bar 留下的东西、没有 agy-bar
 * - createMockSetup: 模拟终端命令、会话显示与从 agy-bar 迁移
 * [POS] 模拟桥的终端部分。终端命令、会话显示与迁移，迁移会像核心那样改变模拟的这台电脑，也能原样撤销。
 */

import { nothingToDo, tally } from '../domain/migration';
import type { MigrationPlan } from '../domain/migration';
import type {
  CompactionMode,
  DisplaySettings,
  LinkState,
  TerminalStatus,
} from '../domain/terminal';
import type { Answer, MockControls, MockOptions } from './mock-types';
import type { Bridge } from './types';

const UNSUPPORTED = 'Windows 上暂不支持这个功能';
const NOTHING_TO_UNDO = '没有可以撤销的迁移';
const RECORD = '20261219-120000';
const KEYCHAIN_NOTE = '有账号的登录保存在钥匙串里，正式迁移时才会读取，macOS 可能会请求你允许';
const KEYCHAIN_LOGIN = 'dave@example.com';

export type MockSetup = Pick<
  Bridge,
  | 'terminalStatus'
  | 'terminalInstall'
  | 'terminalUninstall'
  | 'displaySettings'
  | 'setDisplay'
  | 'compactionSettings'
  | 'setCompaction'
  | 'migrationPreview'
  | 'migrationApply'
  | 'migrationRollback'
>;

/** A machine where the terminal commands were never set up. */
export function bareTerminal(): TerminalStatus {
  return {
    supported: true,
    commands: { 'agy-auto': 'missing', 'agy-core': 'missing' },
    agy: 'plain',
    shell: 'zsh',
    rc_file: '/Users/me/.zshrc',
    command_dir: '/Users/me/.local/bin',
    on_path: true,
  };
}

const NOT_WIRED = {
  status_bar: false,
  session_commands: false,
  command: false,
  program: false,
  terminal: false,
};

/** What the core answers on a machine agy-bar never was on. */
export function noAgyBar(): MigrationPlan {
  return {
    found: false,
    applied: false,
    record: '',
    undoable: '',
    accounts: [],
    group: '',
    proxy: null,
    title_off: false,
    switch_over: false,
    custom_agy: false,
    agy_bar: NOT_WIRED,
    notes: [],
    blocked: '',
  };
}

/** What agy-bar leaves behind: four accounts, one of them with its login in the keychain. */
export function sampleMigration(overrides: Partial<MigrationPlan> = {}): MigrationPlan {
  return {
    ...noAgyBar(),
    found: true,
    accounts: [
      {
        name: 'alice',
        action: 'add',
        email: 'alice@gmail.com',
        alias: 'alice',
        weight: 60,
        group: '默认',
        note: '',
      },
      {
        name: 'lab',
        action: 'add',
        email: 'carol@example.com',
        alias: 'lab',
        weight: 0,
        group: '',
        note: '只在你手动选它时使用',
      },
      {
        name: 'work',
        action: 'pending',
        email: '',
        alias: 'work',
        weight: 90,
        group: '默认',
        note: '登录保存在钥匙串里，迁移时才会读取',
      },
      {
        name: 'ghost',
        action: 'skip',
        email: '',
        alias: '',
        weight: 0,
        group: '',
        note: '没有导入：这个账号没有保存登录',
      },
    ],
    group: '默认',
    proxy: { mode: 'manual', url: 'http://127.0.0.1:7890', bypass: ['.corp.example'] },
    switch_over: true,
    agy_bar: {
      status_bar: true,
      session_commands: true,
      command: true,
      program: true,
      terminal: true,
    },
    notes: [
      KEYCHAIN_NOTE,
      '已经打开的终端窗口请关掉重开，新的 agy 命令才会生效',
      'agy-bar 的账号库、设置和历史记录都原样保留，没有删除',
    ],
    ...overrides,
  };
}

type Supported = Extract<TerminalStatus, { supported: true }>;

/** A move reads the logins a preview leaves in the keychain, so the plan it reports has them. */
const afterReading = (plan: MigrationPlan): MigrationPlan => ({
  ...plan,
  accounts: plan.accounts.map((item) =>
    item.action === 'pending' ? { ...item, action: 'add', email: KEYCHAIN_LOGIN, note: '' } : item,
  ),
  notes: plan.notes.filter((note) => note !== KEYCHAIN_NOTE),
});

/** Every command but the ones something else occupies, which no change ever touches. */
function setAll(status: Supported, state: LinkState): Record<string, LinkState> {
  return Object.fromEntries(
    Object.entries(status.commands).map(([name, was]) => [name, was === 'blocked' ? was : state]),
  );
}

const installed = (status: Supported): TerminalStatus => ({
  ...status,
  commands: setAll(status, 'linked'),
  agy:
    status.agy === 'custom' || status.agy === 'custom-auto' ? status.agy : 'wrapped',
});

const removed = (status: Supported): TerminalStatus => ({
  ...status,
  commands: setAll(status, 'missing'),
  agy: status.agy === 'wrapped' ? 'plain' : status.agy,
});

/** The simulated machine's terminal, display switches, compaction threshold and agy-bar. */
export function createMockSetup(
  options: MockOptions,
  answer: Answer,
): {
  bridge: MockSetup;
  controls: Pick<MockControls, 'terminal' | 'display' | 'compaction' | 'migrations'>;
} {
  let terminal = options.terminal ?? bareTerminal();
  let display: DisplaySettings = options.display ?? { hud: true, title: true };
  let compaction: CompactionMode = options.compaction ?? 'recommended';
  let machine: MigrationPlan = options.agyBar ?? noAgyBar();
  let undoable = '';
  let before: { terminal: TerminalStatus; machine: MigrationPlan; imported: number } | null = null;
  const migrations: boolean[] = [];

  const planFor = (accountsOnly: boolean): MigrationPlan => ({
    ...machine,
    switch_over: machine.switch_over && !accountsOnly,
    undoable,
  });

  const change = async (next: (status: Supported) => TerminalStatus): Promise<TerminalStatus> => {
    if (!terminal.supported) throw new Error(UNSUPPORTED);
    terminal = next(terminal);
    return answer(terminal);
  };

  const carryOut = (accountsOnly: boolean): MigrationPlan => {
    const plan = planFor(accountsOnly);
    if (!machine.found) return plan;
    if (machine.blocked !== '') throw new Error(machine.blocked);
    if (nothingToDo(plan)) return { ...plan, applied: true };
    migrations.push(accountsOnly);
    before = { terminal, machine, imported: tally(plan).incoming };
    undoable = RECORD;
    machine = {
      ...machine,
      accounts: machine.accounts.map((item) =>
        item.action === 'add' || item.action === 'pending'
          ? { ...item, action: 'exists', note: '' }
          : item,
      ),
      ...(accountsOnly ? {} : { switch_over: false, agy_bar: NOT_WIRED }),
    };
    if (plan.switch_over && terminal.supported) terminal = installed(terminal);
    return { ...afterReading(plan), applied: true, record: RECORD, undoable };
  };

  return {
    controls: {
      terminal: () => terminal,
      display: () => display,
      compaction: () => compaction,
      migrations: () => [...migrations],
    },
    bridge: {
      terminalStatus: () => answer(terminal),
      terminalInstall: () => change(installed),
      terminalUninstall: () => change(removed),
      displaySettings: () => answer(display),
      setDisplay: (item, enabled) => {
        display = { ...display, [item]: enabled };
        return answer(enabled);
      },
      compactionSettings: () => answer(compaction),
      setCompaction: (mode) => {
        compaction = mode;
        return answer(mode);
      },
      migrationPreview: (accountsOnly) => answer(planFor(accountsOnly)),
      migrationApply: async (accountsOnly) => answer(carryOut(accountsOnly)),
      migrationRollback: async () => {
        if (before === null) throw new Error(NOTHING_TO_UNDO);
        const { imported } = before;
        ({ terminal, machine } = before);
        before = null;
        undoable = '';
        return answer({ restored: 9, kept: [], logins_removed: imported, logins_kept: 0 });
      },
    },
  };
}
