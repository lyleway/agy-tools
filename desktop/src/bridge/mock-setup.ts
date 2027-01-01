/**
 * The terminal side of the simulated bridge: the terminal commands, what sessions show and the
 * auto-compaction threshold, changed the way the core would.
 *
 * [INPUT]
 * - bridge/mock-types::Answer, MockControls, MockOptions (POS: 模拟桥类型)
 * - bridge/types::Bridge (POS: 后端桥接口)
 * - domain/terminal::CompactionMode, DisplaySettings, LinkState, TerminalStatus (POS: 终端命令与设置语义)
 * [OUTPUT]
 * - bareTerminal: 样例：什么都没设置的终端
 * - createMockSetup: 模拟终端命令、会话显示与上下文压缩阈值
 * [POS] 模拟桥的终端部分。终端命令、会话显示与上下文压缩阈值，按核心的方式改变模拟的这台电脑。
 */

import type {
  CompactionMode,
  DisplaySettings,
  LinkState,
  TerminalStatus,
} from '../domain/terminal';
import type { Answer, MockControls, MockOptions } from './mock-types';
import type { Bridge } from './types';

const UNSUPPORTED = 'Windows 上暂不支持这个功能';

export type MockSetup = Pick<
  Bridge,
  | 'terminalStatus'
  | 'terminalInstall'
  | 'terminalUninstall'
  | 'displaySettings'
  | 'setDisplay'
  | 'compactionSettings'
  | 'setCompaction'
>;

/** A machine where the terminal commands were never set up. */
export function bareTerminal(): TerminalStatus {
  return {
    supported: true,
    commands: { 'agy-auto': 'missing', 'agy-core': 'missing' },
    agy: 'plain',
    shell: 'zsh',
    rc_file: '/Users/me/.zshrc',
    command_dir: '/Users/me/.local/bin',
    on_path: true,
  };
}

type Supported = Extract<TerminalStatus, { supported: true }>;

/** Every command but the ones something else occupies, which no change ever touches. */
function setAll(status: Supported, state: LinkState): Record<string, LinkState> {
  return Object.fromEntries(
    Object.entries(status.commands).map(([name, was]) => [name, was === 'blocked' ? was : state]),
  );
}

const installed = (status: Supported): TerminalStatus => ({
  ...status,
  commands: setAll(status, 'linked'),
  agy:
    status.agy === 'custom' || status.agy === 'custom-auto' ? status.agy : 'wrapped',
});

const removed = (status: Supported): TerminalStatus => ({
  ...status,
  commands: setAll(status, 'missing'),
  agy: status.agy === 'wrapped' ? 'plain' : status.agy,
});

/** The simulated machine's terminal, display switches and compaction threshold. */
export function createMockSetup(
  options: MockOptions,
  answer: Answer,
): {
  bridge: MockSetup;
  controls: Pick<MockControls, 'terminal' | 'display' | 'compaction'>;
} {
  let terminal = options.terminal ?? bareTerminal();
  let display: DisplaySettings = options.display ?? { hud: true, title: true };
  let compaction: CompactionMode = options.compaction ?? 'recommended';

  const change = async (next: (status: Supported) => TerminalStatus): Promise<TerminalStatus> => {
    if (!terminal.supported) throw new Error(UNSUPPORTED);
    terminal = next(terminal);
    return answer(terminal);
  };

  return {
    controls: {
      terminal: () => terminal,
      display: () => display,
      compaction: () => compaction,
    },
    bridge: {
      terminalStatus: () => answer(terminal),
      terminalInstall: () => change(installed),
      terminalUninstall: () => change(removed),
      displaySettings: () => answer(display),
      setDisplay: (item, enabled) => {
        display = { ...display, [item]: enabled };
        return answer(enabled);
      },
      compactionSettings: () => answer(compaction),
      setCompaction: (mode) => {
        compaction = mode;
        return answer(mode);
      },
    },
  };
}
