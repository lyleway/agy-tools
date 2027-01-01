/**
 * [INPUT]
 * - components/ui/Icon::Icon (POS: 图标)
 * - state/prefs::SIDE_RAIL_WIDTH (POS: 本地偏好)
 * [OUTPUT]
 * - SidePanel: 可收起、可调宽的两侧栏外壳
 * [POS] 侧栏外壳。会话栏与额度栏共用的列容器：标题栏与操作区、可收起为窄图标条的显隐控制、
 *       拖拽与方向键调宽的竖直分隔条，以及收起时提示后台活动的指示点。
 */

import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type MouseEvent as ReactMouseEvent,
  type ReactNode,
} from 'react';
import { SIDE_RAIL_WIDTH } from '../state/prefs';
import { Icon } from './ui/Icon';

interface SidePanelProps {
  side: 'left' | 'right';
  title: string;
  width: number;
  minWidth: number;
  maxWidth: number;
  collapsed?: boolean;
  onToggle?: () => void;
  onResize?: (width: number) => void;
  onResizeEnd?: (width: number) => void;
  onDraggingChange?: (dragging: boolean) => void;
  /** Controls shown in the header row before the collapse button. */
  tools?: ReactNode;
  /** Whether a quiet activity dot should sit on the collapsed rail. */
  activity?: boolean;
  children: ReactNode;
}

const KEYBOARD_STEP = 16;

export function SidePanel({
  side,
  title,
  width,
  minWidth,
  maxWidth,
  collapsed = false,
  onToggle,
  onResize,
  onResizeEnd,
  onDraggingChange,
  tools,
  activity = false,
  children,
}: SidePanelProps) {
  const [dragging, setDragging] = useState(false);
  const start = useRef({ x: 0, width });
  const dragWidth = useRef(width);
  const callbacks = useRef({ onResize, onResizeEnd, onDraggingChange });

  useEffect(() => {
    callbacks.current = { onResize, onResizeEnd, onDraggingChange };
  }, [onResize, onResizeEnd, onDraggingChange]);

  useEffect(() => {
    if (!dragging) return;
    const onMove = (event: MouseEvent) => {
      const delta = event.clientX - start.current.x;
      const next = start.current.width + (side === 'left' ? delta : -delta);
      dragWidth.current = next;
      callbacks.current.onResize?.(next);
    };
    const onUp = () => {
      setDragging(false);
      callbacks.current.onDraggingChange?.(false);
      callbacks.current.onResizeEnd?.(dragWidth.current);
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
    return () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
  }, [dragging, side]);

  const label = `${title}栏`;
  const toggleIcon = side === 'left' ? 'panelLeft' : 'panelRight';
  const drawnWidth = collapsed ? SIDE_RAIL_WIDTH : width;

  if (collapsed) {
    const expandLabel = `展开${label}`;
    const titleText = activity ? `${expandLabel}（后台正在更新）` : expandLabel;
    return (
      <aside
        className={`side-panel side-panel--${side} is-collapsed`}
        aria-label={title}
        style={{ width: drawnWidth }}
      >
        <div className="side-panel__clip">
          <button
            type="button"
            className="side-panel__rail-toggle"
            aria-label={expandLabel}
            aria-expanded={false}
            title={titleText}
            onClick={onToggle}
          >
            <Icon name={toggleIcon} size={16} />
            {activity && <span className="side-panel__activity" aria-hidden="true" />}
          </button>
        </div>
      </aside>
    );
  }

  const resizeByKeyboard = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
    event.preventDefault();
    const direction = event.key === 'ArrowRight' ? 1 : -1;
    const next = width + (side === 'left' ? direction : -direction) * KEYBOARD_STEP;
    onResize?.(next);
    onResizeEnd?.(next);
  };

  return (
    <aside
      className={`side-panel side-panel--${side}`}
      aria-label={title}
      style={{ width: drawnWidth }}
    >
      <div className="side-panel__clip">
        <div className="side-panel__head" data-tauri-drag-region>
          <span className="side-panel__title">{title}</span>
          {tools ? <div className="side-panel__tools">{tools}</div> : null}
          <button
            type="button"
            className="side-panel__toggle"
            aria-label={`收起${label}`}
            aria-expanded={true}
            title={`收起${label}`}
            onClick={onToggle}
          >
            <Icon name={toggleIcon} size={16} />
          </button>
        </div>
        <div className="side-panel__body">{children}</div>
      </div>
      <div
        className={`side-panel__resizer${dragging ? ' is-dragging' : ''}`}
        role="separator"
        aria-orientation="vertical"
        aria-label={`调整${label}宽度`}
        aria-valuemin={minWidth}
        aria-valuemax={maxWidth}
        aria-valuenow={Math.round(drawnWidth)}
        tabIndex={0}
        onKeyDown={resizeByKeyboard}
        onMouseDown={(event: ReactMouseEvent<HTMLDivElement>) => {
          event.preventDefault();
          start.current = { x: event.clientX, width: drawnWidth };
          dragWidth.current = drawnWidth;
          setDragging(true);
          callbacks.current.onDraggingChange?.(true);
        }}
      />
    </aside>
  );
}
