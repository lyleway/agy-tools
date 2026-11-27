/**
 * [INPUT]
 * - components/ui/Icon::Icon (POS: 图标)
 * [OUTPUT]
 * - ThinkingBlock: 可折叠的思考过程展示块
 * [POS] 思考过程卡片。默认可在流式阶段展开、完成后保持紧凑可折叠，展示模型推理过程。
 */

import { memo, useState } from 'react';
import { Icon } from '../ui/Icon';

interface ThinkingBlockProps {
  text: string;
  streaming: boolean;
}

export const ThinkingBlock = memo(function ThinkingBlock({ text, streaming }: ThinkingBlockProps) {
  const [expanded, setExpanded] = useState(streaming);
  if (!text.trim()) return null;

  return (
    <div className={`thinking-block${streaming ? ' is-streaming' : ''}`}>
      <button
        type="button"
        className="thinking-block__toggle"
        aria-expanded={expanded}
        onClick={() => { setExpanded((prev) => !prev); }}
      >
        <span className={`thinking-block__chevron${expanded ? ' is-open' : ''}`}>
          <Icon name="chevron" size={12} />
        </span>
        <span className="thinking-block__label">{streaming ? '正在思考…' : '思考过程'}</span>
        {streaming && <span className="thinking-block__pulse" aria-hidden="true" />}
      </button>
      {expanded && <div className="thinking-block__body">{text}</div>}
    </div>
  );
});
