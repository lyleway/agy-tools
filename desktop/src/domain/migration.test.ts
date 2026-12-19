import { describe, expect, it } from 'vitest';
import {
  accountDetails,
  canStart,
  nothingToDo,
  removalLines,
  settingsLines,
  takeoverLines,
  tally,
  worthOffering,
} from './migration';
import type { MigrationAccount, MigrationPlan } from './migration';

const WIRED = {
  status_bar: true,
  session_commands: true,
  command: true,
  program: true,
  terminal: true,
};

function member(action: MigrationAccount['action'], overrides: Partial<MigrationAccount> = {}): MigrationAccount {
  return {
    name: 'alice',
    action,
    email: 'alice@gmail.com',
    alias: '',
    weight: 0,
    group: '',
    note: '',
    ...overrides,
  };
}

function plan(overrides: Partial<MigrationPlan> = {}): MigrationPlan {
  return {
    found: true,
    applied: false,
    record: '',
    undoable: '',
    accounts: [member('add')],
    group: '',
    proxy: null,
    title_off: false,
    switch_over: true,
    custom_agy: false,
    agy_bar: WIRED,
    notes: [],
    blocked: '',
    ...overrides,
  };
}

describe('counting the accounts', () => {
  it('counts a login waiting in the keychain as one that comes over', () => {
    const counts = tally(
      plan({
        accounts: [member('add'), member('pending'), member('exists'), member('skip'), member('skip')],
      }),
    );

    expect(counts).toEqual({ incoming: 2, present: 1, skipped: 2 });
  });
});

describe('whether there is anything to move', () => {
  it('is something while agy-bar is wired in, even if every account is here already', () => {
    const wired = plan({ accounts: [member('exists')] });

    expect(nothingToDo(wired)).toBe(false);
    expect(worthOffering(wired)).toBe(true);
    expect(canStart(wired)).toBe(true);
  });

  it('is something while an account is still to come over, even with agy-bar taken out', () => {
    const left = plan({ switch_over: false, accounts: [member('exists'), member('pending')] });

    expect(worthOffering(left)).toBe(true);
    expect(canStart(left)).toBe(true);
  });

  it('is nothing once the accounts are here and agy-bar is out', () => {
    const done = plan({ switch_over: false, accounts: [member('exists'), member('skip')] });

    expect(nothingToDo(done)).toBe(true);
    expect(worthOffering(done)).toBe(false);
    expect(canStart(done)).toBe(false);
  });

  it('is nothing where agy-bar was never', () => {
    const none = plan({ found: false, accounts: [], switch_over: false });

    expect(worthOffering(none)).toBe(false);
    expect(canStart(none)).toBe(false);
  });

  it('is offered but not started while something stands in the way', () => {
    const stuck = plan({ blocked: 'agy 的钩子文件有问题' });

    expect(worthOffering(stuck)).toBe(true);
    expect(canStart(stuck)).toBe(false);
  });
});

describe('what is said about an account', () => {
  it('lists its address, the alias that differs from its name, the weight and the group', () => {
    const line = accountDetails(member('add', { alias: 'work', weight: 60, group: '默认' }));

    expect(line).toBe('alice@gmail.com · 别名 work · 权重 60 · 分组 默认');
  });

  it('leaves out what there is nothing to carry', () => {
    expect(accountDetails(member('add', { alias: 'alice' }))).toBe('alice@gmail.com');
    expect(accountDetails(member('pending', { email: '', weight: 0 }))).toBe('');
  });
});

describe('the settings that come over', () => {
  it('say how the proxy is, with its address and the places that go direct', () => {
    const manual = plan({
      proxy: { mode: 'manual', url: 'http://127.0.0.1:7890', bypass: ['.corp', 'localhost'] },
    });

    expect(settingsLines(manual)).toEqual(['代理：手动，http://127.0.0.1:7890，这些地址直连：.corp、localhost']);
    expect(settingsLines(plan({ proxy: { mode: 'auto', url: '', bypass: [] } }))).toEqual([
      '代理：自动识别本机的代理',
    ]);
    expect(settingsLines(plan({ proxy: { mode: 'off', url: '', bypass: [] } }))).toEqual(['代理：不使用']);
  });

  it('name a switched-off title and the rotation group', () => {
    expect(settingsLines(plan({ title_off: true, group: '默认' }))).toEqual([
      '终端标题：关闭',
      '轮换分组：默认（额度用完时在这个分组里自动换号）',
    ]);
  });

  it('are none when there is nothing to carry', () => {
    expect(settingsLines(plan())).toEqual([]);
  });
});

describe('what agy管家 takes over and what goes', () => {
  it('names what is taken out of agy-bar’s wiring, each only where it is there', () => {
    expect(removalLines(plan())).toEqual([
      '状态栏与标题设置（还原成你原来的）',
      '会话命令 /swap、/stats 及它们的技能',
      'agy-bar 命令',
      '终端配置里的 agy 函数',
      'agy-bar 的程序文件',
    ]);
    expect(
      removalLines(plan({ agy_bar: { ...WIRED, status_bar: false, command: false, program: false } })),
    ).toEqual(['会话命令 /swap、/stats 及它们的技能', '终端配置里的 agy 函数']);
  });

  it('says nothing of either when agy-bar stays', () => {
    const staying = plan({ switch_over: false });

    expect(takeoverLines(staying)).toEqual([]);
    expect(removalLines(staying)).toEqual([]);
  });

  it('says what agy管家 provides in its place', () => {
    expect(takeoverLines(plan())).toHaveLength(2);
  });
});
