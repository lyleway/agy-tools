/**
 * [INPUT]
 * - bridge::Bridge, getBridge (POS: 后端桥入口)
 * - domain/format::folderName, localPart (POS: 文案格式化)
 * - domain/rotation::autoGroup (POS: 轮换分组)
 * - domain/session::automaticTitle, conversationOf, currentAccount, displayStateOf, isMidTurn,
 *   isRotating, isWorking, needsUser, normalizeSessionName, phaseOf, sessionTitle (POS: 会话状态语义)
 * - domain/types::Session, SessionStatus (POS: 领域类型)
 * - state/prefs::loadSavedSessions, loadTerminalAppearance, loadTerminalFontSize, loadTerminalGpu,
 *   saveSavedSessions (POS: 本地偏好)
 * - state/ui::useUi (POS: 界面状态)
 * - terminal/geometry::estimateGrid (POS: 终端尺寸估算)
 * - terminal/managed::disposeTerminal, ManagedTerminal, registerTerminal, TerminalIo (POS: 托管终端)
 * - terminal/theme::resolveTerminalTheme, systemPrefersDark (POS: 终端外观)
 * [OUTPUT]
 * - useSessions: 会话状态仓库
 * - isAlive: 会话是否仍在运行
 * - StartOptions: 启动会话的参数
 * [POS] 会话状态。会话列表与当前会话：启动、重命名、切换、关闭与真正删除，应用后端汇报的状态与
 *       结束，记录每个会话的最近活跃时间并随保存的会话跨重启保留，为每个会话保留一个终端，并把终端的
 *       OSC 52 剪贴板读写与 OSC 9 通知接到后端。
 */

import { create } from 'zustand';
import { getBridge } from '../bridge';
import type { Bridge } from '../bridge';
import { folderName, localPart } from '../domain/format';
import { autoGroup } from '../domain/rotation';
import {
  automaticTitle,
  conversationOf,
  currentAccount,
  displayStateOf,
  isMidTurn,
  isRotating,
  isWorking,
  lastActiveAtOf,
  needsUser,
  normalizeSessionName,
  phaseOf,
  sessionTitle,
} from '../domain/session';
import type { Session, SessionStatus } from '../domain/types';
import { estimateGrid } from '../terminal/geometry';
import { disposeTerminal, ManagedTerminal, registerTerminal } from '../terminal/managed';
import type { TerminalIo } from '../terminal/managed';
import { resolveTerminalTheme, systemPrefersDark } from '../terminal/theme';
import {
  loadSavedSessions,
  loadTerminalAppearance,
  loadTerminalFontSize,
  loadTerminalGpu,
  saveSavedSessions,
} from './prefs';
import type { SavedSession } from './prefs';
import { errorMessage, useUi } from './ui';

export interface StartOptions {
  account: string;
  model: string;
  cwd: string;
  /** Conversation to reopen; empty or absent for a new one. */
  resume?: string;
  /** Optional proxy URL for this session. */
  proxy?: string;
  /** A name the user gave the session in the app; absent to follow its conversation title. */
  customTitle?: string;
}

interface SessionsState {
  sessions: Session[];
  activeId: string | null;
  start: (options: StartOptions) => Promise<string>;
  activate: (id: string) => void;
  cycle: (step: 1 | -1) => void;
  /** Gives a session a custom name; an empty one returns it to its automatic title. */
  rename: (id: string, name: string) => void;
  /** Ends the session if it is still running and removes it. */
  close: (id: string) => void;
  /** Stops the session if needed, deletes its local conversation data, then removes it. */
  delete: (id: string) => Promise<boolean>;
  dismissConnectionProblem: (id: string) => void;
  applyStatus: (id: string, status: SessionStatus) => void;
  applyExit: (id: string, code: number | null) => void;
  restoreSaved: () => Promise<void>;
  /** Updates restored sessions with the model their conversation last actually ran on. */
  refreshModels: (lookup: (conversationId: string) => Promise<string>) => Promise<void>;
}

export const isAlive = (session: Session): boolean => session.exitCode === undefined;

interface Early {
  status?: SessionStatus;
  exit?: { code: number | null };
}

/** Events can beat the call that creates the session; they wait here for it. */
const early = new Map<string, Early>();
/** Sessions the user has closed: their last events are dropped. */
const closed = new Set<string>();
/** User input refreshes a session's activity time at most this often, so typing stays cheap. */
const INPUT_ACTIVITY_STEP_MS = 10_000;

