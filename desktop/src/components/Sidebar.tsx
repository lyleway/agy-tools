/**
 * [INPUT]
 * - components/SessionList::SessionList (POS: 会话列表)
 * - components/SidePanel::SidePanel (POS: 侧栏外壳)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/updateCheck::CURRENT_VERSION (POS: 更新检查的数据与节奏)
 * - platform/env::isMacOS, modShortcut (POS: 前端平台工具)
 * - state/commands::openAbout, openNewSession, openTerminalSettings, openUsage (POS: 用户命令)
 * - state/prefs::SIDEBAR_WIDTH_DEFAULT, SIDEBAR_WIDTH_MAX, SIDEBAR_WIDTH_MIN (POS: 本地偏好)
 * [OUTPUT]
 * - Sidebar: 会话栏
 * [POS] 会话栏。左侧「会话」栏：新建会话、会话列表、底部版本与关于入口（macOS 上还有用量统计与
 *       终端设置入口）；可收起成图标条并拖拽或按键调宽。
 */

import { CURRENT_VERSION } from '../domain/updateCheck';
import { isMacOS, modShortcut } from '../platform/env';
import { openAbout, openNewSession, openTerminalSettings, openUsage } from '../state/commands';
import { SIDEBAR_WIDTH_DEFAULT, SIDEBAR_WIDTH_MAX, SIDEBAR_WIDTH_MIN } from '../state/prefs';
import { SessionList } from './SessionList';
import { SidePanel } from './SidePanel';
import { Button } from './ui/Button';
import { Icon } from './ui/Icon';

interface SidebarProps {
  width?: number;
  collapsed?: boolean;
  onToggle?: () => void;
  onResize?: (width: number) => void;
  onResizeEnd?: (width: number) => void;
  onDraggingChange?: (dragging: boolean) => void;
}

export function Sidebar({
  width = SIDEBAR_WIDTH_DEFAULT,
  collapsed = false,
  onToggle,
  onResize,
  onResizeEnd,
  onDraggingChange,
}: SidebarProps) {
  return (
    <SidePanel
      side="left"
      title="会话"
      width={width}
      minWidth={SIDEBAR_WIDTH_MIN}
      maxWidth={SIDEBAR_WIDTH_MAX}
      collapsed={collapsed}
      onToggle={onToggle}
      onResize={onResize}
      onResizeEnd={onResizeEnd}
      onDraggingChange={onDraggingChange}
    >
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
    </SidePanel>
  );
}
