/**
 * [INPUT]
 * - components/EmptyStage::EmptyStage (POS: 空状态引导)
 * - components/HookBanner::HookBanner (POS: 钩子横幅)
 * - components/SessionBanner::SessionBanner (POS: 会话提示条)
 * - components/SessionHeader::SessionHeader (POS: 会话标题栏)
 * - components/UpdateBanner::UpdateBanner (POS: 更新提示条)
 * - components/chat/ChatWorkspace::ChatWorkspace (POS: 原生对话工作区)
 * - state/prefs::UiAppearance (POS: 界面外观枚举)
 * - state/sessions::useSessions (POS: 会话状态)
 * [OUTPUT]
 * - Stage: 主区域
 * [POS] 舞台。右侧主区域：钩子与更新横幅、当前会话标题与状态提示，以及原生对话工作区；空时显示引导。
 */

import type { UiAppearance } from '../state/prefs';
import { useSessions } from '../state/sessions';
import { ChatWorkspace } from './chat/ChatWorkspace';
import { EmptyStage } from './EmptyStage';
import { HookBanner } from './HookBanner';
import { SessionBanner } from './SessionBanner';
import { SessionHeader } from './SessionHeader';
import { UpdateBanner } from './UpdateBanner';

interface StageProps {
  appearance?: UiAppearance;
  isDark?: boolean;
  onCycleAppearance?: () => void;
}

export function Stage({
  appearance = 'auto',
  isDark = true,
  onCycleAppearance,
}: StageProps) {
  const sessions = useSessions((state) => state.sessions);
  const activeId = useSessions((state) => state.activeId);
  const active = sessions.find((session) => session.id === activeId);

  return (
    <main className="stage">
      <HookBanner />
      <UpdateBanner />
      {active ? (
        <>
          <SessionHeader
            session={active}
            appearance={appearance}
            isDark={isDark}
            onCycleAppearance={onCycleAppearance}
          />
          <SessionBanner session={active} />
        </>
      ) : (
        <div className="stage__titlebar" data-tauri-drag-region />
      )}
      <div className="stage__body">
        {sessions.length === 0 && <EmptyStage />}
        {sessions.map((session) => (
          <ChatWorkspace key={session.id} session={session} active={session.id === activeId} />
        ))}
      </div>
    </main>
  );
}
