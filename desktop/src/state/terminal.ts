/**
 * [INPUT]
 * - bridge::getBridge (POS: 后端桥入口)
 * - domain/terminal::allLinked, blockedCommands, setupOf, CompactionMode, DisplayItem, DisplaySettings,
 *   TerminalSetup, TerminalStatus (POS: 终端命令与设置语义)
 * - state/ui::errorMessage, useUi (POS: 界面状态)
 * [OUTPUT]
 * - useTerminal: 终端设置状态仓库
 * [POS] 终端设置。终端里的 agy 命令是否设置好、会话里显示哪些内容、上下文自动压缩阈值；启用、停用与
 *       各项修改都经桥完成并如实提示结果。用户启用过、之后因为应用挪了位置而失效的设置，启动时悄悄
 *       重新接上。
 */

import { create } from 'zustand';
import { getBridge } from '../bridge';
import { allLinked, blockedCommands, setupOf } from '../domain/terminal';
import type {
  CompactionMode,
  DisplayItem,
  DisplaySettings,
  TerminalSetup,
  TerminalStatus,
} from '../domain/terminal';
import { errorMessage, useUi } from './ui';

/** What the user hears once the commands are set up, by how it ended up. */
const INSTALLED: Record<TerminalSetup, string> = {
  on: '终端里的 agy 已经带上 agy管家 的功能，新打开的终端里生效',
  custom: 'agy-auto 命令已装好，你自己设置的 agy 命令没有改动',
  'custom-auto': '终端命令已经链接好，你自己的 agy 配置没有改动',
  partial: '已经设置，但还有一部分没有就位，详情见终端设置',
  off: '终端命令没有设置成功',
  unsupported: '当前系统暂不支持终端命令',
};

type Change = 'install' | 'uninstall' | DisplayItem | 'compaction';

interface TerminalState {
  /** What is set up, as far as the backend has told; null until it has. */
  status: TerminalStatus | null;
  display: DisplaySettings | null;
  /** Which auto-compaction threshold sessions use; null until the backend has told. */
  compaction: CompactionMode | null;
  /** Why the settings could not be read, for the dialog to say. */
  failure: string;
  /** The change under way. */
  working: Change | null;
  load: () => Promise<void>;
  install: () => Promise<void>;
  uninstall: () => Promise<void>;
  /** Switches what sessions show; running sessions follow when agy starts next. */
  setDisplay: (item: DisplayItem, enabled: boolean) => Promise<void>;
  /** Changes the auto-compaction threshold; new sessions follow at once, running ones at the next start. */
  setCompaction: (mode: CompactionMode) => Promise<void>;
  /** Sets the commands up again when the user had them and they stopped working. Quiet. */
  mend: () => Promise<void>;
}

export const useTerminal = create<TerminalState>()((set) => {
  const attempt = async (change: Change, run: () => Promise<void>): Promise<void> => {
    set({ working: change });
    try {
      await run();
    } catch (error) {
      useUi.getState().notify(errorMessage(error), 'error');
    } finally {
      set({ working: null });
    }
  };

  return {
    status: null,
    display: null,
    compaction: null,
    failure: '',
    working: null,

    load: async () => {
      const bridge = getBridge();
      try {
        const [status, display, compaction] = await Promise.all([
          bridge.terminalStatus(),
          bridge.displaySettings(),
          bridge.compactionSettings(),
        ]);
        set({ status, display, compaction, failure: '' });
      } catch (error) {
        set({ failure: errorMessage(error) });
      }
    },

    install: () =>
      attempt('install', async () => {
        const status = await getBridge().terminalInstall();
        set({ status });
        const setup = setupOf(status);
        useUi
          .getState()
          .notify(
            INSTALLED[setup],
            setup === 'on' || setup === 'custom' || setup === 'custom-auto' ? 'success' : 'info',
          );
      }),

    uninstall: () =>
      attempt('uninstall', async () => {
        set({ status: await getBridge().terminalUninstall() });
        useUi.getState().notify('终端命令已停用', 'success');
      }),

    setDisplay: (item, enabled) =>
      attempt(item, async () => {
        const now = await getBridge().setDisplay(item, enabled);
        set((state) => ({ display: state.display && { ...state.display, [item]: now } }));
      }),

    setCompaction: (mode) =>
      attempt('compaction', async () => {
        set({ compaction: await getBridge().setCompaction(mode) });
      }),

    mend: async () => {
      try {
        const bridge = getBridge();
        let status = await bridge.terminalStatus();
        // The `agy` function is the user's choice; a command link that stopped working is not.
        if (
          status.supported &&
          (status.agy === 'wrapped' || status.agy === 'custom-auto') &&
          !allLinked(status) &&
          blockedCommands(status).length === 0
        ) {
          status = await bridge.terminalInstall();
        }
        set({ status });
      } catch {
        // The dialog shows the state whenever it is opened.
      }
    },
  };
});
