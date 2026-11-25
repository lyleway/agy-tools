/**
 * [INPUT]
 * - components/chat/DiffView::DiffView (POS: 代码差异对比)
 * - components/ui/Icon::Icon (POS: 图标)
 * - components/ui/Spinner::Spinner (POS: 旋转加载指示器)
 * - domain/acp::ToolCallRecord (POS: 工具调用记录)
 * [OUTPUT]
 * - ToolCallCard: 可折叠的工具调用与文件改动卡片
 * [POS] 工具执行卡片。以可展开面板展示命令、文件定位、Diff 与文本输出。
 */

import { memo, useState } from 'react';
import type { ToolCallRecord } from '../../domain/acp';
import { Icon } from '../ui/Icon';
import { Spinner } from '../ui/Spinner';
import { DiffView } from './DiffView';

const STATUS_LABEL: Record<ToolCallRecord['status'], string> = {
  pending: '等待执行',
  in_progress: '执行中',
  completed: '已完成',
  failed: '失败',
};

export const ToolCallCard = memo(function ToolCallCard({
  toolCall,
}: {
  toolCall: ToolCallRecord;
}) {
  const hasDiff = toolCall.content.some((block) => block.type === 'diff');
  const autoExpand = hasDiff || toolCall.status === 'failed';
  const [manualExpanded, setManualExpanded] = useState<boolean | null>(null);
  const expanded = manualExpanded ?? autoExpand;
  const hasBody =
    toolCall.content.length > 0 || Boolean(toolCall.rawInput) || Boolean(toolCall.rawOutput);

  return (
    <div className={`tool-card tool-card--${toolCall.status}`}>
      <button
        type="button"
        className="tool-card__head"
        disabled={!hasBody}
        aria-expanded={expanded}
        onClick={() => {
          if (hasBody) setManualExpanded((prev) => !(prev ?? autoExpand));
        }}
      >
        <span className="tool-card__status-icon">
          {toolCall.status === 'in_progress' || toolCall.status === 'pending' ? (
            <Spinner />
          ) : toolCall.status === 'failed' ? (
            <Icon name="alert" size={13} />
          ) : (
            <Icon name="check" size={13} />
          )}
        </span>
        <span className="tool-card__title">{toolCall.title}</span>
        {toolCall.locations.length > 0 && (
          <span className="tool-card__locs">
            {toolCall.locations.slice(0, 2).map((loc, idx) => (
              <span key={idx} className="tool-card__loc">
                {loc.path}
                {loc.line !== undefined ? `:${String(loc.line)}` : ''}
              </span>
            ))}
          </span>
        )}
        <span className="tool-card__badge">{STATUS_LABEL[toolCall.status]}</span>
        {hasBody && (
          <span className={`tool-card__chevron${expanded ? ' is-open' : ''}`}>
            <Icon name="chevron" size={12} />
          </span>
        )}
      </button>

      {expanded && hasBody && (
        <div className="tool-card__body">
          {toolCall.content.map((block, idx) =>
            block.type === 'diff' ? (
              <DiffView key={idx} diff={block} />
            ) : (
              <pre key={idx} className="tool-card__pre">
                {block.text}
              </pre>
            ),
          )}
          {toolCall.rawInput && (
            <details className="tool-card__details">
              <summary>输入参数</summary>
              <pre className="tool-card__pre">{toolCall.rawInput}</pre>
            </details>
          )}
          {toolCall.rawOutput && (
            <details className="tool-card__details" open={toolCall.status === 'failed'}>
              <summary>输出详情</summary>
              <pre className="tool-card__pre">{toolCall.rawOutput}</pre>
            </details>
          )}
        </div>
      )}
    </div>
  );
});
