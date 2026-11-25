/**
 * [INPUT]
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/acp::ElicitationPropertySchema, PendingElicitation (POS: 交互提问载荷)
 * [OUTPUT]
 * - ElicitationCard: 动态表单与结构化问答审批卡片
 * [POS] 结构化询问卡片。根据 ACP `elicitation/create` 的 JSON Schema 渲染下拉、开关和文本框供用户作答。
 */

import { useState } from 'react';
import type { ElicitationPropertySchema, PendingElicitation } from '../../domain/acp';
import { Button } from '../ui/Button';
import { Icon } from '../ui/Icon';

interface ElicitationCardProps {
  request: PendingElicitation;
  onReply: (
    action: 'accept' | 'decline' | 'cancel',
    content?: Record<string, string | number | boolean | string[]>,
  ) => void;
}

type FieldValue = string | number | boolean;

function initialValues(properties: Record<string, ElicitationPropertySchema>): Record<string, FieldValue> {
  const out: Record<string, FieldValue> = {};
  for (const [key, prop] of Object.entries(properties)) {
    if (typeof prop.default === 'string' || typeof prop.default === 'number' || typeof prop.default === 'boolean') {
      out[key] = prop.default;
    } else if (prop.type === 'boolean') {
      out[key] = false;
    } else if (prop.enum && prop.enum.length > 0) {
      out[key] = prop.enum[0] ?? '';
    } else if (prop.oneOf && prop.oneOf.length > 0) {
      out[key] = prop.oneOf[0]?.const ?? '';
    } else {
      out[key] = '';
    }
  }
  return out;
}

export function ElicitationCard({ request, onReply }: ElicitationCardProps) {
  const properties = request.schema.properties ?? {};
  const required = new Set(request.schema.required ?? []);
  const [values, setValues] = useState<Record<string, FieldValue>>(() => initialValues(properties));

  const setField = (key: string, value: FieldValue) => {
    setValues((prev) => ({ ...prev, [key]: value }));
  };

  const submitForm = () => {
    const content: Record<string, string | number | boolean> = {};
    for (const [key, prop] of Object.entries(properties)) {
      const val = values[key];
      if (val === undefined) continue;
      if (prop.type === 'number' || prop.type === 'integer') {
        if (val === '') continue;
        const parsed = typeof val === 'number' ? val : Number(val);
        if (!Number.isFinite(parsed)) continue;
        content[key] = parsed;
      } else {
        content[key] = val;
      }
    }
    onReply('accept', content);
  };

  const entries = Object.entries(properties);

  return (
    <form
      className="prompt-card prompt-card--elicitation"
      role="region"
      aria-label="需要补充信息"
      onSubmit={(event) => {
        event.preventDefault();
        submitForm();
      }}
    >
      <div className="prompt-card__head">
        <Icon name="info" size={16} />
        <div className="prompt-card__titles">
          <div className="prompt-card__title">{request.message || request.schema.title || '请确认信息'}</div>
          {request.schema.description && (
            <div className="prompt-card__meta">{request.schema.description}</div>
          )}
        </div>
      </div>

      {entries.length > 0 && (
        <div className="prompt-card__fields">
          {entries.map(([key, prop]) => {
            const label = prop.title || key;
            const current = values[key] ?? '';
            const choices =
              prop.enum?.map((v) => ({ value: v, label: v })) ??
              prop.oneOf?.map((o) => ({ value: o.const ?? '', label: o.title ?? o.const ?? '' }));

            return (
              <label key={key} className="prompt-card__field">
                <span className="prompt-card__label">
                  {label}
                  {required.has(key) && <span className="prompt-card__req">*</span>}
                </span>
                {prop.description && <span className="prompt-card__hint">{prop.description}</span>}
                {prop.type === 'boolean' ? (
                  <input
                    type="checkbox"
                    checked={Boolean(current)}
                    onChange={(e) => { setField(key, e.target.checked); }}
                  />
                ) : choices && choices.length > 0 ? (
                  <select
                    className="select"
                    value={String(current)}
                    onChange={(e) => { setField(key, e.target.value); }}
                  >
                    {choices.map((c) => (
                      <option key={c.value} value={c.value}>
                        {c.label}
                      </option>
                    ))}
                  </select>
                ) : (
                  <input
                    className="input"
                    type={prop.type === 'number' || prop.type === 'integer' ? 'number' : 'text'}
                    required={required.has(key)}
                    value={String(current)}
                    onChange={(e) => {
                      const raw = e.target.value;
                      setField(
                        key,
                        (prop.type === 'number' || prop.type === 'integer') && raw !== ''
                          ? Number(raw)
                          : raw,
                      );
                    }}
                  />
                )}
              </label>
            );
          })}
        </div>
      )}

      <div className="prompt-card__actions">
        <Button type="submit" variant="primary" small>
          提交
        </Button>
        <Button variant="secondary" small onClick={() => { onReply('decline'); }}>
          拒绝
        </Button>
        <Button variant="ghost" small onClick={() => { onReply('cancel'); }}>
          取消
        </Button>
      </div>
    </form>
  );
}
