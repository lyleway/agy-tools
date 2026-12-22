/**
 * [INPUT]
 * - components/ui/Icon::Icon (POS: 图标)
 * - components/ui/useDismiss::useDismiss (POS: 浮层收起)
 * - platform/env::modShortcut (POS: 前端平台工具)
 * [OUTPUT]
 * - TerminalContextMenu: 终端右键快捷菜单
 * - TerminalMenuAction: 菜单动作类型
 * [POS] 终端右键菜单。提供复制、粘贴、全选、查找、清屏快捷操作，以及 GPU 加速开关。
 */

import { useRef } from 'react';
import { modShortcut } from '../platform/env';
import { Icon } from './ui/Icon';
import { useDismiss } from './ui/useDismiss';

export type TerminalMenuAction = 'copy' | 'paste' | 'select-all' | 'find' | 'clear' | 'gpu';

interface TerminalContextMenuProps {
  x: number;
  y: number;
  hasSelection: boolean;
  /** Whether the GPU may draw the terminals; shown as a check mark. */
  gpu: boolean;
  onAction: (action: TerminalMenuAction) => void;
  onClose: () => void;
}

export function TerminalContextMenu({
  x,
  y,
  hasSelection,
  gpu,
  onAction,
  onClose,
}: TerminalContextMenuProps) {
  const menuRef = useRef<HTMLDivElement>(null);

  useDismiss(menuRef, onClose);

  const item = (action: TerminalMenuAction, label: string, shortcut: string, disabled = false) => (
    <button
      type="button"
      role="menuitem"
      className="term-menu__item"
      disabled={disabled}
      onClick={() => {
        onAction(action);
      }}
    >
      <span>{label}</span>
      {shortcut !== '' && <kbd>{shortcut}</kbd>}
    </button>
  );

  return (
    <div
      ref={menuRef}
      className="term-menu"
      role="menu"
      aria-label="终端操作"
      style={{ left: x, top: y }}
    >
      {item('copy', '复制', modShortcut('C'), !hasSelection)}
      {item('paste', '粘贴', modShortcut('V'))}
      {item('select-all', '全选', modShortcut('A'))}
      <div className="term-menu__sep" role="separator" />
      {item('find', '查找', modShortcut('F'))}
      {item('clear', '清屏', modShortcut('K'))}
      <div className="term-menu__sep" role="separator" />
      <button
        type="button"
        role="menuitemcheckbox"
        aria-checked={gpu}
        className="term-menu__item"
        onClick={() => {
          onAction('gpu');
        }}
      >
        <span>GPU 加速</span>
        {gpu && <Icon name="check" size={13} />}
      </button>
    </div>
  );
}
