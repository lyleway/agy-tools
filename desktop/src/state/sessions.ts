/**
 * [INPUT]
 * - bridge::getBridge (POS: 后端桥入口)
 * - domain/format::folderName, localPart (POS: 文案格式化)
 * - domain/rotation::autoGroup (POS: 轮换分组)
 * - domain/session::conversationOf, currentAccount, displayStateOf, isMidTurn, isRotating, isWorking,
 *   needsUser, phaseOf, sessionTitle (POS: 会话状态语义)
 * - domain/types::Session, SessionStatus (POS: 领域类型)
 * - state/prefs::loadSavedSessions, loadTerminalAppearance, loadTerminalFontSize, loadTerminalGpu,
 *   saveSavedSessions (POS: 本地偏好)
 * - state/ui::useUi (POS: 界面状态)
 * - terminal/geometry::estimateGrid (POS: 终端尺寸估算)
 * - terminal/managed::disposeTerminal, ManagedTerminal, registerTerminal (POS: 托管终端)
 * - terminal/theme::resolveTerminalTheme, systemPrefersDark (POS: 终端外观)
 * [OUTPUT]
 * - useSessions: 会话状态仓库
 * - isAlive: 会话是否仍在运行
 * - StartOptions: 启动会话的参数
 * [POS] 会话状态。会话列表与当前会话：启动、切换、关闭，应用后端汇报的状态与结束，
 *       并为每个会话保留一个终端。
 */

import { create } from 'zustand';
import { getBridge } from '../bridge';
import { folderName, localPart } from '../domain/format';
import { autoGroup } from '../domain/rotation';
import {
  conversationOf,
  currentAccount,
  displayStateOf,
  isMidTurn,
  isRotating,
  isWorking,
  needsUser,
  phaseOf,
  sessionTitle,
} from '../domain/session';
import type { Session, SessionStatus } from '../domain/types';
import { estimateGrid } from '../terminal/geometry';
import { disposeTerminal, ManagedTerminal, registerTerminal } from '../terminal/managed';
import { resolveTerminalTheme, systemPrefersDark } from '../terminal/theme';
import {
  loadSavedSessions,
  loadTerminalAppearance,
  loadTerminalFontSize,
  loadTerminalGpu,
  saveSavedSessions,
} from './prefs';
import type { SavedSession } from './prefs';
import { useUi } from './ui';

export interface StartOptions {
  account: string;
  model: string;
  cwd: string;
  /** Conversation to reopen; empty or absent for a new one. */
  resume?: string;
  /** Optional proxy URL for this session. */
  proxy?: string;
}

interface SessionsState {
  sessions: Session[];
  activeId: string | null;
  start: (options: StartOptions) => Promise<string>;
  activate: (id: string) => void;
  cycle: (step: 1 | -1) => void;
  /** Ends the session if it is still running and removes it. */
  close: (id: string) => void;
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

const persistSessions = (sessions: readonly Session[]): void => {
  const saved: SavedSession[] = [];
  for (const session of sessions) {
    const conversationId = conversationOf(session);
    if (conversationId === '') continue;
    saved.push({
      id: session.id,
      title: session.title,
      cwd: session.cwd,
      account: session.account,
      model: session.model,
      ...(session.proxy ? { proxy: session.proxy } : {}),
      conversationId,
      lastAccount: currentAccount(session),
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
      const terminal = new ManagedTerminal(
        grid,
        {
          send: (data) => {
            bridge.writeSession(session.id, data);
          },
          resize: (cols, rows) => {
            bridge.resizeSession(session.id, cols, rows);
          },
          openLink: (url) => {
            bridge.openUrl(url).catch(() => {
              useUi.getState().notify('没能打开链接', 'error');
            });
          },
        },
        { fontSize, theme, gpu: loadTerminalGpu() },
      );
      let id: string;
      const proxy = options.proxy ?? '';
      try {
        id = await bridge.createSession(
          { ...options, resume: options.resume ?? '', proxy, ...grid },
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
          ...state.sessions,
          {
            id,
            title: folderName(options.cwd),
            cwd: options.cwd,
            account: options.account,
            model: options.model,
            ...(proxy !== '' ? { proxy } : {}),
            ...(options.resume ? { resumeConversationId: options.resume } : {}),
            status: null,
          },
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

    close: (id) => {
      const session = get().sessions.find((item) => item.id === id);
      if (!session) return;
      closed.add(id);
      if (isAlive(session)) getBridge().closeSession(id);
      disposeTerminal(id);
      set((state) => {
        const index = state.sessions.findIndex((item) => item.id === id);
        const sessions = state.sessions.filter((item) => item.id !== id);
        const activeId =
          state.activeId === id ? (sessions[Math.min(index, sessions.length - 1)]?.id ?? null) : state.activeId;
        persistSessions(sessions);
        return { sessions, activeId };
      });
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
      patch(id, (current) => ({
        ...current,
        status,
        title: nextTitle,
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
      patch(id, (session) => ({
        ...session,
        exitCode: code,
        unread: session.unread || background,
      }));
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
      for (const item of saved) {
        const ended: Session = {
          id: item.id,
          title: item.title,
          cwd: item.cwd,
          account: item.account,
          model: item.model,
          ...(item.proxy ? { proxy: item.proxy } : {}),
          resumeConversationId: item.conversationId,
          exitCode: null,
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
        const terminal = new ManagedTerminal(
          grid,
          {
            send: (data) => {
              bridge.writeSession(item.id, data);
            },
            resize: (cols, rows) => {
              bridge.resizeSession(item.id, cols, rows);
            },
            openLink: (url) => {
              bridge.openUrl(url).catch(() => {
                useUi.getState().notify('没能打开链接', 'error');
              });
            },
          },
          { fontSize, theme, gpu: loadTerminalGpu() },
        );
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
