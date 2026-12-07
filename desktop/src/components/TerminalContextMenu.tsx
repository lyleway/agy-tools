/**
 * [INPUT]
 * - platform/env::modShortcut (POS: 前端平台工具)
 * [OUTPUT]
 * - TerminalContextMenu: 终端右键快捷菜单
 * - TerminalMenuAction: 菜单动作类型
 * [POS] 终端右键菜单。提供复制、粘贴、全选、查找与清屏快捷操作。
 */

import { useEffect, useRef } from 'react';
import { modShortcut } from '../platform/env';

export type TerminalMenuAction = 'copy' | 'paste' | 'select-all' | 'find' | 'clear';

interface TerminalContextMenuProps {
  x: number;
  y: number;
  hasSelection: boolean;
  onAction: (action: TerminalMenuAction) => void;
  onClose: () => void;
}

export function TerminalContextMenu({
  x,
  y,
  hasSelection,
  onAction,
  onClose,
}: TerminalContextMenuProps) {
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onPointerDown = (event: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        onClose();
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener('mousedown', onPointerDown);
    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('blur', onClose);
    return () => {
      window.removeEventListener('mousedown', onPointerDown);
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('blur', onClose);
    };
  }, [onClose]);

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
    </div>
  );
}
