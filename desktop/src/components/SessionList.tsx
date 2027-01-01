/**
 * [INPUT]
 * - components/SessionContextMenu::SessionContextMenu (POS: 会话右键菜单)
 * - components/SessionNameInput::SessionNameInput (POS: 会话重命名)
 * - components/SessionStateBadge::SessionStateBadge (POS: 会话状态徽章)
 * - components/ui/Avatar::Avatar (POS: 账号头像)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/ContextRing::ContextRing (POS: 上下文环)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/context::contextOf (POS: 上下文用量语义)
 * - domain/format::folderName, fullTimeLabel, localPart (POS: 文案格式化)
 * - domain/session::currentAccount, isRotating, lastActiveAtOf, modeLabel, recentActivityLabel,
 *   statePresentation (POS: 会话状态语义)
 * - domain/types::Session (POS: 领域类型)
 * - platform/env::modShortcut (POS: 前端平台工具)
 * - state/commands::requestCloseSession (POS: 用户命令)
 * - state/sessions::useSessions (POS: 会话状态)
 * - state/ui::useUi (POS: 界面状态)
 * - state/useNow::useNow (POS: 当前时间钩子)
 * [OUTPUT]
 * - SessionList: 会话列表
 * [POS] 会话列表。会话栏里的会话列表：账号头像、会话标题、状态徽章、目录与账号模式、上下文快满时的小环、
 *       最近活跃时间（进行中显示「活跃中」，其余显示多久以前，每 30 秒刷新），可切换、重命名与关闭；
 *       右键弹出应用自己的菜单（重命名、关闭、删除）。
 */

import { useState, type MouseEvent as ReactMouseEvent } from 'react';
import { contextOf } from '../domain/context';
import { folderName, fullTimeLabel, localPart } from '../domain/format';
import {
  currentAccount,
  isRotating,
  lastActiveAtOf,
  modeLabel,
  recentActivityLabel,
  statePresentation,
} from '../domain/session';
import type { Session } from '../domain/types';
import { modShortcut } from '../platform/env';
import { requestCloseSession } from '../state/commands';
import { useSessions } from '../state/sessions';
import { useUi } from '../state/ui';
import { useNow } from '../state/useNow';
import { SessionContextMenu } from './SessionContextMenu';
import { SessionNameInput } from './SessionNameInput';
import { SessionStateBadge } from './SessionStateBadge';
import { Avatar } from './ui/Avatar';
import { Button } from './ui/Button';
import { ContextRing } from './ui/ContextRing';
import { Icon } from './ui/Icon';

function metaLine(session: Session): string {
  const folder = folderName(session.cwd);
  const account = currentAccount(session);
  const mode = modeLabel(session);
  const accountPart = account === '' ? mode : `${localPart(account)} · ${isRotating(session) ? mode : '固定'}`;
  return session.title !== folder ? `${folder} · ${accountPart}` : accountPart;
}

