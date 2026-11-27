/**
 * [INPUT]
 * - bridge::getBridge (POS: 后端桥入口)
 * - domain/acp (POS: ACP 事件与控制指令)
 * - domain/acpEvents::reduceAcpEvent (POS: ACP 事件规约器)
 * - domain/format::folderName (POS: 文案格式化)
 * - domain/session::currentAccount (POS: 会话状态语义)
 * - domain/types::AUTO, Session (POS: 领域类型)
 * - state/prefs::loadSavedSessions, saveSavedSessions (POS: 本地偏好)
 * - state/ui::errorMessage, useUi (POS: 界面状态)
 * [OUTPUT]
 * - useSessions / isAlive / StartOptions
 * [POS] 会话状态仓库。驱动纯 ACP 多标签对话、多模态提示提交、工具权限/表单交互、实时切换账号与持久化恢复。
 */

import { create } from 'zustand';
import { getBridge } from '../bridge';
import type { AcpEvent, Attachment, ComposerDraft, WorkspaceFileItem } from '../domain/acp';
import { reduceAcpEvent } from '../domain/acpEvents';
import { folderName } from '../domain/format';
import { currentAccount } from '../domain/session';
import { AUTO, type Session } from '../domain/types';
import { loadSavedSessions, saveSavedSessions, type SavedSession } from './prefs';
import { errorMessage, useUi } from './ui';

export interface StartOptions {
  account: string;
  model: string;
  mode?: string;
  thought_level?: string;
  cwd: string;
  load_id?: string;
  resume_id?: string;
  proxy?: string;
}

interface SessionsState {
  sessions: Session[];
  activeId: string | null;
  workspaceFiles: Record<string, WorkspaceFileItem[]>;
  start: (options: StartOptions) => Promise<string>;
  activate: (id: string) => void;
  cycle: (step: 1 | -1) => void;
  close: (id: string) => void;
  dismissConnectionProblem: (id: string) => void;
  applyAcpEvent: (id: string, event: AcpEvent) => void;
  sendPrompt: (id: string, text: string, attachments?: Attachment[]) => Promise<void>;
  cancelTurn: (id: string) => void;
  setConfig: (id: string, configId: 'model' | 'thought_level' | 'mode', value: string) => void;
  switchAccount: (id: string, account: string) => void;
  setAutoRotation: (id: string, auto: boolean) => void;
  replyPermission: (
    id: string,
    requestId: string | number,
    outcome: 'selected' | 'cancelled',
    optionId?: string,
  ) => void;
  replyElicitation: (
    id: string,
    requestId: string | number,
    action: 'accept' | 'decline' | 'cancel',
    content?: Record<string, string | number | boolean | string[]>,
  ) => void;
  requestFiles: (id: string, query: string) => void;
  updateDraft: (id: string, draft: ComposerDraft) => void;
  restoreSaved: () => void;
}

export const isAlive = (session: Session): boolean => session.exitCode === undefined;

const earlyEvents = new Map<string, AcpEvent[]>();
const latestFileRequests = new Map<string, string>();
const closed = new Set<string>();
let seq = 1;

function newSessionShell(id: string, options: StartOptions): Session {
  return {
    id,
    title: folderName(options.cwd),
    cwd: options.cwd,
    account: options.account,
    model: options.model,
    thoughtLevel: options.thought_level ?? '',
    permissionMode: options.mode ?? 'default',
    availableModels: [],
    thoughtLevels: [],
    availableModes: [],
    slashCommands: [],
    ...(options.proxy ? { proxy: options.proxy } : {}),
    status: null,
    ready: false,
    replaying: false,
    timeline: [],
    pendingPermissions: [],
    pendingElicitations: [],
    draft: { text: '', attachments: [] },
  };
}

