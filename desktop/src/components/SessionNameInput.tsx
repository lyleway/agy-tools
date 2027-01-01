/**
 * [INPUT]
 * - domain/session::SESSION_NAME_MAX (POS: 会话状态语义)
 * [OUTPUT]
 * - SessionNameInput: 会话名称行内输入框，提供提交、取消、失焦保存与按码点截断的长度上限
 * [POS] 会话重命名。侧栏与会话标题栏共用的行内输入框：回车或失焦保存，Esc 取消；
 *       回车走表单提交，输入法组词期间不响应回车与 Esc，不打断组词。
 */

import { useRef, useState } from 'react';
import { SESSION_NAME_MAX } from '../domain/session';

interface SessionNameInputProps {
  /** The name shown now; pressing Enter without changing it saves nothing. */
  value: string;
  className?: string;
  onCommit: (name: string) => void;
  onCancel: () => void;
}

export function SessionNameInput({ value, className, onCommit, onCancel }: SessionNameInputProps) {
  const [draft, setDraft] = useState(value);
  const finished = useRef(false);
  const composing = useRef(false);

  const finish = (commit: boolean) => {
    if (finished.current) return;
    finished.current = true;
    const name = draft.trim();
    if (!commit || name === value.trim()) {
      onCancel();
      return;
    }
    onCommit(name);
  };

  return (
    <form
      className={`session-name-form${className ? ` ${className}` : ''}`}
      onSubmit={(event) => {
        event.preventDefault();
        if (composing.current) return;
        finish(true);
      }}
    >
      <input
        className="input"
        aria-label="会话名称"
        value={draft}
        autoFocus
        spellCheck={false}
        autoComplete="off"
        onFocus={(event) => {
          event.currentTarget.select();
        }}
        onChange={(event) => {
          // HTML maxLength counts UTF-16 code units; cap by code points so emoji count like other characters.
          setDraft(Array.from(event.target.value).slice(0, SESSION_NAME_MAX).join(''));
        }}
        onCompositionStart={() => {
          composing.current = true;
        }}
        onCompositionEnd={() => {
          composing.current = false;
        }}
        onBlur={() => {
          finish(true);
        }}
        onKeyDown={(event) => {
          if (composing.current || event.nativeEvent.isComposing) return;
          if (event.key !== 'Escape') return;
          event.preventDefault();
          event.stopPropagation();
          finish(false);
        }}
      />
    </form>
  );
}
