/**
 * [INPUT]
 * - components/dialogs/ProxyEditor::ProxyEditor (POS: 网络代理的编辑表单)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/proxy::maskProxyCredentials, proxySummary (POS: 网络代理规则)
 * - state/proxy::useProxy (POS: 网络代理设置)
 * [OUTPUT]
 * - ProxyBar: 网络代理配置条
 * [POS] 网络代理配置条。供账号管理与无账号引导时直接看到并修改网络代理：会话、刷新额度、添加账号与
 *       检查更新走哪个代理，使用户无需开启 TUN 模式；有需要告诉用户的情况时写在下面。
 */

import { useEffect, useState } from 'react';
import { maskProxyCredentials, proxySummary } from '../../domain/proxy';
import { useProxy } from '../../state/proxy';
import { Button } from '../ui/Button';
import { Icon } from '../ui/Icon';
import { ProxyEditor } from './ProxyEditor';

interface ProxyBarProps {
  startExpanded?: boolean;
  hint?: string;
}

export function ProxyBar({ startExpanded = false, hint }: ProxyBarProps) {
  const status = useProxy((state) => state.status);
  const problem = useProxy((state) => state.problem);
  const load = useProxy((state) => state.load);
  const [editing, setEditing] = useState(startExpanded);

  // Read afresh each time the bar appears: the proxy software may have been started since the last look.
  useEffect(() => {
    void load();
  }, [load]);

  if (status === null) {
    return (
      <div className="setting-bar">
        <div className="setting-bar__summary">
          <Icon name="globe" size={14} />
          <span className="setting-bar__label">网络代理</span>
          <span className="setting-bar__value is-empty">{problem === '' ? '正在读取…' : `没能读取：${problem}`}</span>
        </div>
        {problem !== '' && (
          <Button
            small
            onClick={() => {
              void load();
            }}
          >
            重试
          </Button>
        )}
      </div>
    );
  }

  if (editing) {
    return (
      <ProxyEditor
        status={status}
        {...(hint === undefined ? {} : { hint })}
        {...(startExpanded
          ? {}
          : {
              onCancel: () => {
                setEditing(false);
              },
            })}
        onSaved={() => {
          setEditing(false);
        }}
      />
    );
  }

  const look = proxySummary(status);
  const quiet = status.mode === 'off' && status.effective === null;
  return (
    <div className="setting-bar">
      <div className="setting-bar__body">
        <div className="setting-bar__summary">
          <Icon name="globe" size={14} />
          <span className="setting-bar__label">网络代理</span>
          <span
            className={`setting-bar__value${quiet ? ' is-empty' : ''}${look.trouble ? ' is-trouble' : ''}`}
            title={status.effective === null ? undefined : maskProxyCredentials(status.effective.url)}
          >
            {look.text}
          </span>
        </div>
        {status.warning !== undefined && <span className="field__hint">{status.warning}</span>}
      </div>
      <div className="setting-bar__actions">
        <Button
          small
          onClick={() => {
            setEditing(true);
          }}
        >
          {status.mode === 'off' ? '设置代理' : '修改'}
        </Button>
      </div>
    </div>
  );
}
