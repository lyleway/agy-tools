/**
 * [INPUT]
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/acp::PendingPermission (POS: 权限请求载荷)
 * [OUTPUT]
 * - PermissionCard: 交互式工具权限审批卡片
 * [POS] 权限审批卡片。把 ACP 服务端发起的 `session/request_permission` 渲染成原生按钮供用户放行或拒绝。
 */

import type { PendingPermission, PermissionOption } from '../../domain/acp';
import { Button } from '../ui/Button';
import { Icon } from '../ui/Icon';

interface PermissionCardProps {
  request: PendingPermission;
  onReply: (outcome: 'selected' | 'cancelled', optionId?: string) => void;
}

function buttonVariant(option: PermissionOption): 'primary' | 'secondary' | 'danger' {
  const kind = (option.kind ?? option.optionId).toLowerCase();
  if (kind.includes('reject') || kind.includes('deny')) return 'danger';
  if (kind.includes('allow') || kind.includes('accept')) return 'primary';
  return 'secondary';
}

export function PermissionCard({ request, onReply }: PermissionCardProps) {
  const title = request.toolCall.title || '请求执行敏感操作';

  return (
    <div className="prompt-card prompt-card--permission" role="region" aria-label="权限确认">
      <div className="prompt-card__head">
        <Icon name="shield" size={16} />
        <div className="prompt-card__titles">
          <div className="prompt-card__title">需要授权：{title}</div>
          {request.toolCall.kind && (
            <div className="prompt-card__meta">操作类型：{request.toolCall.kind}</div>
          )}
        </div>
      </div>
      <div className="prompt-card__actions">
        {request.options.map((option) => (
          <Button
            key={option.optionId}
            variant={buttonVariant(option)}
            small
            onClick={() => { onReply('selected', option.optionId); }}
          >
            {option.name}
          </Button>
        ))}
        <Button variant="ghost" small onClick={() => { onReply('cancelled'); }}>
          取消
        </Button>
      </div>
    </div>
  );
}
