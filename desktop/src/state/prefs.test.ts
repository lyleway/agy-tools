import { beforeEach, describe, expect, it } from 'vitest';
import {
  QUOTA_WIDTH_DEFAULT,
  QUOTA_WIDTH_MAX,
  QUOTA_WIDTH_MIN,
  SIDEBAR_WIDTH_DEFAULT,
  SIDEBAR_WIDTH_MAX,
  SIDEBAR_WIDTH_MIN,
  SIDE_RAIL_WIDTH,
  WORKBENCH_MIN_WIDTH,
  fitColumns,
  fitQuotaWidth,
  fitSidebarWidth,
  forgetLegacyProxy,
  loadAccountSort,
  loadLaunch,
  loadPendingResume,
  loadQuotaCollapsed,
  loadQuotaWidth,
  loadSavedSessions,
  loadSidebarCollapsed,
  loadSidebarWidth,
  loadTerminalGpu,
  rememberRecentProxy,
  saveAccountSort,
  saveLaunch,
  savePendingResume,
  saveQuotaCollapsed,
  saveQuotaWidth,
  saveSavedSessions,
  saveSidebarCollapsed,
  saveSidebarWidth,
  saveTerminalGpu,
  takeLegacyProxy,
  takePendingResume,
} from './prefs';
import type { SavedSession } from './prefs';

const saved = (id: string, account: string): SavedSession => ({
  id,
  title: `会话 ${id}`,
  cwd: '/Users/me/demo',
  account,
  model: 'claude-sonnet-4-6',
  proxy: 'http://127.0.0.1:7890',
  conversationId: `conv-${id}`,
  lastAccount: 'alice@gmail.com',
});

/** Stores `value` the way the app stores everything: as JSON under its own prefix. */
const store = (key: string, value: unknown) => {
  localStorage.setItem(`agy.${key}`, JSON.stringify(value));
};

const stored = (key: string): unknown => JSON.parse(localStorage.getItem(`agy.${key}`) ?? 'null');

beforeEach(() => {
  localStorage.clear();
});

describe('the launch choice an older version stored as rotating in the whole pool', () => {
  it('is read as rotating in the group that pool became', () => {
    store('account', 'auto');

    expect(loadLaunch().account).toBe('auto:默认');
  });

  it('leaves an account, a group and no choice at all as they are', () => {
    expect(loadLaunch().account).toBe('');

    store('account', 'bob.work@gmail.com');
    expect(loadLaunch().account).toBe('bob.work@gmail.com');

    store('account', 'auto:Pro');
    expect(loadLaunch().account).toBe('auto:Pro');
  });

  it('is stored in the new spelling by the next save', () => {
    store('account', 'auto');

    saveLaunch({ cwd: '/Users/me', model: '', account: loadLaunch().account });

    expect(stored('account')).toBe('auto:默认');
  });
});

describe('the sessions an older version saved as rotating in the whole pool', () => {
  it('are read as rotating in the group that pool became, with everything else as saved', () => {
    store('sessions', [saved('s1', 'auto')]);

    expect(loadSavedSessions()).toEqual([saved('s1', 'auto:默认')]);
  });

  it('keep the accounts and groups of the others, and their order', () => {
    store('sessions', [
      saved('s1', 'bob.work@gmail.com'),
      saved('s2', 'auto'),
      saved('s3', 'auto:Pro'),
    ]);

    expect(loadSavedSessions().map((session) => session.account)).toEqual([
      'bob.work@gmail.com',
      'auto:默认',
      'auto:Pro',
    ]);
  });

  it('are stored in the new spelling by the next save', () => {
    store('sessions', [saved('s1', 'auto'), saved('s2', 'carol@gmail.com')]);

    saveSavedSessions(loadSavedSessions());

    expect(stored('sessions')).toEqual([saved('s1', 'auto:默认'), saved('s2', 'carol@gmail.com')]);
  });

  it('are still dropped altogether when the list is damaged', () => {
    store('sessions', [saved('s1', 'auto'), { id: 's2' }]);

    expect(loadSavedSessions()).toEqual([]);
  });

  it('keep every saved tab, including more than a dozen, in order', () => {
    const sessions = Array.from({ length: 16 }, (_, index) => saved(`s${String(index)}`, 'auto:Pro'));

    saveSavedSessions(sessions);

    expect(stored('sessions')).toEqual(sessions);
    expect(loadSavedSessions()).toEqual(sessions);
  });

  it('keep a custom session name, trimming it and dropping a blank one', () => {
    store('sessions', [
      { ...saved('s1', 'auto:Pro'), customTitle: '  登录排查  ' },
      { ...saved('s2', 'auto:Pro'), customTitle: '   ' },
    ]);

    expect(loadSavedSessions()).toEqual([
      { ...saved('s1', 'auto:Pro'), customTitle: '登录排查' },
      saved('s2', 'auto:Pro'),
    ]);
  });

  it('drop the list when a saved custom name is not text', () => {
    store('sessions', [{ ...saved('s1', 'auto:Pro'), customTitle: 3 }]);

    expect(loadSavedSessions()).toEqual([]);
  });

  it('keep when each tab was last active and drop tabs with an invalid time', () => {
    const timed = { ...saved('s1', 'auto:Pro'), lastActiveAt: 1_700_000_000_000 };
    saveSavedSessions([timed]);
    expect(loadSavedSessions()).toEqual([timed]);

    store('sessions', [{ ...saved('s1', 'auto:Pro'), lastActiveAt: 'yesterday' }]);
    expect(loadSavedSessions()).toEqual([]);

    store('sessions', [{ ...saved('s1', 'auto:Pro'), lastActiveAt: -1 }]);
    expect(loadSavedSessions()).toEqual([]);
  });
});

