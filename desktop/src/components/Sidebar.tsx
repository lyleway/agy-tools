/**
 * [INPUT]
 * - components/AccountsPanel::AccountsPanel (POS: 账号概览)
 * - components/SessionList::SessionList (POS: 会话列表)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/updateCheck::CURRENT_VERSION (POS: 更新检查的数据与节奏)
 * - platform/env::isMacOS, modShortcut (POS: 前端平台工具)
 * - state/commands::openAbout, openNewSession, openTerminalSettings, openUsage (POS: 用户命令)
 * - state/prefs::SIDEBAR_WIDTH_DEFAULT, SIDEBAR_WIDTH_MAX, SIDEBAR_WIDTH_MIN (POS: 本地偏好)
 * [OUTPUT]
 * - Sidebar: 侧栏
 * [POS] 侧栏。左侧栏：新建会话按钮、会话列表、账号概览、底部版本与关于入口（macOS 上还有用量统计与终端设置入口），
 *       以及拖拽调节宽度分隔条。
 */

import { useEffect, useRef, useState } from 'react';
import { CURRENT_VERSION } from '../domain/updateCheck';
import { isMacOS, modShortcut } from '../platform/env';
import { openAbout, openNewSession, openTerminalSettings, openUsage } from '../state/commands';
import { SIDEBAR_WIDTH_DEFAULT, SIDEBAR_WIDTH_MAX, SIDEBAR_WIDTH_MIN } from '../state/prefs';
import { AccountsPanel } from './AccountsPanel';
import { SessionList } from './SessionList';
import { Button } from './ui/Button';
import { Icon } from './ui/Icon';

interface SidebarProps {
  width?: number;
  onResize?: (width: number) => void;
  onResizeEnd?: (width: number) => void;
}

export function Sidebar({ width = SIDEBAR_WIDTH_DEFAULT, onResize, onResizeEnd }: SidebarProps) {
  const [dragging, setDragging] = useState(false);
  const latestWidth = useRef(width);

  useEffect(() => {
    latestWidth.current = width;
  }, [width]);

  useEffect(() => {
    if (!dragging) return;
    const onMove = (event: MouseEvent) => {
      latestWidth.current = event.clientX;
      onResize?.(event.clientX);
    };
    const onUp = () => {
      setDragging(false);
      onResizeEnd?.(latestWidth.current);
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
    return () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
  }, [dragging, onResize, onResizeEnd]);

  return (
    <aside className="sidebar">
      <div className="sidebar__titlebar" data-tauri-drag-region />
      <div className="sidebar__new">
        <Button
          variant="primary"
          icon={<Icon name="plus" />}
          onClick={() => {
            openNewSession();
          }}
        >
          新建会话
          <kbd className="sidebar__shortcut">{modShortcut('N')}</kbd>
        </Button>
      </div>
      <SessionList />
      <AccountsPanel />
      <div className="sidebar__foot">
        {isMacOS() && (
          <>
            <button
              type="button"
              className="sidebar__usage"
              aria-label="用量统计"
              onClick={() => {
                openUsage();
              }}
            >
              <Icon name="chart" size={12} />
              <span>用量统计</span>
            </button>
            <button
              type="button"
              className="sidebar__terminal"
              aria-label="终端设置"
              onClick={() => {
                openTerminalSettings();
              }}
            >
              <Icon name="terminal" size={12} />
              <span>终端设置</span>
            </button>
          </>
        )}
        <button
          type="button"
          className="sidebar__about"
          aria-label="关于 Agy 管家"
          onClick={() => {
            openAbout();
          }}
        >
          <Icon name="info" size={12} />
          <span>v{CURRENT_VERSION}</span>
          <span aria-hidden="true">·</span>
          <span>by Lyleway</span>
          <span className="sidebar__about-hint" aria-hidden="true">
            关于
            <Icon name="chevron" size={10} />
          </span>
        </button>
      </div>
      <div
        className={`sidebar__resizer${dragging ? ' is-dragging' : ''}`}
        role="separator"
        aria-orientation="vertical"
        aria-label="调整侧栏宽度"
        aria-valuemin={SIDEBAR_WIDTH_MIN}
        aria-valuemax={SIDEBAR_WIDTH_MAX}
        aria-valuenow={width}
        onMouseDown={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
      />
    </aside>
  );
}
