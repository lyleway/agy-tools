/**
 * The terminal commands as the window reads them: what the core reports about the links to
 * `agy-auto` and `agy-core` and about the `agy` function in the shell's start-up file, and what
 * that means for the user.
 *
 * [INPUT] 无项目内依赖
 * [OUTPUT]
 * - LinkState / AgyState / TerminalCommands / TerminalStatus: 核心回报的命令链接、agy 函数与设置状态
 * - TerminalSetup / setupOf: 把状态归成「已启用 / 未启用 / 没装全 / 用户自己的 agy 命令 / 不支持」
 * - blockedCommands / allLinked: 被别的文件占着的命令、是否都已链接
 * - DisplayItem / DisplaySettings: 会话里可以开关的两项显示（状态栏下的信息、终端标题）
 * - CompactionMode: 会话自动压缩阈值采用推荐 70% 还是跟随 agy 默认
 * [POS] 终端命令与设置语义。核心给出命令链接与 agy 函数各自的状态，这里把它们读成用户看得懂的整体
 *       状态；同时定义会话显示开关与上下文压缩阈值的选择。
 */

export type LinkState = 'linked' | 'missing' | 'stale' | 'blocked';

/** `wrapped`: `agy` runs agy-auto. `custom`: the user's own `agy` alias or function stays.
 * `custom-auto`: the user's own `agy` command already runs agy-auto. */
export type AgyState = 'wrapped' | 'plain' | 'custom' | 'custom-auto';

export interface TerminalCommands {
  /** Each command by name (`agy-auto`, `agy-core`). */
  commands: Record<string, LinkState>;
  agy: AgyState;
  /** The shell whose start-up file was looked at (`zsh`, `bash`, `fish`). */
  shell: string;
  rc_file: string;
  command_dir: string;
  /** Whether the shell finds the commands by name. */
  on_path: boolean;
}

export type TerminalStatus = { supported: false } | ({ supported: true } & TerminalCommands);

export type TerminalSetup = 'unsupported' | 'on' | 'off' | 'partial' | 'custom' | 'custom-auto';

export function allLinked(status: TerminalCommands): boolean {
  return Object.values(status.commands).every((state) => state === 'linked');
}

/** The commands something else already sits in the way of: they are never replaced. */
export function blockedCommands(status: TerminalCommands): string[] {
  return Object.entries(status.commands)
    .filter(([, state]) => state === 'blocked')
    .map(([name]) => name);
}

export function setupOf(status: TerminalStatus): TerminalSetup {
  if (!status.supported) return 'unsupported';
  if (status.agy === 'custom') return 'custom';
  if (status.agy === 'custom-auto') return 'custom-auto';
  if (status.agy === 'wrapped' && allLinked(status)) return 'on';
  const untouched = Object.values(status.commands).every((state) => state === 'missing');
  return status.agy === 'plain' && untouched ? 'off' : 'partial';
}

/** What a session adds to agy's own screen: the HUD below its status line, and the terminal title. */
export type DisplayItem = 'hud' | 'title';

export type DisplaySettings = Record<DisplayItem, boolean>;

/** Which auto-compaction threshold sessions run agy with: recommended 70%, or agy's own default. */
export type CompactionMode = 'recommended' | 'default';
