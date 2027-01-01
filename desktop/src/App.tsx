/**
 * [INPUT]
 * - bridge::loadBridge (POS: 后端桥入口)
 * - components/AccountsPanel::AccountsPanel (POS: 额度栏)
 * - components/BootScreen::BootScreen (POS: 启动画面)
 * - components/DialogHost::DialogHost (POS: 对话框宿主)
 * - components/Sidebar::Sidebar (POS: 会话栏)
 * - components/Stage::Stage (POS: 主工作台)
 * - components/ui/Toasts::Toasts (POS: 轻提示列表)
 * - platform/env::isMacOS, isPrimaryMod (POS: 前端平台工具)
 * - platform/swappedClicks::repairSwappedClicks (POS: 触控板点击修复)
 * - state/prefs::fitColumns, fitQuotaWidth, fitSidebarWidth, loadQuotaCollapsed, loadQuotaWidth,
 *   loadSidebarCollapsed, loadSidebarWidth, loadTerminalAppearance, loadTerminalFontSize,
 *   saveQuotaCollapsed, saveQuotaWidth, saveSidebarCollapsed, saveSidebarWidth, saveTerminalAppearance,
 *   saveTerminalFontSize (POS: 本地偏好)
 * - state/sessions::useSessions (POS: 会话状态)
 * - state/ui::useUi (POS: 界面状态)
 * - state/wiring::boot, connect, startQuotaTimer, startUpdateTimer (POS: 后端接线)
 * - terminal/managed::setAllTerminalsFontSize, setAllTerminalsTheme, terminalOf (POS: 托管终端)
 * - terminal/theme::clampTerminalFontSize, resolveTerminalTheme, systemPrefersDark,
 *   TERMINAL_FONT_SIZE, TerminalAppearance (POS: 终端外观)
 * [OUTPUT]
 * - App: 应用根组件
 * [POS] 应用根组件。按启动状态显示启动画面或三栏主界面（会话栏、CLI 工作台、额度栏、对话框、提示条）：
 *       两侧栏各自显隐、调宽并记住选择，窗口过窄或窗口变化时保证工作台的最小宽度；同时接上后端事件、
 *       额度定时器、⌘1…⌘9 会话快捷键、终端字号/外观控制、弹窗关闭回焦，并屏蔽终端与输入框之外的
 *       WebView 默认右键菜单。
 */

import { useEffect, useRef, useState } from 'react';
import { loadBridge } from './bridge';
import { AccountsPanel } from './components/AccountsPanel';
import { BootScreen } from './components/BootScreen';
import { DialogHost } from './components/DialogHost';
import { Sidebar } from './components/Sidebar';
import { Stage } from './components/Stage';
import { Toasts } from './components/ui/Toasts';
import { isMacOS, isPrimaryMod } from './platform/env';
import { repairSwappedClicks } from './platform/swappedClicks';
import {
  fitColumns,
  fitQuotaWidth,
  fitSidebarWidth,
  loadQuotaCollapsed,
  loadQuotaWidth,
  loadSidebarCollapsed,
  loadSidebarWidth,
  loadTerminalAppearance,
  loadTerminalFontSize,
  saveQuotaCollapsed,
  saveQuotaWidth,
  saveSidebarCollapsed,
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

/** Keep WebView's default menu (with Reload) off non-input surfaces; terminal has its own menu. */
function useAppContextMenu(): void {
  useEffect(() => {
    const onContextMenu = (event: MouseEvent) => {
      const target = event.target;
      if (!(target instanceof Element)) return;
      if (
        target.closest(
          'input, textarea, [contenteditable="true"], .terminal-host__screen, .session-menu',
        )
      ) {
        return;
      }
      if ((window.getSelection()?.toString() ?? '') !== '') return;
      event.preventDefault();
    };
    window.addEventListener('contextmenu', onContextMenu);
    return () => {
      window.removeEventListener('contextmenu', onContextMenu);
    };
  }, []);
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
  const [quotaWidth, setQuotaWidth] = useState(loadQuotaWidth);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(loadSidebarCollapsed);
  const [quotaCollapsed, setQuotaCollapsed] = useState(loadQuotaCollapsed);
  const [windowWidth, setWindowWidth] = useState(() => window.innerWidth);
  const [resizing, setResizing] = useState(false);
  const [appearance, setAppearance] = useState(loadTerminalAppearance);
  const [fontSize, setFontSize] = useState(loadTerminalFontSize);
  const systemDark = useSystemPrefersDark();
  const { theme, isDark } = resolveTerminalTheme(appearance, systemDark);

  useEffect(() => {
    setAllTerminalsTheme(theme);
  }, [theme]);

  useEffect(() => {
    const onResize = () => {
      setWindowWidth(window.innerWidth);
    };
    window.addEventListener('resize', onResize);
    return () => {
      window.removeEventListener('resize', onResize);
    };
  }, []);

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
  useAppContextMenu();

  if (state.phase !== 'ready') return <BootScreen state={state} />;

  const columns = fitColumns(windowWidth, sidebarWidth, quotaWidth, sidebarCollapsed, quotaCollapsed);
  const toggleSidebar = () => {
    const next = !sidebarCollapsed;
    setSidebarCollapsed(next);
    saveSidebarCollapsed(next);
  };
  const toggleQuota = () => {
    const next = !quotaCollapsed;
    setQuotaCollapsed(next);
    saveQuotaCollapsed(next);
  };
  const resizeSidebar = (next: number) => {
    setSidebarWidth(fitSidebarWidth(windowWidth, next, columns.right, quotaCollapsed));
  };
  const finishSidebarResize = (next: number) => {
    const clamped = fitSidebarWidth(windowWidth, next, columns.right, quotaCollapsed);
    setSidebarWidth(clamped);
    saveSidebarWidth(clamped);
  };
  const resizeQuota = (next: number) => {
    setQuotaWidth(fitQuotaWidth(windowWidth, next, columns.left, sidebarCollapsed));
  };
  const finishQuotaResize = (next: number) => {
    const clamped = fitQuotaWidth(windowWidth, next, columns.left, sidebarCollapsed);
    setQuotaWidth(clamped);
    saveQuotaWidth(clamped);
  };
  const appClass = [
    'app',
    isMacOS() ? 'app--mac' : 'app--windows',
    sidebarCollapsed ? 'is-left-collapsed' : '',
    quotaCollapsed ? 'is-right-collapsed' : '',
    resizing ? 'is-resizing' : '',
  ]
    .filter(Boolean)
    .join(' ');
  return (
    <>
      <div className={appClass}>
        <Sidebar
          width={columns.left}
          collapsed={sidebarCollapsed}
          onToggle={toggleSidebar}
          onResize={resizeSidebar}
          onResizeEnd={finishSidebarResize}
          onDraggingChange={setResizing}
        />
        <Stage
          terminalAppearance={appearance}
          terminalIsDark={isDark}
          onCycleTerminalAppearance={cycleAppearance}
        />
        <AccountsPanel
          width={columns.right}
          collapsed={quotaCollapsed}
          onToggle={toggleQuota}
          onResize={resizeQuota}
          onResizeEnd={finishQuotaResize}
          onDraggingChange={setResizing}
        />
      </div>
      <DialogHost />
      <Toasts />
    </>
  );
}
