/**
 * [INPUT]
 * - components/EmptyStage::EmptyStage (POS: 空状态引导)
 * - components/HookBanner::HookBanner (POS: 钩子横幅)
 * - components/MigrationBanner::MigrationBanner (POS: 迁移提示横幅)
 * - components/SessionBanner::SessionBanner (POS: 会话提示条)
 * - components/SessionHeader::SessionHeader (POS: 会话标题栏)
 * - components/TerminalHost::TerminalHost (POS: 终端视图)
 * - components/UpdateBanner::UpdateBanner (POS: 更新提醒横幅)
 * - state/sessions::useSessions (POS: 会话状态)
 * - state/ui::useUi (POS: 界面状态)
 * - terminal/theme::TerminalAppearance (POS: 终端外观)
 * [OUTPUT]
 * - Stage: 主工作台
 * [POS] 主工作台。中间 CLI 工作台：钩子横幅、迁移提示、更新提醒、当前会话的标题与提示，以及全部会话的
 *       终端（仅当前可见）；空时显示引导。终端始终占满两侧栏之外的剩余宽度。
 */

import { useEffect, useRef } from 'react';
import { useSessions } from '../state/sessions';
import { useUi } from '../state/ui';
import type { TerminalAppearance } from '../terminal/theme';
import { EmptyStage } from './EmptyStage';
import { HookBanner } from './HookBanner';
import { MigrationBanner } from './MigrationBanner';
import { SessionBanner } from './SessionBanner';
import { SessionHeader } from './SessionHeader';
import { TerminalHost } from './TerminalHost';
import { UpdateBanner } from './UpdateBanner';

interface StageProps {
  terminalAppearance?: TerminalAppearance;
  terminalIsDark?: boolean;
  onCycleTerminalAppearance?: () => void;
}

export function Stage({
  terminalAppearance = 'auto',
  terminalIsDark = true,
  onCycleTerminalAppearance,
}: StageProps) {
  const sessions = useSessions((state) => state.sessions);
  const activeId = useSessions((state) => state.activeId);
  const setStage = useUi((state) => state.setStage);
  const stage = useRef<HTMLElement>(null);
  const active = sessions.find((session) => session.id === activeId);

  useEffect(() => {
    const element = stage.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => {
      if (entry) setStage({ width: entry.contentRect.width, height: entry.contentRect.height });
    });
    observer.observe(element);
    return () => {
      observer.disconnect();
    };
  }, [setStage]);

  return (
    <main className="stage" ref={stage}>
      <HookBanner />
      <MigrationBanner />
      <UpdateBanner />
      {active ? (
        <>
          <SessionHeader
            session={active}
            appearance={terminalAppearance}
            isDark={terminalIsDark}
            onCycleAppearance={onCycleTerminalAppearance}
          />
          <SessionBanner session={active} />
        </>
      ) : (
        <div className="stage__titlebar" data-tauri-drag-region />
      )}
      <div className="stage__body">
        {sessions.length === 0 && <EmptyStage />}
        {sessions.map((session) => (
          <TerminalHost
            key={session.id}
            session={session}
            active={session.id === activeId}
            isDark={terminalIsDark}
          />
        ))}
      </div>
    </main>
  );
}
