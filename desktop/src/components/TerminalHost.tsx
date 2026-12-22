/**
 * [INPUT]
 * - components/TerminalContextMenu::TerminalContextMenu, TerminalMenuAction (POS: 终端右键菜单)
 * - components/TerminalSearchBar::TerminalSearchBar (POS: 终端查找条)
 * - components/ui/Icon::Icon (POS: 图标)
 * - components/ui/Spinner::Spinner (POS: 加载指示)
 * - domain/format::localPart (POS: 文案格式化)
 * - domain/session::isRotating, phaseOf (POS: 会话状态语义)
 * - domain/types::Session (POS: 领域类型)
 * - platform/env::isPrimaryMod (POS: 前端平台工具)
 * - state/prefs::loadTerminalGpu, saveTerminalGpu (POS: 本地偏好)
 * - state/ui::useUi (POS: 界面状态)
 * - terminal/managed::setAllTerminalsGpu, terminalOf (POS: 托管终端)
 * [OUTPUT]
 * - TerminalHost: 一个会话的终端视图
 * [POS] 终端视图。显示一个会话的终端，提供查找、回到底部、清屏、右键菜单与外观适配；
 *       隐藏的会话保持尺寸，因此保持正确的行列；只有屏幕上的终端用 GPU 绘制。
 */

import { useCallback, useEffect, useRef, useState, type MouseEvent } from 'react';
import { localPart } from '../domain/format';
import { isRotating, phaseOf } from '../domain/session';
import type { Session } from '../domain/types';
import { isPrimaryMod } from '../platform/env';
import { loadTerminalGpu, saveTerminalGpu } from '../state/prefs';
import { useUi } from '../state/ui';
import { setAllTerminalsGpu, terminalOf } from '../terminal/managed';
import { TerminalContextMenu, type TerminalMenuAction } from './TerminalContextMenu';
import { TerminalSearchBar } from './TerminalSearchBar';
import { Icon } from './ui/Icon';
import { Spinner } from './ui/Spinner';

function progressText(session: Session): string {
  const phase = phaseOf(session);
  if (phase === 'switching') return session.status?.message || '正在切换账号…';
  return isRotating(session)
    ? '正在选择额度最充足的账号…'
    : `正在使用 ${localPart(session.account)} 启动…`;
}

interface MenuPosition {
  x: number;
  y: number;
  hasSelection: boolean;
  gpu: boolean;
}

/** One session's terminal. Hidden ones keep their size, so they stay correctly fitted. */
export function TerminalHost({
  session,
  active,
  isDark = true,
}: {
  session: Session;
  active: boolean;
  isDark?: boolean;
}) {
  const host = useRef<HTMLDivElement>(null);
  const frame = useRef<HTMLDivElement>(null);
  const hasDialog = useUi((state) => state.dialogs.length > 0);
  const notify = useUi((state) => state.notify);
  const phase = phaseOf(session);
  const [atBottom, setAtBottom] = useState(true);
  const [searchOpen, setSearchOpen] = useState(false);
  const [menu, setMenu] = useState<MenuPosition | null>(null);

  useEffect(() => {
    const element = host.current;
    const terminal = terminalOf(session.id);
    if (!element || !terminal) return;
    terminal.attach(element);
    setAtBottom(terminal.isAtBottom());
    const stopScroll = terminal.onScrollChange(setAtBottom);
    const observer = new ResizeObserver(() => {
      terminal.fit();
    });
    observer.observe(element);
    return () => {
      stopScroll();
      observer.disconnect();
    };
  }, [session.id]);

  useEffect(() => {
    const terminal = terminalOf(session.id);
    terminal?.setVisible(active);
    if (!active) return;
    terminal?.fit();
    terminal?.focus();
  }, [active, session.id]);

  useEffect(() => {
    if (!active || hasDialog) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (!isPrimaryMod(event) || event.shiftKey) return;
      const key = event.key.toLowerCase();
      if (key === 'f') {
        event.preventDefault();
        setMenu(null);
        setSearchOpen(true);
      } else if (key === 'k') {
        event.preventDefault();
        terminalOf(session.id)?.clear();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [active, hasDialog, session.id]);

  const closeSearch = useCallback(() => {
    setSearchOpen(false);
    terminalOf(session.id)?.focus();
  }, [session.id]);

  const handleContextMenu = (event: MouseEvent<HTMLDivElement>) => {
    event.preventDefault();
    const terminal = terminalOf(session.id);
    const rect = frame.current?.getBoundingClientRect();
    const relX = rect ? event.clientX - rect.left : event.clientX;
    const relY = rect ? event.clientY - rect.top : event.clientY;
    const maxX = rect ? Math.max(8, rect.width - 176) : relX;
    const maxY = rect ? Math.max(8, rect.height - 176) : relY;
    setMenu({
      x: Math.min(Math.max(8, relX), maxX),
      y: Math.min(Math.max(8, relY), maxY),
      hasSelection: (terminal?.getSelection() ?? '') !== '',
      gpu: loadTerminalGpu(),
    });
  };

  const runMenuAction = (action: TerminalMenuAction) => {
    const terminal = terminalOf(session.id);
    setMenu(null);
    if (!terminal) return;
    switch (action) {
      case 'copy': {
        const text = terminal.getSelection();
        if (text !== '') {
          void navigator.clipboard
            .writeText(text)
            .then(() => {
              notify('已复制选中内容', 'success');
            })
            .catch(() => {
              notify('未能复制内容', 'error');
            });
        }
        terminal.focus();
        break;
      }
      case 'paste':
        void navigator.clipboard
          .readText()
          .then((text) => {
            terminal.paste(text);
            terminal.focus();
          })
          .catch(() => {
            notify('未能读取剪贴板', 'error');
            terminal.focus();
          });
        break;
      case 'select-all':
        terminal.selectAll();
        terminal.focus();
        break;
      case 'find':
        setSearchOpen(true);
        break;
      case 'clear':
        terminal.clear();
        terminal.focus();
        break;
      case 'gpu': {
        const allowed = !loadTerminalGpu();
        saveTerminalGpu(allowed);
        setAllTerminalsGpu(allowed);
        terminal.focus();
        break;
      }
    }
  };

  return (
    <div className={`terminal-host${active ? ' is-active' : ''}`} aria-hidden={!active}>
      <div
        ref={frame}
        className={`terminal-host__frame${isDark ? '' : ' is-light'}`}
        onContextMenu={handleContextMenu}
      >
        <div ref={host} className="terminal-host__screen" />
        {active && searchOpen && (
          <TerminalSearchBar sessionId={session.id} onClose={closeSearch} />
        )}
        {active && !atBottom && (
          <button
            type="button"
            className="term-scroll-bottom"
            aria-label="回到底部"
            onClick={() => {
              const terminal = terminalOf(session.id);
              terminal?.scrollToBottom();
              terminal?.focus();
            }}
          >
            <Icon name="arrowDown" size={13} />
            回到底部
          </button>
        )}
        {active && menu && (
          <TerminalContextMenu
            x={menu.x}
            y={menu.y}
            hasSelection={menu.hasSelection}
            gpu={menu.gpu}
            onAction={runMenuAction}
            onClose={() => {
              setMenu(null);
              terminalOf(session.id)?.focus();
            }}
          />
        )}
        {active && (phase === 'starting' || phase === 'switching') && (
          <div className="terminal-host__overlay" role="status">
            <Spinner />
            <span>{progressText(session)}</span>
          </div>
        )}
      </div>
    </div>
  );
}
