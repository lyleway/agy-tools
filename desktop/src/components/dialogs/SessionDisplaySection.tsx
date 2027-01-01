/**
 * [INPUT]
 * - domain/terminal::DisplayItem, DisplaySettings (POS: 终端命令与设置语义)
 * - state/terminal::useTerminal (POS: 终端设置)
 * [OUTPUT]
 * - SessionDisplaySection: 会话显示设置区
 * [POS] 会话显示设置区。会话里 agy 自己的画面上多出来的两样东西——状态栏下方的信息条与终端标题——
 *       各有一个开关；改动对在运行的会话要等 agy 下一次启动才生效，这里如实说明。
 */

import type { DisplayItem, DisplaySettings } from '../../domain/terminal';
import { useTerminal } from '../../state/terminal';

const ITEMS: { item: DisplayItem; title: string; hint: string }[] = [
  {
    item: 'hud',
    title: '会话信息条',
    hint: '在 agy 的状态栏下方显示会话在做什么、上下文用量，以及当前账号和所在目录。在终端里输入 agy 开的会话还会带上剩余额度；本应用里的会话，额度看额度栏。',
  },
  {
    item: 'title',
    title: '终端标题',
    hint: '让终端标签页的标题带上会话状态，一眼看出哪个会话在忙、哪个在等你。',
  },
];

export function SessionDisplaySection({ display }: { display: DisplaySettings }) {
  const working = useTerminal((state) => state.working);
  const setDisplay = useTerminal((state) => state.setDisplay);
  return (
    <section className="setting">
      <h3 className="setting__title">会话里的显示</h3>
      {ITEMS.map(({ item, title, hint }) => (
        <label key={item} className="toggle-row">
          <input
            type="checkbox"
            checked={display[item]}
            disabled={working !== null}
            onChange={(event) => {
              void setDisplay(item, event.target.checked);
            }}
          />
          <span className="toggle-row__text">
            <span className="toggle-row__title">{title}</span>
            <span className="field__hint">{hint}</span>
          </span>
        </label>
      ))}
      <p className="field__hint">已经在运行的会话，在 agy 下一次启动（比如换号）时才会跟着变。</p>
    </section>
  );
}
