/**
 * [INPUT]
 * - bridge/mock (POS: 模拟后端桥)
 * - bridge/tauri (POS: Tauri 后端桥)
 * - bridge/types::AddAccountEvent, AppAutoEvent, AppSwitchStatus, Bridge, MenuAction, RefreshEvent, Unsubscribe (POS: 后端桥接口)
 * [OUTPUT]
 * - loadBridge / getBridge / setBridge: 取得、读取、替换当前后端桥
 * - Bridge / AddAccountEvent / AppAutoEvent / AppSwitchStatus / MenuAction / RefreshEvent / Unsubscribe: 重新导出桥的接口类型
 * [POS] 后端桥入口。只加载一个后端桥：Tauri 窗口里用真实桥，普通浏览器里用模拟桥。
 */

import type { Bridge } from './types';

export type {
  AddAccountEvent,
  AppAutoEvent,
  AppSwitchStatus,
  Bridge,
  MenuAction,
  RefreshEvent,
  Unsubscribe,
} from './types';

let current: Bridge | undefined;

/** The backend bridge: the Tauri one inside the app, a simulated one in a plain browser. */
export async function loadBridge(): Promise<Bridge> {
  if (current) return current;
  const { isTauri } = await import('@tauri-apps/api/core');
  if (isTauri()) {
    current = (await import('./tauri')).tauriBridge;
  } else {
    const { createMockBridge } = await import('./mock');
    current = createMockBridge({ delay: 250 });
  }
  return current;
}

/** Replaces the bridge (tests). */
export function setBridge(bridge: Bridge): void {
  current = bridge;
}

export function getBridge(): Bridge {
  if (!current) throw new Error('The bridge is not loaded yet');
  return current;
}
