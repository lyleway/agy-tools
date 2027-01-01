/**
 * [INPUT]
 * - domain/updateCheck::ReleaseUpdate (POS: 更新检查的数据与节奏)
 * - terminal/geometry::Box (POS: 终端尺寸估算)
 * [OUTPUT]
 * - useUi: 界面状态仓库
 * - errorMessage: 异常转成用户可读的句子
 * - Dialog / Toast / ToastTone / Boot / SessionPreset / UpdateState: 界面状态类型
 * [POS] 界面状态。对话框栈、提示条、启动状态与舞台尺寸。
 */

import { create } from 'zustand';
import type { AccountSort } from '../domain/quota';
import type { ReleaseUpdate } from '../domain/updateCheck';
import type { Box } from '../terminal/geometry';
import { loadAccountSort, saveAccountSort } from './prefs';

export interface SessionPreset {
  cwd?: string;
  account?: string;
  model?: string;
  proxy?: string;
  /** Conversation to reopen, and the session it replaces. */
  resume?: { conversationId: string; replaces: string; unlockModel?: boolean };
}

export type Dialog =
  | { kind: 'new-session'; preset?: SessionPreset }
  | { kind: 'swap-account'; sessionId: string }
  | { kind: 'accounts'; focus?: string }
  | { kind: 'add-account' }
  | { kind: 'terminal' }
  | { kind: 'usage' }
  | { kind: 'migration' }
  | { kind: 'about' }
  | { kind: 'close-session'; id: string }
  | { kind: 'delete-session'; id: string }
  | { kind: 'switch-app'; email: string }
  | { kind: 'quit' }
  | { kind: 'apply-update' };

export type UpdateState =
  | { kind: 'available'; update: ReleaseUpdate }
  | { kind: 'downloading'; update: ReleaseUpdate }
  | { kind: 'ready'; update: ReleaseUpdate }
  | { kind: 'restarting'; update: ReleaseUpdate }
  | { kind: 'error'; update: ReleaseUpdate; message: string };

export type ToastTone = 'info' | 'success' | 'error';

export interface Toast {
  id: number;
  message: string;
  tone: ToastTone;
}

export type Boot =
  | { phase: 'loading' }
  | { phase: 'ready' }
  | { phase: 'blocked'; title: string; detail: string };

const TOAST_MS = 4500;
let nextToast = 1;

interface UiState {
  boot: Boot;
  dialogs: Dialog[];
  toasts: Toast[];
  /** Size of the area terminals occupy, for choosing a session's first size. */
  stage: Box | null;
  hookProblem: boolean;
  updateState: UpdateState | null;
  dismissedUpdateVersion: string | null;
  home: string;
  /** How account lists are ordered, kept across runs. */
  accountSort: AccountSort;
  setBoot: (boot: Boot) => void;
  open: (dialog: Dialog) => void;
  /** Closes the top dialog. */
  close: () => void;
  notify: (message: string, tone?: ToastTone) => void;
  dismiss: (id: number) => void;
  setStage: (stage: Box) => void;
  setHookProblem: (problem: boolean) => void;
  setUpdateState: (updateState: UpdateState | null) => void;
  dismissUpdate: () => void;
  setHome: (home: string) => void;
  setAccountSort: (sort: AccountSort) => void;
}

export const useUi = create<UiState>()((set) => ({
  boot: { phase: 'loading' },
  dialogs: [],
  toasts: [],
  stage: null,
  hookProblem: false,
  updateState: null,
  dismissedUpdateVersion: null,
  home: '',
  accountSort: loadAccountSort(),
  setBoot: (boot) => {
    set({ boot });
  },
  open: (dialog) => {
    set((state) => ({ dialogs: [...state.dialogs, dialog] }));
  },
  close: () => {
    set((state) => ({ dialogs: state.dialogs.slice(0, -1) }));
  },
  notify: (message, tone = 'info') => {
    const id = nextToast++;
    set((state) => ({ toasts: [...state.toasts, { id, message, tone }] }));
    setTimeout(() => {
      set((state) => ({ toasts: state.toasts.filter((toast) => toast.id !== id) }));
    }, TOAST_MS);
  },
  dismiss: (id) => {
    set((state) => ({ toasts: state.toasts.filter((toast) => toast.id !== id) }));
  },
  setStage: (stage) => {
    set({ stage });
  },
  setHookProblem: (hookProblem) => {
    set({ hookProblem });
  },
  setUpdateState: (updateState) => {
    set({ updateState });
  },
  dismissUpdate: () => {
    set((state) => ({
      dismissedUpdateVersion: state.updateState?.update.version ?? state.dismissedUpdateVersion,
      updateState: null,
    }));
  },
  setHome: (home) => {
    set({ home });
  },
  setAccountSort: (accountSort) => {
    saveAccountSort(accountSort);
    set({ accountSort });
  },
}));

export function errorMessage(error: unknown): string {
  return error instanceof Error && error.message !== '' ? error.message : '操作没有成功，请再试一次';
}
