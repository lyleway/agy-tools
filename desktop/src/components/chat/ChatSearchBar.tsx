/**
 * [INPUT]
 * - components/ui/Icon::Icon (POS: 图标)
 * [OUTPUT]
 * - ChatSearchBar: 会话内容快捷键查找浮条
 * [POS] 聊天搜索栏。⌘F 打开后检索时间线匹配项、跳转上下结果，Esc 关闭并归还焦点。
 */

import { useEffect, useRef } from 'react';
import { Icon } from '../ui/Icon';

interface ChatSearchBarProps {
  open: boolean;
  query: string;
  matchCount: number;
  activeMatch: number;
  onQueryChange: (query: string) => void;
  onStep: (delta: 1 | -1) => void;
  onClose: () => void;
}

export function ChatSearchBar({
  open,
  query,
  matchCount,
  activeMatch,
  onQueryChange,
  onStep,
  onClose,
}: ChatSearchBarProps) {
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (open) {
      inputRef.current?.focus();
      inputRef.current?.select();
    }
  }, [open]);

  if (!open) return null;

  const counterText =
    query === ''
      ? ''
      : matchCount === 0
        ? '0 项'
        : `${String(activeMatch + 1)} / ${String(matchCount)}`;

  return (
    <div className="chat-search" role="search" aria-label="在对话中查找">
      <Icon name="search" size={13} />
      <input
        ref={inputRef}
        className="chat-search__input"
        type="text"
        value={query}
        placeholder="查找对话内容…"
        aria-label="查找对话内容"
        onChange={(e) => { onQueryChange(e.target.value); }}
        onKeyDown={(e) => {
          if (e.key === 'Escape') {
            e.preventDefault();
            onClose();
          } else if (e.key === 'Enter') {
            e.preventDefault();
            onStep(e.shiftKey ? -1 : 1);
          }
        }}
      />
      {counterText && <span className="chat-search__count">{counterText}</span>}
      <button
        type="button"
        className="chat-search__btn"
        aria-label="上一个匹配"
        disabled={matchCount === 0}
        onClick={() => { onStep(-1); }}
      >
        <Icon name="chevron" size={12} />
      </button>
      <button
        type="button"
        className="chat-search__btn chat-search__btn--down"
        aria-label="下一个匹配"
        disabled={matchCount === 0}
        onClick={() => { onStep(1); }}
      >
        <Icon name="chevron" size={12} />
      </button>
      <button type="button" className="chat-search__btn" aria-label="关闭查找" onClick={onClose}>
        <Icon name="x" size={12} />
      </button>
    </div>
  );
}
