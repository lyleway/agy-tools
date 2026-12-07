import { beforeEach, describe, expect, it } from 'vitest';
import { loadLaunch, loadSavedSessions, saveLaunch, saveSavedSessions } from './prefs';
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
});