const persistSessions = (sessions: readonly Session[]): void => {
  const saved: SavedSession[] = [];
  for (const session of sessions) {
    const conversationId = session.status?.conversation_id ?? '';
    if (conversationId === '') continue;
    saved.push({
      id: session.id,
      title: session.title,
      cwd: session.cwd,
      account: session.account,
      model: session.status?.model || session.model,
      ...(session.thoughtLevel ? { thoughtLevel: session.thoughtLevel } : {}),
      ...(session.permissionMode ? { permissionMode: session.permissionMode } : {}),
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

  return {
    sessions: [],
    activeId: null,
    workspaceFiles: {},

    start: async (options) => {
      const bridge = getBridge();
      const buffer: AcpEvent[] = [];
      let sessionId = '';
      const id = await bridge.createSession({ ...options, proxy: options.proxy ?? '' }, (event) => {
        if (!sessionId) buffer.push(event);
        else get().applyAcpEvent(sessionId, event);
      });
      sessionId = id;
      set((state) => ({
        sessions: [...state.sessions, newSessionShell(id, options)],
        activeId: id,
      }));
      const queued = [...buffer, ...(earlyEvents.get(id) ?? [])];
      earlyEvents.delete(id);
      for (const ev of queued) {
        get().applyAcpEvent(id, ev);
      }
      return id;
    },

    activate: (id) => {
      if (!get().sessions.some((s) => s.id === id)) return;
      set((state) => ({
        activeId: id,
        sessions: state.sessions.map((s) => (s.id === id && s.unread ? { ...s, unread: false } : s)),
      }));
    },

    cycle: (step) => {
      const { sessions, activeId } = get();
      if (sessions.length < 2) return;
      const idx = sessions.findIndex((s) => s.id === activeId);
      const next = sessions[(idx + step + sessions.length) % sessions.length];
      if (next) get().activate(next.id);
    },

    close: (id) => {
      const session = get().sessions.find((s) => s.id === id);
      if (!session) return;
      closed.add(id);
      latestFileRequests.delete(id);
      if (isAlive(session)) getBridge().closeSession(id);
      set((state) => {
        const index = state.sessions.findIndex((s) => s.id === id);
        const sessions = state.sessions.filter((s) => s.id !== id);
        const activeId =
          state.activeId === id
            ? (sessions[Math.min(index, sessions.length - 1)]?.id ?? null)
            : state.activeId;
        persistSessions(sessions);
        const files = Object.fromEntries(
          Object.entries(state.workspaceFiles).filter(([key]) => key !== id),
        );
        return { sessions, activeId, workspaceFiles: files };
      });
    },

    dismissConnectionProblem: (id) => {
      patch(id, (s) => ({ ...s, dismissedProblemAt: s.status?.connection_problem_at ?? 0 }));
    },

    applyAcpEvent: (id, event) => {
      if (closed.has(id)) return;
      const current = get().sessions.find((s) => s.id === id);
      if (!current) {
        earlyEvents.set(id, [...(earlyEvents.get(id) ?? []), event]);
        return;
      }
      if (event.event === 'workspace_files') {
        const latestReqId = latestFileRequests.get(id);
        if (latestReqId && event.request_id && event.request_id !== latestReqId) return;
        set((state) => ({ workspaceFiles: { ...state.workspaceFiles, [id]: event.files } }));
        return;
      }
      const unfocused = typeof document !== 'undefined' && !document.hasFocus();
      const result = reduceAcpEvent(current, event, id !== get().activeId, unfocused);
      patch(id, () => result.session);
      if (result.persist) persistSessions(get().sessions);
      if (result.toast) useUi.getState().notify(result.toast);
      if (result.desktopNotification) {
        getBridge().notifyDesktop(result.desktopNotification.title, result.desktopNotification.body);
      }
    },

    sendPrompt: async (id, text, attachments = []) => {
      const session = get().sessions.find((s) => s.id === id);
      if (!session || !isAlive(session)) return;
      if (!text.trim() && attachments.length === 0) return;

      const turnId = `t-${String(seq++)}`;
      patch(id, (s) => ({
        ...s,
        draft: { text: '', attachments: [] },
        timeline: [
          ...s.timeline,
          { kind: 'user', id: `u-${turnId}`, turnId, text, attachments },
        ],
      }));
      try {
        await getBridge().sendAcpCommand(id, {
          cmd: 'prompt',
          turn_id: turnId,
          text,
          attachments: attachments.map((att) =>
            att.kind === 'image'
              ? {
                  kind: 'image',
                  name: att.name,
                  mime_type: att.mimeType,
                  ...(att.dataBase64 ? { data_base64: att.dataBase64 } : {}),
                  ...(att.path ? { path: att.path } : {}),
                }
              : { kind: 'file', name: att.name, path: att.path },
          ),
        });
      } catch (error) {
        useUi.getState().notify(errorMessage(error), 'error');
      }
    },

    cancelTurn: (id) => {
      void getBridge().sendAcpCommand(id, { cmd: 'cancel' }).catch(() => undefined);
    },

    setConfig: (id, configId, value) => {
      void getBridge()
        .sendAcpCommand(id, { cmd: 'set_config', config_id: configId, value })
        .catch((e: unknown) => {
          useUi.getState().notify(errorMessage(e), 'error');
        });
    },

    switchAccount: (id, account) => {
      void getBridge()
        .sendAcpCommand(id, { cmd: 'switch_account', account })
        .catch((e: unknown) => {
          useUi.getState().notify(errorMessage(e), 'error');
        });
    },

    setAutoRotation: (id, auto) => {
      void getBridge()
        .sendAcpCommand(id, { cmd: 'set_mode', mode: auto ? 'auto' : 'pinned' })
        .catch(() => undefined);
    },

    replyPermission: (id, requestId, outcome, optionId) => {
      patch(id, (s) => ({
        ...s,
        pendingPermissions: s.pendingPermissions.filter((p) => p.requestId !== requestId),
      }));
      void getBridge()
        .sendAcpCommand(id, {
          cmd: 'permission_reply',
          request_id: requestId,
          outcome,
          ...(optionId ? { option_id: optionId } : {}),
        })
        .catch((e: unknown) => { useUi.getState().notify(errorMessage(e), 'error'); });
    },

    replyElicitation: (id, requestId, action, content) => {
      patch(id, (s) => ({
        ...s,
        pendingElicitations: s.pendingElicitations.filter((p) => p.requestId !== requestId),
      }));
      void getBridge()
        .sendAcpCommand(id, {
          cmd: 'elicitation_reply',
          request_id: requestId,
          action,
          ...(content ? { content } : {}),
        })
        .catch((e: unknown) => { useUi.getState().notify(errorMessage(e), 'error'); });
    },

    requestFiles: (id, query) => {
      const reqId = `f-${String(seq++)}`;
      latestFileRequests.set(id, reqId);
      void getBridge()
        .sendAcpCommand(id, { cmd: 'list_files', request_id: reqId, query, limit: 40 })
        .catch(() => undefined);
    },

    updateDraft: (id, draft) => {
      patch(id, (s) => ({ ...s, draft }));
    },

    restoreSaved: () => {
      if (get().sessions.length > 0) return;
      const saved = loadSavedSessions();
      if (saved.length === 0) return;
      const restored: Session[] = saved.map((item) => ({
        ...newSessionShell(item.id, { account: item.account, model: item.model, cwd: item.cwd }),
        title: item.title,
        thoughtLevel: item.thoughtLevel ?? '',
        permissionMode: item.permissionMode ?? 'default',
        ...(item.proxy ? { proxy: item.proxy } : {}),
        exitCode: null,
        status: {
          mode: item.account === AUTO ? 'auto' : 'pinned',
          model: item.model,
          thought_level: item.thoughtLevel,
          permission_mode: item.permissionMode,
          account: item.lastAccount,
          state: 'running',
          conversation_id: item.conversationId,
          title: item.title,
          message: '',
          updated_at: 0,
        },
      }));
      set({ sessions: restored, activeId: restored[0]?.id ?? null });
    },
  };
});
