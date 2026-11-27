/**
 * [INPUT] 无项目内依赖
 * [OUTPUT]
 * - SearchMatch: 终端缓冲区内的匹配位置（行、起止列与长度）
 * - findBufferMatches: 在 xterm 缓冲区中查找全部匹配（支持宽字符列对齐）
 * [POS] 终端搜索。基于 xterm 活动缓冲区做大小写不敏感检索，精确换算中英文混排的单元格列宽。
 */

import type { IBufferLine, Terminal } from '@xterm/xterm';

export interface SearchMatch {
  row: number;
  col: number;
  length: number;
}

function buildCharToColumn(line: IBufferLine): number[] {
  const map: number[] = [0];
  let charPos = 0;
  const reusable = line.getCell(0);
  for (let col = 0; col < line.length; col += 1) {
    const cell = line.getCell(col, reusable);
    if (!cell) break;
    const width = cell.getWidth();
    if (width === 0) continue;
    const chars = cell.getChars();
    const step = chars.length > 0 ? chars.length : 1;
    for (let i = 0; i < step; i += 1) {
      charPos += 1;
      map[charPos] = col + width;
    }
  }
  return map;
}

export function findBufferMatches(terminal: Terminal, query: string): SearchMatch[] {
  const needle = query.trim().toLowerCase();
  if (needle === '') return [];
  const buffer = terminal.buffer.active;
  const matches: SearchMatch[] = [];

  for (let row = 0; row < buffer.length; row += 1) {
    const line = buffer.getLine(row);
    if (!line) continue;
    const text = line.translateToString(true);
    const lower = text.toLowerCase();
    let index = lower.indexOf(needle);
    if (index === -1) continue;

    const charToCol = buildCharToColumn(line);
    while (index !== -1) {
      const startCol = charToCol[index] ?? index;
      const endCol = charToCol[index + needle.length] ?? index + needle.length;
      if (endCol > startCol) {
        matches.push({ row, col: startCol, length: endCol - startCol });
      }
      index = lower.indexOf(needle, index + Math.max(1, needle.length));
    }
  }

  return matches;
}
