/**
 * [INPUT]
 * - components/ui/useDismiss::useDismiss (POS: 浮层收起)
 * [OUTPUT]
 * - SessionContextMenu: 会话列表右键菜单
 * [POS] 会话右键菜单。提供重命名、关闭会话与删除会话（真正清理本地记录）。
 */

import { useRef } from 'react';
import { createPortal } from 'react-dom';
import { useDismiss } from './ui/useDismiss';

interface SessionContextMenuProps {
  x: number;
  y: number;
  onRename: () => void;
  onCloseSession: () => void;
  onDelete: () => void;
  onDismiss: () => void;
}

export function SessionContextMenu({
  x,
  y,
  onRename,
  onCloseSession,
  onDelete,
  onDismiss,
}: SessionContextMenuProps) {
  const menuRef = useRef<HTMLDivElement>(null);
  useDismiss(menuRef, onDismiss);

  return createPortal(
    <div
      ref={menuRef}
      className="session-menu"
      role="menu"
      aria-label="会话操作"
      style={{ left: x, top: y }}
    >
      <button
        type="button"
        role="menuitem"
        className="session-menu__item"
        onClick={() => {
          onDismiss();
          onRename();
        }}
      >
        重命名
      </button>
      <button
        type="button"
        role="menuitem"
        className="session-menu__item"
        onClick={() => {
          onDismiss();
          onCloseSession();
        }}
      >
        关闭会话
      </button>
      <div className="session-menu__sep" role="separator" />
      <button
        type="button"
        role="menuitem"
        className="session-menu__item session-menu__item--danger"
        onClick={() => {
          onDismiss();
          onDelete();
        }}
      >
        删除会话
      </button>
    </div>,
    document.body,
  );
}
