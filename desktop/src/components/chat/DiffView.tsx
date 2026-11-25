/**
 * [INPUT]
 * - domain/acp::ToolCallContentBlock (POS: 工具 Diff 块结构)
 * [OUTPUT]
 * - DiffView: 文件修改对比视图（支持增删行着色与行前缀）
 * [POS] 代码 Diff 视图。纯算法计算旧新文本逐行差异并在聊天卡片里高亮展示。
 */

import { memo, useMemo } from 'react';
import type { ToolCallContentBlock } from '../../domain/acp';

interface DiffLine {
  kind: 'context' | 'add' | 'del';
  text: string;
}

const MAX_LCS_CELLS = 40_000;

function computeLineDiff(oldText: string, newText: string): DiffLine[] {
  const a = oldText.split('\n');
  const b = newText.split('\n');

  if (a.length * b.length > MAX_LCS_CELLS) {
    return [
      ...a.map<DiffLine>((text) => ({ kind: 'del', text })),
      ...b.map<DiffLine>((text) => ({ kind: 'add', text })),
    ];
  }

  const m = a.length;
  const n = b.length;
  const dp: Uint16Array[] = Array.from({ length: m + 1 }, () => new Uint16Array(n + 1));

  for (let i = m - 1; i >= 0; i--) {
    const row = dp[i];
    const nextRow = dp[i + 1];
    if (!row || !nextRow) continue;
    for (let j = n - 1; j >= 0; j--) {
      if (a[i] === b[j]) {
        row[j] = (nextRow[j + 1] ?? 0) + 1;
      } else {
        row[j] = Math.max(nextRow[j] ?? 0, row[j + 1] ?? 0);
      }
    }
  }

  const out: DiffLine[] = [];
  let i = 0;
  let j = 0;
  while (i < m && j < n) {
    if (a[i] === b[j]) {
      out.push({ kind: 'context', text: a[i] ?? '' });
      i++;
      j++;
    } else if ((dp[i + 1]?.[j] ?? 0) >= (dp[i]?.[j + 1] ?? 0)) {
      out.push({ kind: 'del', text: a[i] ?? '' });
      i++;
    } else {
      out.push({ kind: 'add', text: b[j] ?? '' });
      j++;
    }
  }
  while (i < m) {
    out.push({ kind: 'del', text: a[i] ?? '' });
    i++;
  }
  while (j < n) {
    out.push({ kind: 'add', text: b[j] ?? '' });
    j++;
  }
  return out;
}

export const DiffView = memo(function DiffView({
  diff,
}: {
  diff: Extract<ToolCallContentBlock, { type: 'diff' }>;
}) {
  const lines = useMemo<DiffLine[]>(
    () =>
      diff.oldText === undefined
        ? diff.newText.split('\n').map((text) => ({ kind: 'add', text }))
        : computeLineDiff(diff.oldText, diff.newText),
    [diff.oldText, diff.newText],
  );

  return (
    <div className="diff-card">
      {diff.path && <div className="diff-card__path">{diff.path}</div>}
      <pre className="diff-card__pre">
        {lines.map((line, idx) => (
          <div key={idx} className={`diff-line diff-line--${line.kind}`}>
            <span className="diff-line__sign">
              {line.kind === 'add' ? '+' : line.kind === 'del' ? '-' : ' '}
            </span>
            <span className="diff-line__text">{line.text || ' '}</span>
          </div>
        ))}
      </pre>
    </div>
  );
});
