/**
 * [INPUT]
 * - bridge::loadBridge (POS: 后端桥入口)
 * - components/BootScreen::BootScreen (POS: 启动画面)
 * - components/DialogHost::DialogHost (POS: 对话框宿主)
 * - components/Sidebar::Sidebar (POS: 侧栏)
 * - components/Stage::Stage (POS: 舞台)
 * - components/ui/Toasts::Toasts (POS: 轻提示列表)
 * - platform/swappedClicks::repairSwappedClicks (POS: 触控板点击修复)
 * - state/prefs::clampSidebarWidth, loadSidebarWidth, saveSidebarWidth (POS: 侧栏偏好)
 * - state/sessions::useSessions (POS: 会话状态)
 * - state/ui::useUi (POS: 界面外观、字号与对话框状态)
 * - state/wiring::boot, connect, startQuotaTimer, startUpdateTimer (POS: 后端接线)
 * [OUTPUT]
 * - App: 应用根组件
 * [POS] 应用根组件。按启动状态显示启动画面或主界面（侧栏、舞台、对话框、提示条），并接上后端事件、
 *       额度与更新定时器、⌘1…⌘9 会话快捷键、聊天字号/外观控制与弹窗关闭回焦。
 */

import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { loadBridge } from './bridge';
import { BootScreen } from './components/BootScreen';
import { DialogHost } from './components/DialogHost';
import { Sidebar } from './components/Sidebar';
import { Stage } from './components/Stage';
import { Toasts } from './components/ui/Toasts';
import { isMacOS, isPrimaryMod } from './platform/env';
import { repairSwappedClicks } from './platform/swappedClicks';
import { clampSidebarWidth, loadSidebarWidth, saveSidebarWidth } from './state/prefs';
import { useSessions } from './state/sessions';
import { useUi } from './state/ui';
import { boot, connect, startQuotaTimer, startUpdateTimer } from './state/wiring';

function readSystemDark(): boolean {
  if (typeof window.matchMedia !== 'function') return true;
  return window.matchMedia('(prefers-color-scheme: dark)').matches;
}

/** Mod+1 … Mod+9 jump to the n-th session; Mod++/Mod+-/Mod+0 scale chat font size. */
function useShortcuts(): void {
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (!isPrimaryMod(event)) return;
      if (!event.shiftKey && /^[1-9]$/.test(event.key)) {
        const { sessions, activate } = useSessions.getState();
        const target = sessions[Number(event.key) - 1];
        if (target) {
          event.preventDefault();
          activate(target.id);
        }
        return;
      }
      const ui = useUi.getState();
      if (ui.dialogs.length > 0 || useSessions.getState().activeId === null) return;
      if (event.key === '=' || event.key === '+') {
        event.preventDefault();
        ui.stepChatFontSize(1);
      } else if (event.key === '-' && !event.shiftKey) {
        event.preventDefault();
        ui.stepChatFontSize(-1);
      } else if (event.key === '0' && !event.shiftKey) {
        event.preventDefault();
        ui.resetChatFontSize();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
    };
  }, []);
}

function useSystemPrefersDark(): boolean {
  const [dark, setDark] = useState(readSystemDark);
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return;
    const query = window.matchMedia('(prefers-color-scheme: dark)');
    const update = () => {
      setDark(readSystemDark());
    };
    query.addEventListener('change', update);
    return () => {
      query.removeEventListener('change', update);
    };
  }, []);
  return dark;
}

function useRefocusComposerOnDialogClose(): void {
  const dialogCount = useUi((state) => state.dialogs.length);
  const previousCount = useRef(dialogCount);
  useEffect(() => {
    if (previousCount.current > 0 && dialogCount === 0) {
      const composer = document.querySelector<HTMLTextAreaElement>(
        '.chat-workspace.is-active .composer-textarea',
      );
      if (composer && !composer.disabled) composer.focus();
    }
    previousCount.current = dialogCount;
  }, [dialogCount]);
}

function useSwappedClickRepair(): void {
  useEffect(() => repairSwappedClicks(document), []);
}

function useBackend(): void {
  useEffect(() => {
    let stopped = false;
    const cleanups: (() => void)[] = [];
    void loadBridge().then(async (bridge) => {
      if (stopped) return;
      cleanups.push(connect(bridge), startQuotaTimer(), startUpdateTimer(bridge));
      await boot(bridge);
    });
    return () => {
      stopped = true;
      cleanups.forEach((cleanup) => {
        cleanup();
      });
    };
  }, []);
}

export function App() {
  const state = useUi((ui) => ui.boot);
  const appearance = useUi((ui) => ui.appearance);
  const chatFontSize = useUi((ui) => ui.chatFontSize);
  const cycleAppearance = useUi((ui) => ui.cycleAppearance);
  const [sidebarWidth, setSidebarWidth] = useState(loadSidebarWidth);
  const systemDark = useSystemPrefersDark();
  const isDark = appearance === 'dark' || (appearance === 'auto' && systemDark);

  useEffect(() => {
    const root = document.documentElement;
    if (appearance === 'auto') delete root.dataset.appearance;
    else root.dataset.appearance = appearance;
  }, [appearance]);

  useEffect(() => {
    document.documentElement.style.setProperty('--chat-font-size', `${String(chatFontSize)}px`);
  }, [chatFontSize]);

  useBackend();
  useShortcuts();
  useRefocusComposerOnDialogClose();
  useSwappedClickRepair();

  if (state.phase !== 'ready') return <BootScreen state={state} />;
  return (
    <>
      <div
        className={isMacOS() ? 'app' : 'app app--windows'}
        style={{ '--sidebar-width': `${String(sidebarWidth)}px` } as CSSProperties}
      >
        <Sidebar
          width={sidebarWidth}
          onResize={(next) => {
            setSidebarWidth(clampSidebarWidth(next));
          }}
          onResizeEnd={(finalWidth) => {
            const clamped = clampSidebarWidth(finalWidth);
            setSidebarWidth(clamped);
            saveSidebarWidth(clamped);
          }}
        />
        <Stage appearance={appearance} isDark={isDark} onCycleAppearance={cycleAppearance} />
      </div>
      <DialogHost />
      <Toasts />
    </>
  );
}