function SessionItem({
  session,
  active,
  index,
  showShortcut,
  now,
  renaming,
  onRenameStart,
  onRenameEnd,
  onOpenMenu,
}: {
  session: Session;
  active: boolean;
  index: number;
  showShortcut: boolean;
  now: number;
  renaming: boolean;
  onRenameStart: () => void;
  onRenameEnd: () => void;
  onOpenMenu: (event: ReactMouseEvent<HTMLLIElement>) => void;
}) {
  const activate = useSessions((state) => state.activate);
  const rename = useSessions((state) => state.rename);
  const account = currentAccount(session);
  const meta = metaLine(session);
  const { label } = statePresentation(session);
  const context = contextOf(session);
  const activity = recentActivityLabel(session, now);
  const activeAt = lastActiveAtOf(session);
  const busy = activity === '活跃中';
  const avatar =
    account === '' ? (
      <span className="session-item__rotate">
        <Icon name="rotate" size={14} />
      </span>
    ) : (
      <Avatar email={account} size={24} />
    );
  const metaRow = (
    <span className="session-item__meta">
      <SessionStateBadge session={session} compact />
      <span className="session-item__sub" title={meta}>{meta}</span>
      {context && context.tone !== 'good' && (
        <span
          className="session-item__context"
          role="img"
          aria-label={`上下文已用 ${context.percent}%`}
          title={`上下文已用 ${context.percent}%`}
        >
          <ContextRing fill={context.fill} tone={context.tone} size={12} />
        </span>
      )}
      {activity !== null && (
        <time
          className={`session-item__activity${busy ? ' is-active' : ''}`}
          dateTime={activeAt > 0 ? new Date(activeAt).toISOString() : undefined}
          title={activeAt > 0 ? `最近活跃：${fullTimeLabel(activeAt)}` : undefined}
          aria-label={`最近活跃：${activity}`}
        >
          {activity}
        </time>
      )}
    </span>
  );
  return (
    <li
      className={`session-item${active ? ' is-active' : ''}${session.unread ? ' is-unread' : ''}${renaming ? ' is-renaming' : ''}`}
      onContextMenu={onOpenMenu}
    >
      {renaming ? (
        <div className="session-item__main">
          {avatar}
          <span className="session-item__text">
            <span className="session-item__top">
              <SessionNameInput
                value={session.title}
                className="session-item__rename"
                onCommit={(name) => {
                  rename(session.id, name);
                  onRenameEnd();
                }}
                onCancel={onRenameEnd}
              />
            </span>
            {metaRow}
          </span>
        </div>
      ) : (
        <button
          className="session-item__main"
          aria-current={active}
          title={`${session.title} (${label})`}
          onClick={() => {
            activate(session.id);
          }}
        >
          {avatar}
          <span className="session-item__text">
            <span className="session-item__top">
              <span
                className="session-item__title"
                onDoubleClick={onRenameStart}
              >
                {session.title}
              </span>
              {session.unread && <span className="session-item__unread" title="后台有新动态" />}
              {showShortcut && index < 9 && (
                <kbd className="session-item__kbd" aria-hidden="true">
                  {modShortcut(String(index + 1))}
                </kbd>
              )}
            </span>
            {metaRow}
          </span>
        </button>
      )}
      {!renaming && (
        <div className="session-item__actions">
          <Button
            variant="ghost"
            small
            aria-label={`重命名会话 ${session.title}`}
            title="重命名会话"
            icon={<Icon name="edit" size={12} />}
            onClick={onRenameStart}
          />
          <Button
            variant="ghost"
            small
            aria-label={`关闭会话 ${session.title}`}
            title="关闭会话"
            icon={<Icon name="x" size={12} />}
            onClick={() => {
              requestCloseSession(session.id);
            }}
          />
        </div>
      )}
    </li>
  );
}

export function SessionList() {
  const sessions = useSessions((state) => state.sessions);
  const activeId = useSessions((state) => state.activeId);
  const now = useNow();
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [menu, setMenu] = useState<{ id: string; x: number; y: number } | null>(null);
  const menuSession = menu === null ? undefined : sessions.find((item) => item.id === menu.id);
  const openMenu = (id: string, event: ReactMouseEvent<HTMLLIElement>) => {
    event.preventDefault();
    event.stopPropagation();
    const maxX = Math.max(8, window.innerWidth - 176);
    const maxY = Math.max(8, window.innerHeight - 132);
    setMenu({
      id,
      x: Math.min(Math.max(8, event.clientX), maxX),
      y: Math.min(Math.max(8, event.clientY), maxY),
    });
  };
  return (
    <section
      className="panel panel--sessions"
      aria-label="会话列表"
      onContextMenu={(event) => {
        event.preventDefault();
        setMenu(null);
      }}
    >
      {sessions.length === 0 ? (
        <p className="panel__empty">还没有会话</p>
      ) : (
        <ul className="session-list">
          {sessions.map((session, index) => (
            <SessionItem
              key={session.id}
              session={session}
              active={session.id === activeId}
              index={index}
              showShortcut={sessions.length > 1}
              now={now}
              renaming={renamingId === session.id}
              onRenameStart={() => {
                setRenamingId(session.id);
              }}
              onRenameEnd={() => {
                setRenamingId((current) => (current === session.id ? null : current));
              }}
              onOpenMenu={(event) => {
                openMenu(session.id, event);
              }}
            />
          ))}
        </ul>
      )}
      {menu !== null && menuSession !== undefined && (
        <SessionContextMenu
          x={menu.x}
          y={menu.y}
          onRename={() => {
            setRenamingId(menu.id);
          }}
          onCloseSession={() => {
            requestCloseSession(menu.id);
          }}
          onDelete={() => {
            useUi.getState().open({ kind: 'delete-session', id: menu.id });
          }}
          onDismiss={() => {
            setMenu(null);
          }}
        />
      )}
    </section>
  );
}
