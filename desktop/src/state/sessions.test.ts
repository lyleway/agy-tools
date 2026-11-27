import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { AcpEvent } from '../domain/acp';
import { installBridge, resetApp } from '../test/harness';
import { useSessions, type StartOptions } from './sessions';
import { useUi } from './ui';
import { connect } from './wiring';

const AUTO_OPTIONS: StartOptions = { account: 'auto', model: '', cwd: '/Users/me/projects/demo' };
const PINNED_OPTIONS: StartOptions = { ...AUTO_OPTIONS, account: 'bob.work@gmail.com' };

const sessions = () => useSessions.getState().sessions;
const toasts = () => useUi.getState().toasts.map((toast) => toast.message);

const statusEvent = (account: string, extra: Partial<Extract<AcpEvent, { event: 'status' }>> = {}): AcpEvent => ({
  event: 'status',
  state: 'running',
  mode: 'auto',
  account,
  model: '',
  thought_level: '',
  permission_mode: 'default',
  session_id: 'c1',
  message: '',
  connection_problem: null,
  ...extra,
});

beforeEach(() => {
  vi.useFakeTimers();
  resetApp();
});

afterEach(() => {
  vi.useRealTimers();
});

describe('start and ACP messaging', () => {
  it('adds the session, makes it active, receives ready capabilities, and completes turns', async () => {
    const bridge = installBridge();
    const stop = connect(bridge);

    const id = await useSessions.getState().start(AUTO_OPTIONS);
    expect(sessions()).toMatchObject([{ id, title: 'demo', account: 'auto', status: null, ready: false }]);
    expect(useSessions.getState().activeId).toBe(id);

    await vi.advanceTimersByTimeAsync(300);
    const live = sessions()[0];
    expect(live?.ready).toBe(true);
    expect(live?.status).toMatchObject({ state: 'running', mode: 'auto' });
    expect(live?.availableModels.length).toBeGreaterThan(0);

    await useSessions.getState().sendPrompt(id, '实现用户认证', [
      {
        id: 'a1',
        kind: 'image',
        name: 'shot.png',
        mimeType: 'image/png',
        dataBase64: 'AAA',
        previewUrl: 'data:image/png;base64,AAA',
      },
    ]);
    expect(sessions()[0]?.timeline.at(-1)).toMatchObject({ kind: 'user', text: '实现用户认证' });
    expect(sessions()[0]?.activeTurnId).toBeTruthy();

    await vi.advanceTimersByTimeAsync(200);
    const finished = sessions()[0];
    expect(finished?.activeTurnId).toBeUndefined();
    expect(finished?.title).toBe('实现用户认证');
    expect(finished?.timeline.some((item) => item.kind === 'tool_call')).toBe(true);
    expect(finished?.timeline.some((item) => item.kind === 'assistant')).toBe(true);
    expect(finished?.contextUsage).toEqual({ used: 2450, size: 200000 });
    stop();
  });

  it('buffers ACP events arriving before start resolves', async () => {
    const bridge = installBridge({ delay: 50 });
    const stop = connect(bridge);

    const starting = useSessions.getState().start(AUTO_OPTIONS);
    await vi.advanceTimersByTimeAsync(60);
    await starting;

    expect(sessions()[0]?.status?.state).toBe('starting');
    stop();
  });

  it('leaves nothing behind when the backend rejects', async () => {
    installBridge();

    await expect(useSessions.getState().start({ ...AUTO_OPTIONS, cwd: '/missing' })).rejects.toThrow(
      '找不到工作目录',
    );
    expect(sessions()).toEqual([]);
  });

  it('routes permission and elicitation interactive cards', async () => {
    const bridge = installBridge();
    const id = await useSessions.getState().start(AUTO_OPTIONS);
    await vi.advanceTimersByTimeAsync(300);

    await useSessions.getState().sendPrompt(id, '/perm');
    expect(sessions()[0]?.pendingPermissions).toHaveLength(1);
    const reqId = sessions()[0]?.pendingPermissions[0]?.requestId;
    expect(reqId).toBeTruthy();
    if (reqId !== undefined) {
      useSessions.getState().replyPermission(id, reqId, 'selected', 'allow-once');
    }
    expect(sessions()[0]?.pendingPermissions).toEqual([]);
    expect(bridge.controls.sentCommands.get(id)?.at(-1)).toMatchObject({
      cmd: 'permission_reply',
      outcome: 'selected',
      option_id: 'allow-once',
    });

    await useSessions.getState().sendPrompt(id, '/ask');
    expect(sessions()[0]?.pendingElicitations).toHaveLength(1);
    const elicId = sessions()[0]?.pendingElicitations[0]?.requestId;
    if (elicId !== undefined) {
      useSessions.getState().replyElicitation(id, elicId, 'accept', { env: 'staging' });
    }
    expect(sessions()[0]?.pendingElicitations).toEqual([]);
    expect(bridge.controls.sentCommands.get(id)?.at(-1)).toMatchObject({
      cmd: 'elicitation_reply',
      action: 'accept',
      content: { env: 'staging' },
    });
  });
});

