/**
 * [INPUT]
 * - bridge::loadBridge (POS: 后端桥入口)
 * - components/BootScreen::BootScreen (POS: 启动画面)
 * - components/DialogHost::DialogHost (POS: 对话框宿主)
 * - components/Sidebar::Sidebar (POS: 侧栏)
 * - components/Stage::Stage (POS: 舞台)
 * - components/ui/Toasts::Toasts (POS: 轻提示列表)
 * - platform/env::isMacOS, isPrimaryMod (POS: 前端平台工具)
 * - platform/swappedClicks::repairSwappedClicks (POS: 触控板点击修复)
 * - state/prefs::clampSidebarWidth, loadSidebarWidth, loadTerminalAppearance,
 *   loadTerminalFontSize, saveSidebarWidth, saveTerminalAppearance, saveTerminalFontSize (POS: 本地偏好)
 * - state/sessions::useSessions (POS: 会话状态)
 * - state/ui::useUi (POS: 界面状态)
 * - state/wiring::boot, connect, startQuotaTimer (POS: 后端接线)
 * - terminal/managed::setAllTerminalsFontSize, setAllTerminalsTheme, terminalOf (POS: 托管终端)
 * - terminal/theme::clampTerminalFontSize, resolveTerminalTheme, systemPrefersDark,
 *   TERMINAL_FONT_SIZE, TerminalAppearance (POS: 终端外观)
 * [OUTPUT]
 * - App: 应用根组件
 * [POS] 应用根组件。按启动状态显示启动画面或主界面（侧栏、舞台、对话框、提示条），并接上后端事件、
 *       额度定时器、⌘1…⌘9 会话快捷键、终端字号/外观控制与弹窗关闭回焦。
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
import {
  clampSidebarWidth,
  loadSidebarWidth,
  loadTerminalAppearance,
  loadTerminalFontSize,
  saveSidebarWidth,
  saveTerminalAppearance,
  saveTerminalFontSize,
} from './state/prefs';
import { useSessions } from './state/sessions';
import { useUi } from './state/ui';
import { boot, connect, startQuotaTimer, startUpdateTimer } from './state/wiring';
import { setAllTerminalsFontSize, setAllTerminalsTheme, terminalOf } from './terminal/managed';
import {
  clampTerminalFontSize,
  resolveTerminalTheme,
  systemPrefersDark,
  TERMINAL_FONT_SIZE,
  type TerminalAppearance,
} from './terminal/theme';

const APPEARANCE_ORDER: readonly TerminalAppearance[] = ['auto', 'dark', 'light'];

/** Mod+1 … Mod+9 jump to the n-th session; Mod++/Mod+-/Mod+0 adjust terminal font size. */
function useShortcuts(
  fontSize: number,
  onFontSizeChange: (next: number) => void,
): void {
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
      if (useUi.getState().dialogs.length > 0 || useSessions.getState().activeId === null) return;
      if (event.key === '=' || event.key === '+') {
        event.preventDefault();
        onFontSizeChange(clampTerminalFontSize(fontSize + 1));
      } else if (event.key === '-' && !event.shiftKey) {
        event.preventDefault();
        onFontSizeChange(clampTerminalFontSize(fontSize - 1));
      } else if (event.key === '0' && !event.shiftKey) {
        event.preventDefault();
        onFontSizeChange(TERMINAL_FONT_SIZE);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [fontSize, onFontSizeChange]);
}

function useSystemPrefersDark(): boolean {
  const [dark, setDark] = useState(systemPrefersDark);
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return;
    const query = window.matchMedia('(prefers-color-scheme: dark)');
    const update = () => {
      setDark(systemPrefersDark());
    };
    query.addEventListener('change', update);
    return () => {
      query.removeEventListener('change', update);
    };
  }, []);
  return dark;
}

function useRefocusTerminalOnDialogClose(): void {
  const dialogCount = useUi((state) => state.dialogs.length);
  const previousCount = useRef(dialogCount);
  useEffect(() => {
    if (previousCount.current > 0 && dialogCount === 0) {
      const activeId = useSessions.getState().activeId;
      if (activeId) terminalOf(activeId)?.focus();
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
  const [sidebarWidth, setSidebarWidth] = useState(loadSidebarWidth);
  const [appearance, setAppearance] = useState(loadTerminalAppearance);
  const [fontSize, setFontSize] = useState(loadTerminalFontSize);
  const systemDark = useSystemPrefersDark();
  const { theme, isDark } = resolveTerminalTheme(appearance, systemDark);

  useEffect(() => {
    setAllTerminalsTheme(theme);
  }, [theme]);

  const applyFontSize = (next: number) => {
    setFontSize(next);
    saveTerminalFontSize(next);
    setAllTerminalsFontSize(next);
  };

  const cycleAppearance = () => {
    const next = APPEARANCE_ORDER[(APPEARANCE_ORDER.indexOf(appearance) + 1) % APPEARANCE_ORDER.length] ?? 'auto';
    setAppearance(next);
    saveTerminalAppearance(next);
  };

  useBackend();
  useShortcuts(fontSize, applyFontSize);
  useRefocusTerminalOnDialogClose();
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
        <Stage
          terminalAppearance={appearance}
          terminalIsDark={isDark}
          onCycleTerminalAppearance={cycleAppearance}
        />
      </div>
      <DialogHost />
      <Toasts />
    </>
  );
}
