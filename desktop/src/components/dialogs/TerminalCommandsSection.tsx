/**
 * [INPUT]
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - components/ui/Pill::Pill, PillTone (POS: 状态标签)
 * - domain/format::tildePath (POS: 文案格式化)
 * - domain/terminal::allLinked, blockedCommands, setupOf, TerminalCommands, TerminalSetup,
 *   TerminalStatus (POS: 终端命令与设置语义)
 * - state/terminal::useTerminal (POS: 终端设置)
 * - state/ui::useUi (POS: 界面状态)
 * [OUTPUT]
 * - TerminalCommandsSection: 终端里的 agy 命令设置区
 * [POS] 终端命令设置区。说清终端里的 agy 现在是否带上了 agy管家 的功能，提供启用、修复与停用，并把
 *       被占用的命令、命令不在 PATH 里这类会让人困惑的情形说在明处。
 */

import { tildePath } from '../../domain/format';
import { allLinked, blockedCommands, setupOf } from '../../domain/terminal';
import type { TerminalCommands, TerminalSetup, TerminalStatus } from '../../domain/terminal';
import { useTerminal } from '../../state/terminal';
import { useUi } from '../../state/ui';
import { Button } from '../ui/Button';
import { Icon } from '../ui/Icon';
import { Pill } from '../ui/Pill';
import type { PillTone } from '../ui/Pill';

interface Look {
  label: string;
  tone: PillTone;
  text: string;
}

const LOOKS: Record<TerminalSetup, Look> = {
  unsupported: { label: '不支持', tone: 'muted', text: '终端命令目前只在 macOS 上提供。' },
  on: {
    label: '已启用',
    tone: 'good',
    text: '在新打开的终端里输入 agy，就会带上自动换号、/swap 换号续聊和状态栏信息。已经打开的终端请关掉重开。',
  },
  off: {
    label: '未启用',
    tone: 'muted',
    text: '启用后，在终端里输入 agy 就会带上自动换号、/swap 换号续聊和状态栏信息。你原来的 agy 不受影响，随时可以停用。',
  },
  partial: {
    label: '需要修复',
    tone: 'warn',
    text: '设置不完整，比如 agy管家 被挪动过位置。点「修复」重新设置。',
  },
  custom: {
    label: '保留了你的 agy',
    tone: 'info',
    text: '你在终端配置里自己设置了 agy 命令，agy管家 没有改动它。想带上 agy管家 的功能，把那条命令里的 agy 换成 agy-auto。',
  },
  'custom-auto': {
    label: '已用 agy-auto',
    tone: 'info',
    text: '你的终端配置已经让 agy 使用 agy-auto，agy管家 的功能会生效，这里没有改动你的配置。想停用时，把配置里的 agy-auto 改回 agy 即可。',
  },
};

/** What is worth saying besides the state itself. */
function hints(status: TerminalCommands, setup: TerminalSetup, home: string): string[] {
  const lines: string[] = [];
  const blocked = blockedCommands(status);
  if (blocked.length > 0) {
    lines.push(`「${blocked.join('、')}」这个名字已经被别的文件占用了，没有改动它。`);
  }
  if (!status.on_path && Object.values(status.commands).includes('linked')) {
    const dir = tildePath(status.command_dir, home);
    lines.push(
      setup === 'custom' || setup === 'custom-auto'
        ? `你的 agy 命令要找到 agy-auto，需要把 ${dir} 加进 PATH，或者写完整路径 ${dir}/agy-auto。`
        : `要在终端里直接输入 agy-auto、agy-core，需要把 ${dir} 加进 PATH；只用 agy 不需要。`,
    );
  }
  if (setup === 'custom-auto' && !allLinked(status) && blocked.length === 0) {
    lines.push('终端命令的链接还不完整，点「补齐终端命令」修好它。');
  }
  // The user's own agy command stays where it is: nothing is written into the shell's start-up file.
  if (setup !== 'custom' && setup !== 'custom-auto') {
    const rc = `${tildePath(status.rc_file, home)}（${status.shell}）`;
    lines.push(setup === 'off' ? `启用时会在 ${rc}里加一小段设置，停用时拿掉。` : `设置写在 ${rc}里。`);
  }
  return lines;
}

function Actions({ status, setup }: { status: TerminalStatus; setup: TerminalSetup }) {
  const working = useTerminal((state) => state.working);
  const install = useTerminal((state) => state.install);
  const uninstall = useTerminal((state) => state.uninstall);
  if (!status.supported) return null;

  const set = (label: string) => (
    <Button
      variant="primary"
      small
      busy={working === 'install'}
      disabled={working !== null}
      onClick={() => void install()}
    >
      {label}
    </Button>
  );
  const remove = (
    <Button
      small
      busy={working === 'uninstall'}
      disabled={working !== null}
      onClick={() => void uninstall()}
    >
      停用
    </Button>
  );
  switch (setup) {
    case 'off':
      return set('启用');
    case 'partial':
      return (
        <>
          {set('修复')}
          {remove}
        </>
      );
    case 'custom':
      return allLinked(status) ? remove : set('安装 agy-auto 命令');
    case 'custom-auto':
      return allLinked(status) ? null : set('补齐终端命令');
    default:
      return remove;
  }
}

export function TerminalCommandsSection({ status }: { status: TerminalStatus }) {
  const home = useUi((state) => state.home);
  const setup = setupOf(status);
  const look = LOOKS[setup];
  return (
    <section className="setting">
      <div className="setting__head">
        <Icon name="terminal" size={15} />
        <h3 className="setting__title">终端里的 agy</h3>
        <Pill tone={look.tone}>{look.label}</Pill>
      </div>
      <p className="setting__text">{look.text}</p>
      {status.supported &&
        hints(status, setup, home).map((line) => (
          <p key={line} className="field__hint">
            {line}
          </p>
        ))}
      <div className="setting__actions">
        <Actions status={status} setup={setup} />
      </div>
    </section>
  );
}