describe('close, activate, and cycle', () => {
  it('closes a running session cleanly and skips closeSession when already exited', async () => {
    const bridge = installBridge();
    const stop = connect(bridge);
    const first = await useSessions.getState().start(AUTO_OPTIONS);
    const second = await useSessions.getState().start(AUTO_OPTIONS);

    useSessions.getState().close(first);
    expect(bridge.controls.closed).toEqual([first]);
    expect(useSessions.getState().activeId).toBe(second);

    await bridge.sendAcpCommand(second, { cmd: 'prompt', turn_id: 'tx', text: '/exit', attachments: [] });
    expect(sessions()[0]?.exitCode).toBe(0);
    useSessions.getState().close(second);
    expect(bridge.controls.closed).toEqual([first]);
    expect(sessions()).toEqual([]);
    stop();
  });

  it('cycles across sessions and ignores unknown session ids', async () => {
    installBridge();
    const first = await useSessions.getState().start(AUTO_OPTIONS);
    const second = await useSessions.getState().start(AUTO_OPTIONS);

    useSessions.getState().activate('missing');
    expect(useSessions.getState().activeId).toBe(second);

    useSessions.getState().cycle(1);
    expect(useSessions.getState().activeId).toBe(first);
    useSessions.getState().cycle(-1);
    expect(useSessions.getState().activeId).toBe(second);
  });
});