const persistSessions = (sessions: readonly Session[]): void => {
  const saved: SavedSession[] = [];
  for (const session of sessions) {
    const conversationId = conversationOf(session);
    if (conversationId === '') continue;
    const lastActiveAt = lastActiveAtOf(session);
    saved.push({
      id: session.id,
      title: automaticTitle(session),
      ...(session.customTitle ? { customTitle: session.customTitle } : {}),
      cwd: session.cwd,
      account: session.account,
      model: session.model,
      ...(session.proxy ? { proxy: session.proxy } : {}),
      conversationId,
      lastAccount: currentAccount(session),
      ...(lastActiveAt > 0 ? { lastActiveAt } : {}),
    });
  }
  saveSavedSessions(saved);
};

export const useSessions = create<SessionsState>()((set, get) => {
  const patch = (id: string, change: (session: Session) => Session) => {
    set((state) => ({
      sessions: state.sessions.map((session) => (session.id === id ? change(session) : session)),
    }));
  };
  const known = (id: string) => get().sessions.some((session) => session.id === id);
  const lastTouched = new Map<string, number>();
  /** Records user input as activity, at most once per `INPUT_ACTIVITY_STEP_MS` for each session. */
  const touch = (id: string): void => {
    const now = Date.now();
    const session = get().sessions.find((item) => item.id === id);
    if (!session || now <= (session.lastActiveAt ?? 0)) return;
    const previous = lastTouched.get(id) ?? 0;
    if (now - previous < INPUT_ACTIVITY_STEP_MS) return;
    lastTouched.set(id, now);
    patch(id, (current) => ({ ...current, lastActiveAt: now }));
  };
  const terminalIo = (bridge: Bridge, sessionId: () => string): TerminalIo => ({
    send: (data) => {
      bridge.writeSession(sessionId(), data);
      touch(sessionId());
    },
    resize: (cols, rows) => {
      bridge.resizeSession(sessionId(), cols, rows);
    },
    openLink: (url) => {
      bridge.openUrl(url).catch(() => {
        useUi.getState().notify('没能打开链接', 'error');
      });
    },
    writeClipboard: (text) => {
      void bridge.clipboardWrite(text).catch(() => undefined);
    },
    readClipboard: () =>
      bridge
        .clipboardRead()
        .then((content) => (content.kind === 'text' ? content.text : ''))
        .catch(() => ''),
    notify: (message) => { useUi.getState().notify(message, 'info'); },
  });

  return {
    sessions: [],
    activeId: null,

    start: async (options) => {
      const bridge = getBridge();
      const fontSize = loadTerminalFontSize();
      const { theme } = resolveTerminalTheme(loadTerminalAppearance(), systemPrefersDark());
      const grid = estimateGrid(useUi.getState().stage, fontSize);
      // The terminal exists before the session does, so no early output is lost.
      const session = { id: '' };
      const terminal = new ManagedTerminal(grid, terminalIo(bridge, () => session.id), {
        fontSize,
        theme,
        gpu: loadTerminalGpu(),
      });
      let id: string;
      const proxy = options.proxy ?? '';
      const customTitle = normalizeSessionName(options.customTitle ?? '');
      try {
        id = await bridge.createSession(
          {
            account: options.account,
            model: options.model,
            cwd: options.cwd,
            resume: options.resume ?? '',
            proxy,
            ...grid,
          },
          (bytes) => {
            terminal.write(bytes);
          },
        );
      } catch (error) {
        terminal.dispose();
        throw error;
      }
      session.id = id;
      registerTerminal(id, terminal);

      set((state) => ({
        sessions: [
          {
            id,
            title: customTitle !== '' ? customTitle : folderName(options.cwd),
            ...(customTitle !== '' ? { customTitle } : {}),
            cwd: options.cwd,
            account: options.account,
            model: options.model,
            ...(proxy !== '' ? { proxy } : {}),
            ...(options.resume ? { resumeConversationId: options.resume } : {}),
            status: null,
            lastActiveAt: Date.now(),
          },
          ...state.sessions,
        ],
        activeId: id,
      }));
      const pending = early.get(id);
      early.delete(id);
      if (pending?.status) get().applyStatus(id, pending.status);
      if (pending?.exit) get().applyExit(id, pending.exit.code);
      return id;
    },

    activate: (id) => {
      if (!known(id)) return;
      set((state) => ({
        activeId: id,
        sessions: state.sessions.map((session) =>
          session.id === id && session.unread ? { ...session, unread: false } : session,
        ),
      }));
    },

    cycle: (step) => {
      const { sessions, activeId } = get();
      if (sessions.length < 2) return;
      const index = sessions.findIndex((session) => session.id === activeId);
      const next = sessions[(index + step + sessions.length) % sessions.length];
      if (next) get().activate(next.id);
    },

    rename: (id, name) => {
      const current = get().sessions.find((session) => session.id === id);
      if (!current) return;
      const normalized = normalizeSessionName(name);
      const customTitle = normalized === '' ? undefined : normalized;
      if (current.customTitle === customTitle) return;
      patch(id, (session) => {
        const next: Session = { ...session };
        if (customTitle === undefined) delete next.customTitle;
        else next.customTitle = customTitle;
        next.title = sessionTitle(next);
        return next;
      });
      persistSessions(get().sessions);
    },

    close: (id) => {
      const session = get().sessions.find((item) => item.id === id);
      if (!session) return;
      closed.add(id);
      if (isAlive(session)) getBridge().closeSession(id);
      disposeTerminal(id);
      lastTouched.delete(id);
      set((state) => {
        const index = state.sessions.findIndex((item) => item.id === id);
        const sessions = state.sessions.filter((item) => item.id !== id);
        const activeId =
          state.activeId === id ? (sessions[Math.min(index, sessions.length - 1)]?.id ?? null) : state.activeId;
        persistSessions(sessions);
        return { sessions, activeId };
      });
    },

    delete: async (id) => {
      const session = get().sessions.find((item) => item.id === id);
      if (!session) return true;
      const conversation = conversationOf(session);
      try {
        if (conversation !== '') {
          await getBridge().deleteSession(session.id, conversation);
        } else if (isAlive(session)) {
          getBridge().closeSession(session.id);
        }
      } catch (error) {
        useUi.getState().notify(errorMessage(error), 'error');
        return false;
      }
      get().close(id);
      useUi.getState().notify(
        conversation === '' ? '已移除会话标签' : '已删除会话及其本地记录',
        'success',
      );
      return true;
    },

    applyStatus: (id, status) => {
      if (closed.has(id)) return;
      const session = get().sessions.find((item) => item.id === id);
      if (!session) {
        early.set(id, { ...early.get(id), status });
        return;
      }
      const nextTitle = sessionTitle({ ...session, status });
      const prevPhase = phaseOf(session);
      const prevDisplay = displayStateOf(session);
      const nextDisplay = displayStateOf({ ...session, status });
      const background = id !== get().activeId;
      const continuing = isWorking(nextDisplay) || nextDisplay === 'switching';
      const needsAttention =
        background &&
        ((isMidTurn(prevDisplay) && nextDisplay === 'idle') ||
          (needsUser(nextDisplay) && nextDisplay !== prevDisplay) ||
          (prevPhase !== 'exhausted' && status.state === 'exhausted') ||
          (prevPhase !== 'failed' && status.state === 'failed'));
      const reportedModel = status.model.trim();
      const statusAt =
        status.updated_at > 0 ? Math.round(status.updated_at * 1000) : Date.now();
      patch(id, (current) => ({
        ...current,
        status,
        title: nextTitle,
        lastActiveAt: Math.max(current.lastActiveAt ?? 0, statusAt),
        model: reportedModel !== '' ? reportedModel : current.model,
        unread: continuing ? false : current.unread || needsAttention,
        ...(status.connection_problem ? {} : { dismissedProblemAt: undefined }),
      }));
      persistSessions(get().sessions);
      const before = currentAccount(session);
      if (isRotating(session) && before !== '' && status.account !== '' && status.account !== before) {
        useUi.getState().notify(`「${nextTitle}」已自动换到 ${localPart(status.account)}`);
      }
    },

    applyExit: (id, code) => {
      if (closed.has(id)) return;
      if (!known(id)) {
        early.set(id, { ...early.get(id), exit: { code } });
        return;
      }
      const background = id !== get().activeId;
      const exitedAt = Date.now();
      patch(id, (session) => ({
        ...session,
        exitCode: code,
        lastActiveAt: Math.max(session.lastActiveAt ?? 0, exitedAt),
        unread: session.unread || background,
      }));
      persistSessions(get().sessions);
    },

    dismissConnectionProblem: (id) => {
      patch(id, (session) => ({
        ...session,
        dismissedProblemAt: session.status?.connection_problem_at ?? 0,
      }));
    },

    restoreSaved: async () => {
      if (get().sessions.length > 0) return;
      const saved = loadSavedSessions();
      const bridge = getBridge();
      let liveIds: string[];
      try {
        liveIds = await bridge.liveSessionIds();
      } catch {
        liveIds = [];
      }
      const live = new Set(liveIds);
      const restored: Session[] = [];
      const backfilled = new Map<string, number>();
      if (saved.some((item) => item.lastActiveAt === undefined)) {
        try {
          for (const recent of await bridge.conversations()) {
            if (recent.conversation_id !== '' && recent.updated_at > 0) {
              backfilled.set(recent.conversation_id, Math.round(recent.updated_at * 1000));
            }
          }
        } catch {
          // Without the conversation list, older tabs simply show no activity time.
        }
      }
      for (const item of saved) {
        const customTitle = normalizeSessionName(item.customTitle ?? '');
        const lastActive = Math.max(
          item.lastActiveAt ?? 0,
          backfilled.get(item.conversationId) ?? 0,
        );
        const ended: Session = {
          id: item.id,
          title: customTitle !== '' ? customTitle : item.title,
          ...(customTitle !== '' ? { customTitle } : {}),
          cwd: item.cwd,
          account: item.account,
          model: item.model,
          ...(item.proxy ? { proxy: item.proxy } : {}),
          resumeConversationId: item.conversationId,
          exitCode: null,
          ...(lastActive > 0 ? { lastActiveAt: lastActive } : {}),
          status: {
            mode: autoGroup(item.account) === null ? 'pinned' : 'auto',
            model: item.model,
            account: item.lastAccount,
            state: 'running',
            conversation_id: item.conversationId,
            title: item.title,
            message: '',
            updated_at: 0,
          },
        };
        if (!live.has(item.id)) {
          restored.push(ended);
          continue;
        }
        const fontSize = loadTerminalFontSize();
        const { theme } = resolveTerminalTheme(loadTerminalAppearance(), systemPrefersDark());
        const grid = estimateGrid(useUi.getState().stage, fontSize);
        const terminal = new ManagedTerminal(grid, terminalIo(bridge, () => item.id), {
          fontSize,
          theme,
          gpu: loadTerminalGpu(),
        });
        try {
          const attached = await bridge.attachSession(item.id, (bytes) => {
            terminal.write(bytes);
          });
          if (attached === null) {
            terminal.dispose();
            restored.push(ended);
            continue;
          }
          registerTerminal(item.id, terminal);
          restored.push({
            ...ended,
            exitCode: undefined,
            status: attached.status ?? ended.status,
          });
        } catch {
          terminal.dispose();
          bridge.closeSession(item.id);
          restored.push(ended);
        }
      }
      for (const id of liveIds) {
        if (!saved.some((item) => item.id === id)) bridge.closeSession(id);
      }
      if (restored.length > 0) {
        set({ sessions: restored, activeId: restored[0]?.id ?? null });
        for (const session of restored) {
          const pending = early.get(session.id);
          if (pending === undefined) continue;
          early.delete(session.id);
          if (pending.status) get().applyStatus(session.id, pending.status);
          if (pending.exit) get().applyExit(session.id, pending.exit.code);
        }
        // Keep activity times backfilled from agy's conversation list for the next launch.
        persistSessions(get().sessions);
      }
    },

    refreshModels: async (lookup) => {
      const restored = get().sessions;
      const found = await Promise.all(
        restored.map(async (session): Promise<[string, string]> => {
          const conversation = conversationOf(session);
          if (conversation === '') return [session.id, ''];
          try {
            return [session.id, (await lookup(conversation)).trim()];
          } catch {
            return [session.id, ''];
          }
        }),
      );
      let changed = false;
      for (const [id, model] of found) {
        if (model === '') continue;
        const current = get().sessions.find((session) => session.id === id);
        if (!current || current.model === model) continue;
        patch(id, (session) => ({
          ...session,
          model,
          status: session.status ? { ...session.status, model } : null,
        }));
        changed = true;
      }
      if (changed) persistSessions(get().sessions);
    },
  };
});
