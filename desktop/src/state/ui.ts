/**
 * [INPUT]
 * - domain/updateCheck::ReleaseUpdate (POS: 更新检查)
 * - state/prefs::CHAT_FONT_SIZE_DEFAULT, clampChatFontSize, loadChatFontSize, loadUiAppearance,
 *   saveChatFontSize, saveUiAppearance, UiAppearance (POS: 本地偏好)
 * [OUTPUT]
 * - useUi / errorMessage / Dialog / Toast / Boot / SessionPreset / UpdateState
 * [POS] 界面状态。对话框栈、提示条、默认代理、界面外观与字号、原生拖拽提示和启动状态。
 */

import { create } from 'zustand';
import type { ReleaseUpdate } from '../domain/updateCheck';
import {
  CHAT_FONT_SIZE_DEFAULT,
  clampChatFontSize,
  loadChatFontSize,
  loadUiAppearance,
  saveChatFontSize,
  saveUiAppearance,
  type UiAppearance,
} from './prefs';

export interface SessionPreset {
  cwd?: string;
  account?: string;
  model?: string;
  proxy?: string;
  tab?: 'new' | 'history';
  resume?: { conversationId: string; replaces: string; unlockModel?: boolean };
}

export type Dialog =
  | { kind: 'new-session'; preset?: SessionPreset }
  | { kind: 'accounts' }
  | { kind: 'add-account' }
  | { kind: 'about' }
  | { kind: 'close-session'; id: string }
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
  hookProblem: boolean;
  updateState: UpdateState | null;
  dismissedUpdateVersion: string | null;
  home: string;
  defaultProxy: string;
  appearance: UiAppearance;
  chatFontSize: number;
  fileDragOver: boolean;
  setBoot: (boot: Boot) => void;
  open: (dialog: Dialog) => void;
  close: () => void;
  notify: (message: string, tone?: ToastTone) => void;
  dismiss: (id: number) => void;
  setHookProblem: (problem: boolean) => void;
  setUpdateState: (updateState: UpdateState | null) => void;
  dismissUpdate: () => void;
  setHome: (home: string) => void;
  setDefaultProxy: (proxy: string) => void;
  cycleAppearance: () => void;
  stepChatFontSize: (delta: number) => void;
  resetChatFontSize: () => void;
  setFileDragOver: (over: boolean) => void;
}

const APPEARANCE_ORDER: readonly UiAppearance[] = ['auto', 'dark', 'light'];

export const useUi = create<UiState>()((set) => ({
  boot: { phase: 'loading' },
  dialogs: [],
  toasts: [],
  hookProblem: false,
  updateState: null,
  dismissedUpdateVersion: null,
  home: '',
  defaultProxy: '',
  appearance: loadUiAppearance(),
  chatFontSize: loadChatFontSize(),
  fileDragOver: false,
  setBoot: (boot) => { set({ boot }); },
  open: (dialog) => { set((state) => ({ dialogs: [...state.dialogs, dialog] })); },
  close: () => { set((state) => ({ dialogs: state.dialogs.slice(0, -1) })); },
  notify: (message, tone = 'info') => {
    const id = nextToast++;
    set((state) => ({ toasts: [...state.toasts, { id, message, tone }] }));
    setTimeout(() => {
      set((state) => ({ toasts: state.toasts.filter((toast) => toast.id !== id) }));
    }, TOAST_MS);
  },
  dismiss: (id) => { set((state) => ({ toasts: state.toasts.filter((toast) => toast.id !== id) })); },
  setHookProblem: (hookProblem) => { set({ hookProblem }); },
  setUpdateState: (updateState) => { set({ updateState }); },
  dismissUpdate: () => { set((state) => ({
      dismissedUpdateVersion: state.updateState?.update.version ?? state.dismissedUpdateVersion,
      updateState: null,
    })); },
  setHome: (home) => { set({ home }); },
  setDefaultProxy: (defaultProxy) => { set({ defaultProxy }); },
  cycleAppearance: () => { set((state) => {
      const idx = APPEARANCE_ORDER.indexOf(state.appearance);
      const next = APPEARANCE_ORDER[(idx + 1) % APPEARANCE_ORDER.length] ?? 'auto';
      saveUiAppearance(next);
      return { appearance: next };
    }); },
  stepChatFontSize: (delta) => { set((state) => {
      const next = clampChatFontSize(state.chatFontSize + delta);
      saveChatFontSize(next);
      return { chatFontSize: next };
    }); },
  resetChatFontSize: () => {
    saveChatFontSize(CHAT_FONT_SIZE_DEFAULT);
    set({ chatFontSize: CHAT_FONT_SIZE_DEFAULT });
  },
  setFileDragOver: (fileDragOver) => { set({ fileDragOver }); },
}));

export function errorMessage(error: unknown): string {
  return error instanceof Error && error.message !== '' ? error.message : '操作没有成功，请再试一次';
}
