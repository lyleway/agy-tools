/**
 * [INPUT]
 * - components/SessionStateBadge::SessionStateBadge (POS: 会话状态徽章)
 * - components/ui/Avatar::Avatar (POS: 账号头像)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/ContextRing::ContextRing (POS: 上下文环)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/context::contextOf (POS: 上下文用量语义)
 * - domain/format::folderName, localPart (POS: 文案格式化)
 * - domain/session::currentAccount, isRotating, modeLabel, statePresentation (POS: 会话状态语义)
 * - domain/types::Session (POS: 领域类型)
 * - platform/env::modShortcut (POS: 前端平台工具)
 * - state/commands::requestCloseSession (POS: 用户命令)
 * - state/sessions::useSessions (POS: 会话状态)
 * [OUTPUT]
 * - SessionList: 会话列表
 * [POS] 会话列表。侧栏里的会话列表：账号头像、会话标题、状态徽章、目录与账号模式、上下文快满时的小环，可切换与关闭。
 */

import { contextOf } from '../domain/context';
import { folderName, localPart } from '../domain/format';
import { currentAccount, isRotating, modeLabel, statePresentation } from '../domain/session';
import type { Session } from '../domain/types';
import { modShortcut } from '../platform/env';
import { requestCloseSession } from '../state/commands';
import { useSessions } from '../state/sessions';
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
}: {
  session: Session;
  active: boolean;
  index: number;
  showShortcut: boolean;
}) {
  const activate = useSessions((state) => state.activate);
  const account = currentAccount(session);
  const meta = metaLine(session);
  const { label } = statePresentation(session);
  const context = contextOf(session);
  return (
    <li className={`session-item${active ? ' is-active' : ''}${session.unread ? ' is-unread' : ''}`}>
      <button
        className="session-item__main"
        aria-current={active}
        title={`${session.title} (${label})`}
        onClick={() => {
          activate(session.id);
        }}
      >
        {account === '' ? (
          <span className="session-item__rotate">
            <Icon name="rotate" size={14} />
          </span>
        ) : (
          <Avatar email={account} size={24} />
        )}
        <span className="session-item__text">
          <span className="session-item__top">
            <span className="session-item__title">{session.title}</span>
            {session.unread && <span className="session-item__unread" title="后台有新动态" />}
            {showShortcut && index < 9 && (
              <kbd className="session-item__kbd" aria-hidden="true">
                {modShortcut(String(index + 1))}
              </kbd>
            )}
          </span>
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
          </span>
        </span>
      </button>
      <Button
        className="session-item__close"
        variant="ghost"
        small
        aria-label={`关闭会话 ${session.title}`}
        icon={<Icon name="x" size={12} />}
        onClick={() => {
          requestCloseSession(session.id);
        }}
      />
    </li>
  );
}

export function SessionList() {
  const sessions = useSessions((state) => state.sessions);
  const activeId = useSessions((state) => state.activeId);
  return (
    <section className="panel panel--sessions" aria-label="会话">
      <h3 className="panel__title">会话</h3>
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
            />
          ))}
        </ul>
      )}
    </section>
  );
}
