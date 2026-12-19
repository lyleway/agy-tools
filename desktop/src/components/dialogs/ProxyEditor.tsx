/**
 * [INPUT]
 * - components/ui/Button::Button (POS: 按钮)
 * - domain/proxy::hostsText, parseHosts, parseProxyInput, ProxyMode, ProxyStatus (POS: 网络代理规则)
 * - state/proxy::useProxy (POS: 网络代理设置)
 * - state/ui::errorMessage, useUi (POS: 界面状态)
 * [OUTPUT]
 * - ProxyEditor: 网络代理的编辑表单
 * [POS] 网络代理的编辑表单。三选一：自动识别本机的代理软件、手动指定地址、不使用（跟随系统网络环境）；
 *       自动与手动时还可以填写不走代理的地址。地址在这里先校验，保存时由核心再把一遍关。
 */

import { useId, useState } from 'react';
import { hostsText, parseHosts, parseProxyInput } from '../../domain/proxy';
import type { ProxyMode, ProxyStatus } from '../../domain/proxy';
import { useProxy } from '../../state/proxy';
import { errorMessage, useUi } from '../../state/ui';
import { Button } from '../ui/Button';

const MODES: { mode: ProxyMode; title: string; text: string }[] = [
  { mode: 'auto', title: '自动识别', text: '每次开始会话时，找到本机正在运行的代理软件并使用它，不用开 TUN 模式' },
  { mode: 'manual', title: '手动指定', text: '填写代理地址，所有会话、刷新额度和检查更新都经过它' },
  { mode: 'off', title: '不使用', text: '跟随系统网络环境' },
];

interface ProxyEditorProps {
  status: ProxyStatus;
  hint?: string;
  /** Without it the form has nothing to go back to (it is the whole of its place). */
  onCancel?: () => void;
  onSaved: () => void;
}

export function ProxyEditor({ status, hint, onCancel, onSaved }: ProxyEditorProps) {
  const working = useProxy((state) => state.working);
  const apply = useProxy((state) => state.apply);
  const notify = useUi((state) => state.notify);
  const [mode, setMode] = useState<ProxyMode>(status.mode);
  const [url, setUrl] = useState(status.url);
  const [hosts, setHosts] = useState(hostsText(status.bypass));
  const urlId = useId();
  const hostsId = useId();

  const parsed = parseProxyInput(url);
  const address = parsed.ok ? parsed.value : '';
  // An empty field is not an error to scold: the label and the example already ask for the address.
  const problem = mode === 'manual' && !parsed.ok ? parsed.error : null;
  const applicable = mode !== 'manual' || address !== '';

  const save = async () => {
    try {
      await apply({
        mode,
        url: address,
        ...(mode === 'off' ? {} : { bypass: parseHosts(hosts) }),
      });
      notify('已保存网络代理', 'success');
      onSaved();
    } catch (error) {
      notify(errorMessage(error), 'error');
    }
  };

  return (
    <div className="setting-bar setting-bar--editing">
      <div className="setting-bar__head">
        <span className="setting-bar__label" id={`${urlId}-label`}>
          网络代理
        </span>
        {hint && <span className="field__hint">{hint}</span>}
      </div>
      <div className="proxy-modes" role="radiogroup" aria-labelledby={`${urlId}-label`}>
        {MODES.map((item) => (
          <label key={item.mode} className="toggle-row">
            <input
              type="radio"
              name={`${urlId}-mode`}
              checked={mode === item.mode}
              onChange={() => {
                setMode(item.mode);
              }}
            />
            <span className="toggle-row__text">
              <span className="toggle-row__title">{item.title}</span>
              <span className="field__hint">{item.text}</span>
            </span>
          </label>
        ))}
      </div>
      {mode === 'manual' && (
        <div className="field">
          <label className="field__label" htmlFor={urlId}>
            代理地址
          </label>
          <input
            id={urlId}
            className="input input--mono"
            value={url}
            spellCheck={false}
            autoComplete="off"
            aria-invalid={problem !== null}
            placeholder="例如 http://127.0.0.1:7890 或 socks5://127.0.0.1:7890"
            onChange={(event) => {
              setUrl(event.target.value);
            }}
          />
          {problem !== null && (
            <span className="field__hint field__hint--error" role="alert">
              {problem}
            </span>
          )}
        </div>
      )}
      {mode !== 'off' && (
        <div className="field">
          <label className="field__label" htmlFor={hostsId}>
            这些地址直连（可选）
          </label>
          <input
            id={hostsId}
            className="input input--mono"
            value={hosts}
            spellCheck={false}
            autoComplete="off"
            placeholder="例如 .corp.com, 10.0.0.0/8"
            onChange={(event) => {
              setHosts(event.target.value);
            }}
          />
          <span className="field__hint">域名（如 .corp.com）、IP 或网段，用逗号隔开；本机始终直连</span>
        </div>
      )}
      <div className="setting-bar__actions setting-bar__actions--end">
        {onCancel && (
          <Button small disabled={working} onClick={onCancel}>
            取消
          </Button>
        )}
        <Button
          variant="primary"
          small
          busy={working}
          disabled={working || !applicable}
          onClick={() => {
            void save();
          }}
        >
          应用
        </Button>
      </div>
    </div>
  );
}