describe('account rotation, unread state, persistence, and connection problems', () => {
  it('notifies only when an auto-rotating session changes account and updates title', async () => {
    installBridge();
    const id = await useSessions.getState().start(AUTO_OPTIONS);

    useSessions.getState().applyAcpEvent(id, statusEvent('alice@gmail.com'));
    useSessions.getState().applyAcpEvent(id, statusEvent('alice@gmail.com'));
    expect(toasts()).toEqual([]);

    useSessions.getState().applyAcpEvent(id, statusEvent('bob.work@gmail.com'));
    expect(toasts()).toEqual(['「demo」已自动换到 bob.work']);

    useSessions.getState().applyAcpEvent(id, { event: 'update', update: { sessionUpdate: 'session_info_update', title: '排查登录问题' } });
    expect(sessions()[0]?.title).toBe('排查登录问题');

    const pinned = await useSessions.getState().start(PINNED_OPTIONS);
    useSessions.getState().applyAcpEvent(pinned, statusEvent('bob.work@gmail.com', { mode: 'pinned' }));
    useSessions.getState().applyAcpEvent(pinned, statusEvent('alice@gmail.com', { mode: 'pinned' }));
    expect(toasts()).toHaveLength(1);
  });

  it('marks background sessions unread on turn completion or exit and notifies desktop', async () => {
    const bridge = installBridge();
    const desktopSpy = vi.spyOn(bridge, 'notifyDesktop');
    const first = await useSessions.getState().start(AUTO_OPTIONS);
    const second = await useSessions.getState().start(AUTO_OPTIONS);
    expect(useSessions.getState().activeId).toBe(second);

    useSessions.getState().applyAcpEvent(first, { event: 'turn_start', session_id: 'c1', turn_id: 't1', auto_continued: false });
    expect(sessions()[0]?.unread).toBeFalsy();

    useSessions.getState().applyAcpEvent(first, { event: 'turn_done', session_id: 'c1', turn_id: 't1', stop_reason: 'end_turn', suppress_quota_chunks: 0 });
    expect(sessions()[0]?.unread).toBe(true);
    expect(desktopSpy).toHaveBeenCalledTimes(1);

    useSessions.getState().activate(first);
    expect(sessions()[0]?.unread).toBe(false);

    useSessions.getState().activate(second);
    useSessions.getState().applyAcpEvent(first, { event: 'exit', code: 0 });
    expect(sessions()[0]?.unread).toBe(true);
  });

  it('persists sessions with conversation ids and restores them as ended on relaunch', async () => {
    installBridge();
    const id = await useSessions.getState().start({ ...AUTO_OPTIONS, proxy: 'http://127.0.0.1:7890' });
    await useSessions.getState().start(PINNED_OPTIONS);
    useSessions.getState().applyAcpEvent(id, statusEvent('alice@gmail.com'));
    useSessions.getState().applyAcpEvent(id, {
      event: 'update',
      update: { sessionUpdate: 'session_info_update', title: '重构认证' },
    });

    useSessions.setState(useSessions.getInitialState(), true);
    useSessions.getState().restoreSaved();

    expect(sessions()).toHaveLength(1);
    expect(sessions()[0]).toMatchObject({
      id,
      title: '重构认证',
      proxy: 'http://127.0.0.1:7890',
      exitCode: null,
      status: { conversation_id: 'c1', account: 'alice@gmail.com' },
    });
    expect(useSessions.getState().activeId).toBe(id);

    useSessions.getState().close(id);
    useSessions.setState(useSessions.getInitialState(), true);
    useSessions.getState().restoreSaved();
    expect(sessions()).toEqual([]);
  });

  it('tracks structured backend connection_problem and per-incident dismissal', async () => {
    installBridge();
    const id = await useSessions.getState().start(AUTO_OPTIONS);

    useSessions.getState().applyAcpEvent(id, {
      event: 'update',
      update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: 'UNAUTHENTICATED 401 log text' } },
    });
    expect(sessions()[0]?.status?.connection_problem).toBeUndefined();

    useSessions.getState().applyAcpEvent(id, statusEvent('alice@gmail.com', { connection_problem: 'auth' }));
    const problemAt = sessions()[0]?.status?.connection_problem_at;
    expect(sessions()[0]?.status?.connection_problem).toBe('auth');
    expect(problemAt).toBeDefined();
    useSessions.getState().dismissConnectionProblem(id);
    expect(sessions()[0]?.dismissedProblemAt).toBe(problemAt);

    useSessions.getState().applyAcpEvent(id, statusEvent('alice@gmail.com'));
    expect(sessions()[0]?.dismissedProblemAt).toBeUndefined();
  });

  it('clears stale pending permissions/elicitations on turn end, switch, or exit and ignores outdated file results', async () => {
    const bridge = installBridge();
    const id = await useSessions.getState().start(AUTO_OPTIONS);
    await vi.advanceTimersByTimeAsync(300);

    await useSessions.getState().sendPrompt(id, '/perm');
    expect(sessions()[0]?.pendingPermissions).toHaveLength(1);
    useSessions.getState().applyAcpEvent(id, {
      event: 'turn_done',
      session_id: 'c1',
      turn_id: 't1',
      stop_reason: 'cancelled',
      suppress_quota_chunks: 0,
    });
    expect(sessions()[0]?.pendingPermissions).toEqual([]);

    await useSessions.getState().sendPrompt(id, '/ask');
    expect(sessions()[0]?.pendingElicitations).toHaveLength(1);
    useSessions.getState().applyAcpEvent(id, statusEvent('alice@gmail.com', { state: 'switching' }));
    expect(sessions()[0]?.pendingElicitations).toEqual([]);

    await useSessions.getState().sendPrompt(id, '/perm');
    expect(sessions()[0]?.pendingPermissions).toHaveLength(1);
    useSessions.getState().applyAcpEvent(id, { event: 'exit', code: 0 });
    expect(sessions()[0]?.pendingPermissions).toEqual([]);

    useSessions.getState().requestFiles(id, 'app');
    const latestCmd = bridge.controls.sentCommands.get(id)?.at(-1);
    const latestReqId =
      latestCmd?.cmd === 'list_files' ? latestCmd.request_id : '';
    useSessions.getState().applyAcpEvent(id, {
      event: 'workspace_files',
      request_id: 'stale-old-req',
      query: 'old',
      files: [{ path: 'stale.ts', name: 'stale.ts', ext: 'ts', is_dir: false }],
    });
    expect(useSessions.getState().workspaceFiles[id] ?? []).not.toContainEqual(
      expect.objectContaining({ path: 'stale.ts' }),
    );
    useSessions.getState().applyAcpEvent(id, {
      event: 'workspace_files',
      request_id: latestReqId,
      query: 'app',
      files: [{ path: 'src/App.tsx', name: 'App.tsx', ext: 'tsx', is_dir: false }],
    });
    expect(useSessions.getState().workspaceFiles[id]).toEqual([
      { path: 'src/App.tsx', name: 'App.tsx', ext: 'tsx', is_dir: false },
    ]);
  });
});
