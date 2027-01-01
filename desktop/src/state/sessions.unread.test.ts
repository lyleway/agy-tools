import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { SessionActivity } from '../domain/types';
import { installBridge, resetApp } from '../test/harness';
import { statusOn } from '../test/sessionStatus';
import { useSessions } from './sessions';
import type { StartOptions } from './sessions';

vi.mock('../terminal/managed', () => import('../test/fakeTerminal'));

const AUTO_OPTIONS: StartOptions = { account: 'auto:Pro', model: '', cwd: '/Users/me/projects/demo' };

const sessions = () => useSessions.getState().sessions;
const session = (id: string) => sessions().find((item) => item.id === id);

beforeEach(() => {
  vi.useFakeTimers();
  resetApp();
});

afterEach(() => {
  vi.useRealTimers();
});

describe('the unread mark of a background session', () => {
  it('marks a background session unread when it finishes a turn or exits, and clears on focus', async () => {
    installBridge();
    const first = await useSessions.getState().start(AUTO_OPTIONS);
    const second = await useSessions.getState().start(AUTO_OPTIONS);
    expect(useSessions.getState().activeId).toBe(second);

    useSessions.getState().applyStatus(first, { ...statusOn('alice@gmail.com'), activity: 'working' });
    expect(session(first)?.unread).toBeFalsy();

    useSessions.getState().applyStatus(first, { ...statusOn('alice@gmail.com'), activity: 'idle' });
    expect(session(first)?.unread).toBe(true);

    // Resuming execution in background (e.g. after a sub-command) clears the stale unread dot.
    useSessions.getState().applyStatus(first, { ...statusOn('alice@gmail.com'), activity: 'working' });
    expect(session(first)?.unread).toBe(false);

    // Truly finishing again restores the unread dot until the user focuses it.
    useSessions.getState().applyStatus(first, { ...statusOn('alice@gmail.com'), activity: 'idle' });
    expect(session(first)?.unread).toBe(true);

    useSessions.getState().activate(first);
    expect(session(first)?.unread).toBe(false);

    useSessions.getState().activate(second);
    useSessions.getState().applyExit(first, 0);
    expect(session(first)?.unread).toBe(true);
  });

  it('marks a background session unread as soon as it waits for the user or fails', async () => {
    installBridge();
    const first = await useSessions.getState().start(AUTO_OPTIONS);
    const second = await useSessions.getState().start(AUTO_OPTIONS);
    const report = (activity: SessionActivity) => {
      useSessions.getState().applyStatus(first, { ...statusOn('alice@gmail.com'), activity });
    };

    for (const waiting of ['confirm', 'input', 'review', 'error'] as const) {
      report('working');
      expect(session(first)?.unread).toBe(false);
      report(waiting);
      expect(session(first)?.unread, waiting).toBe(true);
      useSessions.getState().activate(first);
      useSessions.getState().activate(second);
      expect(session(first)?.unread).toBe(false);
    }
  });

  it('keeps a session that stopped working to wait for the user marked, until it works again', async () => {
    installBridge();
    const first = await useSessions.getState().start(AUTO_OPTIONS);
    await useSessions.getState().start(AUTO_OPTIONS);
    const report = (activity: SessionActivity) => {
      useSessions.getState().applyStatus(first, { ...statusOn('alice@gmail.com'), activity });
    };

    report('subagent');
    report('confirm');
    expect(session(first)?.unread).toBe(true);
    report('input'); // another thing to answer: still marked, whatever the user did in between
    expect(session(first)?.unread).toBe(true);
    report('working');
    expect(session(first)?.unread).toBe(false);
    report('idle'); // the turn is over: that is news too
    expect(session(first)?.unread).toBe(true);
  });

  it('does not mark the session in front, which the user sees anyway', async () => {
    installBridge();
    const id = await useSessions.getState().start(AUTO_OPTIONS);
    useSessions.getState().applyStatus(id, { ...statusOn('alice@gmail.com'), activity: 'confirm' });
    expect(session(id)?.unread).toBeFalsy();
  });

  it('does not take a session that is only starting, or idle again from an error, for news', async () => {
    installBridge();
    const first = await useSessions.getState().start(AUTO_OPTIONS);
    const second = await useSessions.getState().start(AUTO_OPTIONS);
    const report = (activity: SessionActivity) => {
      useSessions.getState().applyStatus(first, { ...statusOn('alice@gmail.com'), activity });
    };

    report('starting');
    report('idle');
    expect(session(first)?.unread).toBeFalsy();
    report('error');
    useSessions.getState().activate(first);
    useSessions.getState().activate(second);
    report('idle');
    expect(session(first)?.unread).toBe(false);
  });
});
