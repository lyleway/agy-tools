/**
 * Moving from agy-bar as the window reads it: what the core says a migration would do (or did),
 * and what is worth telling the user about it.
 *
 * [INPUT] 无项目内依赖
 * [OUTPUT]
 * - AccountAction / MigrationAccount / MigrationProxy / MigrationPlan / MigrationUndone:
 *   核心回报的迁移计划与撤销结果
 * - worthOffering: 是否值得主动提示用户迁移
 * - tally / nothingToDo / canStart: 账号分类计数、没有可做的事、能否开始迁移
 * - accountDetails / settingsLines / takeoverLines / removalLines: 把账号、沿用的设置、agy管家 接手的
 *   与拿掉的东西说成给人看的话
 * [POS] 从 agy-bar 迁移。核心给出计划（账号、沿用的设置、接手与拿掉的东西、要请用户注意的话），这里把
 *       它读成界面要用的判断与措辞；不含任何登录凭据。
 */

/** `add`: comes over. `exists`: agy管家 has it. `skip`: cannot come over (the note says why). */
export type AccountAction = 'add' | 'exists' | 'skip' | 'pending';

export interface MigrationAccount {
  /** What agy-bar calls it: its alias, else the address as it shows it. */
  name: string;
  action: AccountAction;
  email: string;
  alias: string;
  /** 0 when it is the default weight (nothing to carry). */
  weight: number;
  group: string;
  /** What is worth saying about this account, already worded for the user. */
  note: string;
}

export interface MigrationProxy {
  mode: 'auto' | 'manual' | 'off';
  /** Without any user name and password. */
  url: string;
  bypass: string[];
}

export interface MigrationPlan {
  found: boolean;
  applied: boolean;
  /** The record this run made; empty when it changed nothing. */
  record: string;
  /** The migration that can be undone now, whenever it was made. */
  undoable: string;
  accounts: MigrationAccount[];
  group: string;
  proxy: MigrationProxy | null;
  title_off: boolean;
  /** Whether agy管家 takes agy-bar's place (false for an accounts-only move). */
  switch_over: boolean;
  /** The user has an `agy` command of their own that does not run agy-auto; it is left alone. */
  custom_agy: boolean;
  agy_bar: {
    status_bar: boolean;
    session_commands: boolean;
    command: boolean;
    program: boolean;
    terminal: boolean;
  };
  notes: string[];
  /** Why it cannot go on, found before anything was touched; empty when it can. */
  blocked: string;
}

export interface MigrationUndone {
  restored: number;
  /** Files changed since the migration, which were left as they are. */
  kept: string[];
  logins_removed: number;
  logins_kept: number;
}

/** The logins that wait in the keychain count as coming over: they are read when it starts. */
export function tally(plan: MigrationPlan): { incoming: number; present: number; skipped: number } {
  const count = (...actions: AccountAction[]) =>
    plan.accounts.filter((item) => actions.includes(item.action)).length;
  return { incoming: count('add', 'pending'), present: count('exists'), skipped: count('skip') };
}

/** Nothing would change: every account is here already and agy-bar is not wired in. */
export function nothingToDo(plan: MigrationPlan): boolean {
  return !plan.switch_over && tally(plan).incoming === 0;
}

export function canStart(plan: MigrationPlan): boolean {
  return plan.found && plan.blocked === '' && !nothingToDo(plan);
}

/** Worth bringing up unasked: agy-bar is still in the way, or its accounts are not all here. */
export function worthOffering(plan: MigrationPlan): boolean {
  return plan.found && !nothingToDo(plan);
}

/** What is carried along with an account, in a line: its address, alias, weight and group. */
export function accountDetails(account: MigrationAccount): string {
  return [
    account.email,
    account.alias !== '' && account.alias !== account.name ? `别名 ${account.alias}` : '',
    account.weight > 0 ? `权重 ${String(account.weight)}` : '',
    account.group !== '' ? `分组 ${account.group}` : '',
  ]
    .filter((part) => part !== '')
    .join(' · ');
}

const PROXY_WORDS: Record<MigrationProxy['mode'], string> = {
  auto: '自动识别本机的代理',
  manual: '手动',
  off: '不使用',
};

/** The settings that come over with the accounts. */
export function settingsLines(plan: MigrationPlan): string[] {
  const lines: string[] = [];
  if (plan.proxy !== null) {
    const { mode, url, bypass } = plan.proxy;
    const direct = bypass.length > 0 ? `，这些地址直连：${bypass.join('、')}` : '';
    lines.push(`代理：${mode === 'manual' ? `${PROXY_WORDS.manual}，${url}` : PROXY_WORDS[mode]}${direct}`);
  }
  if (plan.title_off) lines.push('终端标题：关闭');
  if (plan.group !== '') {
    lines.push(`轮换分组：${plan.group}（额度用完时在这个分组里自动换号）`);
  }
  return lines;
}

/** What agy管家 does in agy-bar's place; empty when agy-bar stays. */
export function takeoverLines(plan: MigrationPlan): string[] {
  if (!plan.switch_over) return [];
  return [
    '终端里的 agy 命令，改为经过 agy管家（新打开的终端里生效）',
    '会话里的 /swap、/doctor、/stats 命令，以及状态栏信息和终端标题，由 agy管家 提供',
  ];
}

/** What is taken out of agy-bar's wiring; its accounts, settings and history stay. */
export function removalLines(plan: MigrationPlan): string[] {
  if (!plan.switch_over) return [];
  const found = plan.agy_bar;
  const lines: string[] = [];
  if (found.status_bar) lines.push('状态栏与标题设置（还原成你原来的）');
  if (found.session_commands) lines.push('会话命令 /swap、/stats 及它们的技能');
  if (found.command) lines.push('agy-bar 命令');
  if (found.terminal) lines.push('终端配置里的 agy 函数');
  if (found.program) lines.push('agy-bar 的程序文件');
  return lines;
}