describe('the sessions chosen to continue at the next launch', () => {
  it('keeps the chosen ids unique and in order', () => {
    savePendingResume(['s1', '', 's2', 's1']);

    expect(loadPendingResume()).toEqual(['s1', 's2']);
    expect(stored('pendingResume')).toEqual(['s1', 's2']);
  });

  it('is taken only once', () => {
    savePendingResume(['s1']);

    expect(takePendingResume()).toEqual(['s1']);
    expect(loadPendingResume()).toEqual([]);
    expect(localStorage.getItem('agy.pendingResume')).toBeNull();
  });

  it('falls back to nothing and clears a damaged choice', () => {
    store('pendingResume', ['s1', 3]);

    expect(takePendingResume()).toEqual([]);
    expect(localStorage.getItem('agy.pendingResume')).toBeNull();
  });

  it('forgets the key when nothing is chosen', () => {
    savePendingResume(['s1']);
    savePendingResume([]);

    expect(loadPendingResume()).toEqual([]);
    expect(localStorage.getItem('agy.pendingResume')).toBeNull();
  });
});

describe('the proxies that were used lately', () => {
  it('are listed newest first, each once, and only a few of them', () => {
    ['http://a:1', 'http://b:2', 'http://c:3', 'http://d:4', 'http://e:5', 'http://c:3'].forEach(
      rememberRecentProxy,
    );

    expect(loadLaunch().recentProxies).toEqual(['http://c:3', 'http://e:5', 'http://d:4', 'http://b:2']);
  });

  it('take in the proxy a session started with, and nothing when it had none', () => {
    const launch = { cwd: '/Users/me', model: '', account: '' };

    saveLaunch({ ...launch, proxy: 'http://127.0.0.1:7890' });
    saveLaunch(launch);
    saveLaunch({ ...launch, proxy: '' });

    expect(loadLaunch().recentProxies).toEqual(['http://127.0.0.1:7890']);
  });
});

describe('the proxy an earlier version kept only in this app', () => {
  it('is read as it was kept, and forgotten together with the copy the launch choice held', () => {
    store('defaultProxy', 'http://127.0.0.1:7890');
    store('proxy', 'http://127.0.0.1:7890');

    expect(takeLegacyProxy()).toBe('http://127.0.0.1:7890');
    forgetLegacyProxy();

    expect(takeLegacyProxy()).toBe('');
    expect(localStorage.getItem('agy.proxy')).toBeNull();
  });

  it('is nothing where none was kept', () => {
    expect(takeLegacyProxy()).toBe('');
  });
});

describe('how account lists are ordered', () => {
  it('starts with quota-first order and remembers weekly reset sorting', () => {
    expect(loadAccountSort()).toBe('quota');

    saveAccountSort('weekly');

    expect(loadAccountSort()).toBe('weekly');
    expect(stored('accountSort')).toBe('weekly');
  });

  it('falls back to quota-first order when what was stored is not a known order', () => {
    store('accountSort', 'alphabetical');

    expect(loadAccountSort()).toBe('quota');
  });
});

