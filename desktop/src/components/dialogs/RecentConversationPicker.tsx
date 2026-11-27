/**
 * [INPUT]
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/format::ageLabel, folderName (POS: 文案格式化)
 * - domain/types::RecentConversation (POS: 领域类型)
 * [OUTPUT]
 * - RecentConversationPicker: 历史对话选择器
 * [POS] 历史对话选择器。在新建会话对话框里列出最近的历史对话供搜索与续接。
 */

import { useMemo, useState } from 'react';
import { ageLabel, folderName } from '../../domain/format';
import type { RecentConversation } from '../../domain/types';
import { Icon } from '../ui/Icon';

interface RecentConversationPickerProps {
  conversations: RecentConversation[];
  selectedId: string;
  now: number;
  onSelect: (conversation: RecentConversation) => void;
}

export function RecentConversationPicker({
  conversations,
  selectedId,
  now,
  onSelect,
}: RecentConversationPickerProps) {
  const [query, setQuery] = useState('');
  const filtered = useMemo(() => {
    const keyword = query.trim().toLowerCase();
    if (keyword === '') return conversations;
    return conversations.filter(
      (item) =>
        item.title.toLowerCase().includes(keyword) || item.cwd.toLowerCase().includes(keyword),
    );
  }, [conversations, query]);

  return (
    <div className="field">
      <span className="field__label">选择历史对话</span>
      {conversations.length > 5 && (
        <input
          className="input"
          value={query}
          placeholder="筛选标题或目录…"
          aria-label="筛选历史对话"
          onChange={(event) => {
            setQuery(event.target.value);
          }}
        />
      )}
      <div className="recent-convs" role="listbox" aria-label="历史对话">
        {filtered.length === 0 ? (
          <p className="field__hint recent-convs__empty">没有匹配的历史对话</p>
        ) : (
          filtered.map((item) => {
            const active = item.conversation_id === selectedId;
            const folder = item.cwd ? folderName(item.cwd) : '未记录目录';
            const when = item.updated_at > 0 ? `${ageLabel(now / 1000 - item.updated_at)}前` : '';
            const meta = when ? `${folder} · ${when}` : folder;
            return (
              <button
                key={item.conversation_id}
                type="button"
                role="option"
                aria-selected={active}
                className={`recent-conv${active ? ' is-selected' : ''}`}
                title={`${item.title}${item.cwd ? `\n${item.cwd}` : ''}`}
                onClick={() => {
                  onSelect(item);
                }}
              >
                <span className="recent-conv__icon">
                  <Icon name="terminal" size={13} />
                </span>
                <span className="recent-conv__text">
                  <span className="recent-conv__title">{item.title}</span>
                  <span className="recent-conv__meta">{meta}</span>
                </span>
              </button>
            );
          })
        )}
      </div>
    </div>
  );
}
