/**
 * [INPUT]
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/proxy::maskProxyCredentials, proxyLabel (POS: 网络代理规则)
 * [OUTPUT]
 * - ProxyField: 会话网络代理输入框
 * [POS] 代理选择。只用于这个会话的可选网络代理输入：手输、一键清空、最近用过的代理标签、格式校验提示，
 *       以及同时设为网络代理设置的选项。
 */

import { useId } from 'react';
import { maskProxyCredentials, proxyLabel } from '../../domain/proxy';
import { Button } from '../ui/Button';
import { Icon } from '../ui/Icon';

interface ProxyFieldProps {
  value: string;
  normalizedValue: string;
  error: string | null;
  saveAsSetting: boolean;
  recentProxies: readonly string[];
  onChange: (value: string) => void;
  onSaveAsSettingChange: (checked: boolean) => void;
}

export function ProxyField({
  value,
  normalizedValue,
  error,
  saveAsSetting,
  recentProxies,
  onChange,
  onSaveAsSettingChange,
}: ProxyFieldProps) {
  const inputId = useId();
  const chips = recentProxies.filter((item) => item !== value && item !== normalizedValue);

  return (
    <div className="field">
      <label className="field__label" htmlFor={inputId}>
        这个会话的代理（可选）
      </label>
      <div className="dir-field">
        <input
          id={inputId}
          className="input input--mono"
          value={value}
          spellCheck={false}
          autoComplete="off"
          aria-invalid={error !== null}
          placeholder="例如 http://127.0.0.1:7890 或 socks5://127.0.0.1:7890"
          onChange={(event) => {
            onChange(event.target.value);
          }}
        />
        {value !== '' && (
          <Button
            onClick={() => {
              onChange('');
            }}
          >
            清空
          </Button>
        )}
      </div>
      {chips.length > 0 && (
        <div className="recent" aria-label="最近用过的代理">
          {chips.map((item) => (
            <button
              key={item}
              type="button"
              className="chip chip--button"
              title={maskProxyCredentials(item)}
              onClick={() => {
                onChange(item);
              }}
            >
              <Icon name="globe" size={12} />
              {proxyLabel(item)}
            </button>
          ))}
        </div>
      )}
      {error !== null ? (
        <span className="field__hint field__hint--error" role="alert">
          {error}
        </span>
      ) : value.trim() === '' ? (
        <span className="field__hint">留空则使用网络代理设置（没有设置就沿用系统网络环境）；支持 http://、https://、socks5://、socks5h://</span>
      ) : (
        <label className="proxy-toggle">
          <input
            type="checkbox"
            checked={saveAsSetting}
            onChange={(event) => {
              onSaveAsSettingChange(event.target.checked);
            }}
          />
          <span>同时设为网络代理（所有会话、刷新额度、添加账号与检查更新都会使用）</span>
        </label>
      )}
    </div>
  );
}