describe('the workspace column layout', () => {
  it('starts with both side columns open at their default widths', () => {
    expect(loadSidebarWidth()).toBe(SIDEBAR_WIDTH_DEFAULT);
    expect(loadQuotaWidth()).toBe(QUOTA_WIDTH_DEFAULT);
    expect(loadSidebarCollapsed()).toBe(false);
    expect(loadQuotaCollapsed()).toBe(false);
  });

  it('remembers each side column width within its bounds', () => {
    saveSidebarWidth(330);
    saveQuotaWidth(320);

    expect(loadSidebarWidth()).toBe(330);
    expect(loadQuotaWidth()).toBe(320);
    expect(stored('sidebarWidth')).toBe(330);
    expect(stored('quotaWidth')).toBe(320);

    saveSidebarWidth(SIDEBAR_WIDTH_MAX + 50);
    saveSidebarWidth(SIDEBAR_WIDTH_MIN - 50);
    expect(loadSidebarWidth()).toBe(SIDEBAR_WIDTH_MIN);
    saveQuotaWidth(QUOTA_WIDTH_MAX + 50);
    expect(loadQuotaWidth()).toBe(QUOTA_WIDTH_MAX);
    saveQuotaWidth(QUOTA_WIDTH_MIN - 50);
    expect(loadQuotaWidth()).toBe(QUOTA_WIDTH_MIN);
  });

  it('remembers hiding each side column independently', () => {
    saveSidebarCollapsed(true);
    expect(loadSidebarCollapsed()).toBe(true);
    expect(loadQuotaCollapsed()).toBe(false);

    saveQuotaCollapsed(true);
    saveSidebarCollapsed(false);
    expect(loadSidebarCollapsed()).toBe(false);
    expect(loadQuotaCollapsed()).toBe(true);
  });

  it('falls back to the open defaults when stored layout values are damaged', () => {
    store('sidebarWidth', 'wide');
    store('quotaWidth', null);
    store('sidebarCollapsed', 'yes');
    store('quotaCollapsed', 1);

    expect(loadSidebarWidth()).toBe(SIDEBAR_WIDTH_DEFAULT);
    expect(loadQuotaWidth()).toBe(QUOTA_WIDTH_DEFAULT);
    expect(loadSidebarCollapsed()).toBe(false);
    expect(loadQuotaCollapsed()).toBe(false);
  });

  it('keeps the workbench minimum when a side column is dragged wider', () => {
    const windowWidth = 1240;

    expect(fitSidebarWidth(windowWidth, 500, 280, false)).toBe(420);
    expect(fitSidebarWidth(windowWidth, 500, 280, true)).toBe(SIDEBAR_WIDTH_MAX);
    expect(fitSidebarWidth(windowWidth, 100, 280, false)).toBe(SIDEBAR_WIDTH_MIN);
    expect(fitQuotaWidth(windowWidth, 500, 260, false)).toBe(QUOTA_WIDTH_MAX);
    expect(fitQuotaWidth(windowWidth, 500, 260, true)).toBe(QUOTA_WIDTH_MAX);
    expect(fitQuotaWidth(windowWidth, 100, 260, false)).toBe(QUOTA_WIDTH_MIN);
    expect(fitQuotaWidth(1080, 500, 260, false)).toBe(280);
    expect(fitSidebarWidth(1080, 500, 280, false)).toBe(260);
  });

  it('fits the stored widths into the window without losing the workbench minimum', () => {
    expect(fitColumns(1240, 260, 280, false, false)).toEqual({ left: 260, right: 280 });
    expect(fitColumns(1080, 440, 420, false, false)).toEqual({
      left: SIDEBAR_WIDTH_MIN,
      right: 1080 - WORKBENCH_MIN_WIDTH - SIDEBAR_WIDTH_MIN,
    });
    expect(fitColumns(1080, 440, 420, true, false)).toEqual({ left: SIDE_RAIL_WIDTH, right: 420 });
    expect(fitColumns(1080, 440, 420, false, true)).toEqual({ left: 440, right: SIDE_RAIL_WIDTH });
    expect(fitColumns(1240, 440, 420, true, true)).toEqual({
      left: SIDE_RAIL_WIDTH,
      right: SIDE_RAIL_WIDTH,
    });
  });
});

describe('whether the GPU may draw the terminals', () => {
  it('is allowed until it is turned off', () => {
    expect(loadTerminalGpu()).toBe(true);

    saveTerminalGpu(false);
    expect(loadTerminalGpu()).toBe(false);

    saveTerminalGpu(true);
    expect(loadTerminalGpu()).toBe(true);
  });

  it('is allowed when what was stored is not a yes or a no', () => {
    store('terminalGpu', 'off');

    expect(loadTerminalGpu()).toBe(true);
  });
});
