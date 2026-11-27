/**
 * The terminal's size in characters, estimated before its first layout so the session can
 * start at (almost) the right size.
 *
 * [INPUT]
 * - terminal/theme::TERMINAL_FONT, TERMINAL_FONT_SIZE, TERMINAL_LINE_HEIGHT (POS: 终端外观)
 * [OUTPUT]
 * - estimateGrid: 估算行列数
 * - Grid / Box: 行列与像素尺寸
 * [POS] 终端尺寸估算。在首次布局之前估算终端的字符行列，让会话以接近正确的尺寸启动。
 */

import { TERMINAL_FONT, TERMINAL_FONT_SIZE, TERMINAL_LINE_HEIGHT } from './theme';

export interface Grid {
  cols: number;
  rows: number;
}

export interface Box {
  width: number;
  height: number;
}

const DEFAULT_GRID: Grid = { cols: 120, rows: 32 };
const MIN_GRID: Grid = { cols: 40, rows: 10 };
/** Space the terminal's pane gives up around it (outer margin, frame padding and header). */
const PADDING = { x: 48, y: 100 };

function measureCell(fontSize: number): Box {
  const height = Math.ceil(fontSize * TERMINAL_LINE_HEIGHT);
  const context = document.createElement('canvas').getContext('2d');
  if (!context) return { width: fontSize * 0.6, height };
  context.font = `${String(fontSize)}px ${TERMINAL_FONT}`;
  const width = context.measureText('W').width;
  return width > 0 ? { width, height } : { width: fontSize * 0.6, height };
}

export function estimateGrid(pane: Box | null, fontSize = TERMINAL_FONT_SIZE): Grid {
  if (pane === null || pane.width <= 0 || pane.height <= 0) return DEFAULT_GRID;
  const cell = measureCell(fontSize);
  return {
    cols: Math.max(MIN_GRID.cols, Math.floor((pane.width - PADDING.x) / cell.width)),
    rows: Math.max(MIN_GRID.rows, Math.floor((pane.height - PADDING.y) / cell.height)),
  };
}
