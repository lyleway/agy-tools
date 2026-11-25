/**
 * [INPUT]
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/proxy::maskProxyCredentials, parseProxyInput, proxyLabel (POS: 网络代理规则)
 * - state/commands::applyDefaultProxy (POS: 用户命令)
 * - state/prefs::loadDefaultProxy (POS: 本地偏好)
 * - state/ui::errorMessage, useUi (POS: 界面状态)
 * [OUTPUT]
 * - DefaultProxyBar: 默认代理配置条
 * [POS] 默认代理配置条。供账号管理与无账号引导时直接配置默认代理，使刷新额度、添加账号与检查更新无需开启 TUN 模式。
 */

import { useId, useState } from 'react';
import { maskProxyCredentials, parseProxyInput, proxyLabel } from '../../domain/proxy';
import { applyDefaultProxy } from '../../state/commands';
import { loadDefaultProxy } from '../../state/prefs';
import { errorMessage, useUi } from '../../state/ui';
import { Button } from '../ui/Button';
import { Icon } from '../ui/Icon';

interface DefaultProxyBarProps {
  startExpanded?: boolean;
  hint?: string;
}

export function DefaultProxyBar({ startExpanded = false, hint }: DefaultProxyBarProps) {
  const uiProxy = useUi((state) => state.defaultProxy);
  const notify = useUi((state) => state.notify);
  const activeProxy = uiProxy || loadDefaultProxy();
  const [editing, setEditing] = useState(startExpanded);
  const [draft, setDraft] = useState(activeProxy);
  const [saving, setSaving] = useState(false);
  const inputId = useId();

  const parsed = parseProxyInput(draft);
  const error = parsed.ok ? null : parsed.error;

  const openEditor = () => {
    setDraft(activeProxy);
    setEditing(true);
  };

  const save = async (nextRaw: string) => {
    setSaving(true);
    try {
      const applied = await applyDefaultProxy(nextRaw);
      setDraft(applied);
      setEditing(false);
      notify(applied === '' ? '已清除默认代理' : '已保存默认代理', 'success');
    } catch (err) {
      notify(errorMessage(err), 'error');
    } finally {
      setSaving(false);
    }
  };

  if (!editing) {
    return (
      <div className="proxy-bar">
        <div className="proxy-bar__summary">
          <Icon name="globe" size={14} />
          <span className="proxy-bar__label">默认代理</span>
          <span
            className={`proxy-bar__value${activeProxy === '' ? ' is-empty' : ''}`}
            title={activeProxy === '' ? undefined : maskProxyCredentials(activeProxy)}
          >
            {activeProxy === '' ? '跟随系统环境' : proxyLabel(activeProxy)}
          </span>
        </div>
        <div className="proxy-bar__actions">
          {activeProxy !== '' && (
            <Button
              small
              variant="ghost"
              disabled={saving}
              onClick={() => {
                void save('');
              }}
            >
              清除
            </Button>
          )}
          <Button small onClick={openEditor}>
            {activeProxy === '' ? '设置代理' : '修改'}
          </Button>
        </div>
      </div>
    );
  }

  return (
    <div className="proxy-bar proxy-bar--editing">
      <div className="proxy-bar__head">
        <label className="proxy-bar__label" htmlFor={inputId}>
          默认代理
        </label>
        {hint && <span className="field__hint">{hint}</span>}
      </div>
      <div className="dir-field">
        <input
          id={inputId}
          className="input input--mono"
          value={draft}
          spellCheck={false}
          autoComplete="off"
          aria-label="默认代理"
          aria-invalid={error !== null}
          placeholder="例如 http://127.0.0.1:7890 或 socks5://127.0.0.1:7890"
          onKeyDown={(event) => {
            if (event.key === 'Enter') {
              event.preventDefault();
              event.stopPropagation();
              if (!saving && error === null) void save(draft);
            }
          }}
          onChange={(event) => {
            setDraft(event.target.value);
          }}
        />
        <Button
          variant="primary"
          small
          busy={saving}
          disabled={saving || error !== null}
          onClick={() => {
            void save(draft);
          }}
        >
          应用
        </Button>
        {!startExpanded && (
          <Button
            small
            disabled={saving}
            onClick={() => {
              setDraft(activeProxy);
              setEditing(false);
            }}
          >
            取消
          </Button>
        )}
      </div>
      {error !== null ? (
        <span className="field__hint field__hint--error" role="alert">
          {error}
        </span>
      ) : (
        <span className="field__hint">用于刷新额度、添加账号与检查更新；留空则跟随系统网络环境</span>
      )}
    </div>
  );
}
