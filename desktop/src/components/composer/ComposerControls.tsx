/**
 * [INPUT]
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/acp::AcpConfigOptionValue, AcpModeOption, ContextUsage (POS: ACP 会话控制项)
 * [OUTPUT]
 * - ComposerControls: 模型、思考深度、权限模式实时切换与上下文用量、发送/停止按钮栏
 * [POS] 输入区底部工具栏。无需重启会话即可实时切换当前模型、思考深度与执行权限，并展示上下文占比。
 */

import type { AcpConfigOptionValue, AcpModeOption, ContextUsage } from '../../domain/acp';
import { Icon } from '../ui/Icon';

interface ComposerControlsProps {
  disabled: boolean;
  ready: boolean;
  running: boolean;
  canSend: boolean;
  model: string;
  thoughtLevel: string;
  permissionMode: string;
  availableModels: AcpConfigOptionValue[];
  thoughtLevels: AcpConfigOptionValue[];
  availableModes: AcpModeOption[];
  contextUsage?: ContextUsage;
  onPickAttachment: () => void;
  onChangeConfig: (configId: 'model' | 'thought_level' | 'mode', value: string) => void;
  onSend: () => void;
  onCancel: () => void;
}

function formatTokens(n: number): string {
  if (n >= 1000) return `${(n / 1000).toFixed(n >= 10_000 ? 0 : 1)}k`;
  return String(n);
}

export function ComposerControls({
  disabled,
  ready,
  running,
  canSend,
  model,
  thoughtLevel,
  permissionMode,
  availableModels,
  thoughtLevels,
  availableModes,
  contextUsage,
  onPickAttachment,
  onChangeConfig,
  onSend,
  onCancel,
}: ComposerControlsProps) {
  const usagePct =
    contextUsage && contextUsage.size > 0
      ? Math.min(100, Math.round((contextUsage.used / contextUsage.size) * 100))
      : null;

  return (
    <div className="composer-controls">
      <div className="composer-controls__left">
        <button
          type="button"
          className="composer-tool-btn"
          title="添加图片或文件"
          aria-label="添加附件"
          disabled={disabled}
          onClick={onPickAttachment}
        >
          <Icon name="paperclip" size={14} />
        </button>

        {availableModels.length > 0 && (
          <select
            className="composer-select"
            aria-label="切换模型"
            disabled={!ready || disabled}
            value={model}
            onChange={(e) => { onChangeConfig('model', e.target.value); }}
          >
            {availableModels.map((m) => (
              <option key={m.value} value={m.value}>
                {m.name}
              </option>
            ))}
          </select>
        )}

        {thoughtLevels.length > 0 && (
          <select
            className="composer-select composer-select--compact"
            aria-label="思考深度"
            disabled={!ready || disabled}
            value={thoughtLevel}
            onChange={(e) => { onChangeConfig('thought_level', e.target.value); }}
          >
            {thoughtLevels.map((t) => (
              <option key={t.value} value={t.value}>
                思考：{t.name}
              </option>
            ))}
          </select>
        )}

        {availableModes.length > 0 && (
          <select
            className="composer-select composer-select--compact"
            aria-label="权限模式"
            disabled={!ready || disabled}
            value={permissionMode}
            onChange={(e) => { onChangeConfig('mode', e.target.value); }}
          >
            {availableModes.map((mode) => (
              <option key={mode.id} value={mode.id}>
                {mode.name}
              </option>
            ))}
          </select>
        )}
      </div>

      <div className="composer-controls__right">
        {usagePct !== null && contextUsage && (
          <span
            className="composer-usage"
            title={`上下文已用 ${String(contextUsage.used)} / ${String(contextUsage.size)} tokens`}
          >
            <span className="composer-usage__bar">
              <span className="composer-usage__fill" style={{ width: `${String(usagePct)}%` }} />
            </span>
            <span>
              {formatTokens(contextUsage.used)}/{formatTokens(contextUsage.size)}
            </span>
          </span>
        )}

        {running ? (
          <button
            type="button"
            className="composer-action composer-action--stop"
            aria-label="停止生成"
            title="停止生成 (Esc)"
            onClick={onCancel}
          >
            <Icon name="stop" size={14} />
            <span>停止</span>
          </button>
        ) : (
          <button
            type="button"
            className="composer-action composer-action--send"
            aria-label="发送"
            disabled={disabled || !ready || !canSend}
            onClick={onSend}
          >
            <Icon name="send" size={14} />
          </button>
        )}
      </div>
    </div>
  );
}
