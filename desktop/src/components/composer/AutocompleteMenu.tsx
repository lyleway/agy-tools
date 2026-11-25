/**
 * [INPUT]
 * - components/ui/Icon::Icon (POS: 图标)
 * [OUTPUT]
 * - AutocompleteMenu / AutocompleteItem: `@` 工作区文件与 `/` 斜杠命令候选菜单
 * [POS] 自动补全浮窗。配合键盘方向键与回车，快速插入工作区文件路径或 ACP 斜杠指令。
 */

import { Icon } from '../ui/Icon';

export interface AutocompleteItem {
  key: string;
  label: string;
  detail: string;
  kind: 'file' | 'command';
  insertText: string;
}

interface AutocompleteMenuProps {
  items: AutocompleteItem[];
  selectedIndex: number;
  onHover: (index: number) => void;
  onSelect: (item: AutocompleteItem) => void;
}

export function AutocompleteMenu({
  items,
  selectedIndex,
  onHover,
  onSelect,
}: AutocompleteMenuProps) {
  if (items.length === 0) return null;

  return (
    <div className="autocomplete-menu" role="listbox" aria-label="快速补全">
      {items.map((item, idx) => {
        const active = idx === selectedIndex;
        return (
          <button
            key={item.key}
            type="button"
            role="option"
            aria-selected={active}
            className={`autocomplete-item${active ? ' is-active' : ''}`}
            onMouseEnter={() => { onHover(idx); }}
            onMouseDown={(e) => {
              e.preventDefault();
              onSelect(item);
            }}
          >
            <span className="autocomplete-item__icon">
              <Icon name={item.kind === 'file' ? 'file' : 'spark'} size={13} />
            </span>
            <span className="autocomplete-item__label">{item.label}</span>
            {item.detail && <span className="autocomplete-item__detail">{item.detail}</span>}
          </button>
        );
      })}
    </div>
  );
}
