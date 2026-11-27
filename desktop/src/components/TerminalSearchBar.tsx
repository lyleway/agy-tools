/**
 * [INPUT]
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - terminal/managed::terminalOf (POS: 托管终端)
 * [OUTPUT]
 * - TerminalSearchBar: 终端内联查找条
 * [POS] 终端查找条。悬浮于终端右上角，支持关键字检索、上下匹配跳转与 Esc 归还焦点。
 */

import { useEffect, useRef, useState } from 'react';
import { terminalOf } from '../terminal/managed';
import { Button } from './ui/Button';
import { Icon } from './ui/Icon';

interface TerminalSearchBarProps {
  sessionId: string;
  onClose: () => void;
}

export function TerminalSearchBar({ sessionId, onClose }: TerminalSearchBarProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState('');
  const [matchState, setMatchState] = useState<{ total: number; index: number }>({ total: 0, index: 0 });

  useEffect(() => {
    inputRef.current?.focus();
    inputRef.current?.select();
  }, []);

  const search = (nextQuery: string, step?: 1 | -1) => {
    const terminal = terminalOf(sessionId);
    if (!terminal) return;
    const matches = terminal.findMatches(nextQuery);
    if (matches.length === 0) {
      terminal.clearSelection();
      setMatchState({ total: 0, index: 0 });
      return;
    }
    const nextIndex =
      step === undefined
        ? matches.length - 1
        : (matchState.index + step + matches.length) % matches.length;
    const target = matches[nextIndex];
    if (target) terminal.selectMatch(target);
    setMatchState({ total: matches.length, index: nextIndex });
  };

  const close = () => {
    terminalOf(sessionId)?.clearSelection();
    onClose();
  };

  const countText =
    query.trim() === ''
      ? ''
      : matchState.total === 0
        ? '无匹配'
        : `${String(matchState.index + 1)}/${String(matchState.total)}`;

  return (
    <div
      className="term-search"
      role="search"
      aria-label="在终端中查找"
      onKeyDown={(event) => {
        if (event.key === 'Escape') {
          event.preventDefault();
          event.stopPropagation();
          close();
        }
      }}
    >
      <Icon name="search" size={13} />
      <input
        ref={inputRef}
        className="term-search__input"
        value={query}
        placeholder="查找终端输出…"
        aria-label="查找关键字"
        onChange={(event) => {
          const next = event.target.value;
          setQuery(next);
          search(next);
        }}
        onKeyDown={(event) => {
          if (event.key === 'Enter') {
            event.preventDefault();
            search(query, event.shiftKey ? -1 : 1);
          }
        }}
      />
      {countText !== '' && <span className="term-search__count">{countText}</span>}
      <Button
        variant="ghost"
        small
        aria-label="上一个匹配"
        disabled={matchState.total === 0}
        icon={<Icon name="chevron" size={12} />}
        className="term-search__prev"
        onClick={() => {
          search(query, -1);
        }}
      />
      <Button
        variant="ghost"
        small
        aria-label="下一个匹配"
        disabled={matchState.total === 0}
        icon={<Icon name="chevron" size={12} />}
        className="term-search__next"
        onClick={() => {
          search(query, 1);
        }}
      />
      <Button
        variant="ghost"
        small
        aria-label="关闭查找"
        icon={<Icon name="x" size={12} />}
        onClick={close}
      />
    </div>
  );
}
