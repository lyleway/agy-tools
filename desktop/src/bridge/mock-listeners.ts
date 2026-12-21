/**
 * A set of callbacks that something can be announced to.
 *
 * [INPUT]
 * - bridge/types::Unsubscribe (POS: 后端桥接口)
 * [OUTPUT]
 * - Listeners: 订阅与广播
 * [POS] 模拟桥的事件订阅。模拟桥里每一类事件（菜单、额度刷新、会话状态……）各用一个。
 */

import type { Unsubscribe } from './types';

export class Listeners<A extends unknown[]> {
  private readonly handlers = new Set<(...args: A) => void>();

  add(handler: (...args: A) => void): Unsubscribe {
    this.handlers.add(handler);
    return () => {
      this.handlers.delete(handler);
    };
  }

  emit(...args: A): void {
    this.handlers.forEach((handler) => {
      handler(...args);
    });
  }
}
