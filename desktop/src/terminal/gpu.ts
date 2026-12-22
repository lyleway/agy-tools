/**
 * Hands one terminal's drawing to the GPU and gives it back. xterm's WebGL renderer replaces the
 * DOM renderer while it runs and restores it when it stops, so a terminal always has a renderer.
 *
 * [INPUT]
 * - @xterm/addon-webgl::WebglAddon (POS: xterm 官方 WebGL 渲染器)
 * [OUTPUT]
 * - GpuRenderer: 一个终端的 GPU 渲染开关
 * [POS] 终端 GPU 渲染。屏幕上的终端交给 GPU 绘制，其余用 DOM 渲染器；这台机器不能用 GPU、
 *       或 GPU 中途丢了上下文时，退回 DOM 渲染器，终端照常显示。
 */

import { WebglAddon } from '@xterm/addon-webgl';
import type { Terminal } from '@xterm/xterm';

export class GpuRenderer {
  private addon: WebglAddon | null = null;

  constructor(private readonly terminal: Terminal) {}

  /** Whether the GPU is drawing the terminal right now. */
  get running(): boolean {
    return this.addon !== null;
  }

  /** Starts drawing with the GPU; false when this machine cannot, and the DOM renderer stays. */
  start(): boolean {
    if (this.addon) return true;
    let addon: WebglAddon;
    try {
      addon = new WebglAddon();
    } catch {
      // Older Safari refuses to construct it without WebGL2.
      return false;
    }
    addon.onContextLoss(() => {
      // The driver took the context for good: a frozen screen would be worse than a slower one.
      if (this.addon === addon) this.stop();
    });
    try {
      this.terminal.loadAddon(addon);
    } catch {
      // No WebGL2 (blocked GPU, no context left). xterm registered the addon before it failed.
      addon.dispose();
      return false;
    }
    this.addon = addon;
    return true;
  }

  /** Gives the terminal back to the DOM renderer, freeing the GPU context and its glyph atlas. */
  stop(): void {
    const addon = this.addon;
    this.addon = null;
    addon?.dispose();
  }
}
