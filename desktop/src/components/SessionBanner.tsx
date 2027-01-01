/**
 * [INPUT]
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/format::localPart (POS: 文案格式化)
 * - domain/rotation::autoGroup (POS: 轮换分组)
 * - domain/session::connectionProblemOf, conversationOf, currentAccount, phaseOf (POS: 会话状态语义)
 * - domain/types::Session (POS: 领域类型)
 * - state/commands::openAccounts, resumeSession (POS: 用户命令)
 * - state/sessions::useSessions (POS: 会话状态)
 * - state/ui::useUi (POS: 界面状态)
 * [OUTPUT]
 * - SessionBanner: 会话提示条
 * [POS] 会话提示条。会话额度用完、连接异常、启动失败或已结束时的提示与可采取的动作（换账号继续、
 *       重连恢复、重试、继续对话），并在续接时保留原会话代理。
 */

import { localPart } from '../domain/format';
import { autoGroup } from '../domain/rotation';
import { connectionProblemOf, conversationOf, currentAccount, phaseOf } from '../domain/session';
import type { Session } from '../domain/types';
import { openAccounts, resumeSession } from '../state/commands';
import { useSessions } from '../state/sessions';
import { useUi } from '../state/ui';
import { Button } from './ui/Button';
import { Icon } from './ui/Icon';

interface BannerContent {
  tone: 'warn' | 'low' | 'info';
  text: string;
  actions: { label: string; run: () => void }[];
}

function useContent(session: Session): BannerContent | null {
  const openDialog = useUi((state) => state.open);
  const close = useSessions((state) => state.close);
  const dismissConnectionProblem = useSessions((state) => state.dismissConnectionProblem);
  const status = session.status;
  const conversation = conversationOf(session);
  const group = autoGroup(session.account);
  const again = () => {
    void resumeSession(session, session.account).catch(() => undefined);
  };
  switch (phaseOf(session)) {
    case 'exhausted':
      return group !== null
        ? {
            tone: 'warn',
            text: status?.message || `分组「${group}」里的账号额度都用完了`,
            actions: [
              {
                label: '查看账号',
                run: () => {
                  openAccounts(currentAccount(session));
                },
              },
            ],
          }
        : {
            tone: 'warn',
            text: status?.message || `${localPart(session.account)} 的额度已用完`,
            actions: [
              {
                label: '换个账号继续',
                run: () => {
                  openDialog({
                    kind: 'new-session',
                    preset: {
                      cwd: session.cwd,
                      model: session.model,
                      proxy: session.proxy ?? '',
                      resume: { conversationId: conversation, replaces: session.id },
                    },
                  });
                },
              },
            ],
          };
    case 'failed':
      return {
        tone: 'low',
        text: status?.message || '会话没有启动成功',
        actions: [
          { label: '重试', run: again },
          { label: '关闭', run: () => { close(session.id); } },
        ],
      };
    case 'ended':
      return {
        tone: 'info',
        text: '会话已结束',
        actions: [
          { label: conversation === '' ? '重新开始' : '继续这个对话', run: again },
          { label: '关闭', run: () => { close(session.id); } },
        ],
      };
    default: {
      const problem = connectionProblemOf(session);
      if (!problem) {
        if (status?.state === 'running' && status.message.trim() !== '') {
          return { tone: 'warn', text: status.message, actions: [] };
        }
        return null;
      }
      const dismiss = () => {
        dismissConnectionProblem(session.id);
      };
      if (problem === 'auth') {
        return {
          tone: 'warn',
          text: '当前终端登录凭证似乎已失效（401），可换个账号继续或重新登录',
          actions: [
            ...(conversation !== ''
              ? [
                  {
                    label: '换个账号继续',
                    run: () => {
                      openDialog({
                        kind: 'new-session',
                        preset: {
                          cwd: session.cwd,
                          model: session.model,
                          proxy: session.proxy ?? '',
                          resume: { conversationId: conversation, replaces: session.id, unlockModel: true },
                        },
                      });
                    },
                  },
                ]
              : []),
            {
              label: '账号管理',
              run: () => {
                openAccounts(currentAccount(session));
              },
            },
            { label: '忽略', run: dismiss },
          ],
        };
      }
      return {
        tone: 'warn',
        text: '当前终端网络连接异常（Eligibility Check 失败），可重连恢复当前对话',
        actions: [
          { label: '重连恢复', run: again },
          { label: '忽略', run: dismiss },
        ],
      };
    }
  }
}

export function SessionBanner({ session }: { session: Session }) {
  const content = useContent(session);
  if (!content) return null;
  return (
    <div className={`session-banner session-banner--${content.tone}`} role="status">
      <Icon name="alert" size={15} />
      <span className="session-banner__text">{content.text}</span>
      {content.actions.map((action) => (
        <Button key={action.label} small onClick={action.run}>
          {action.label}
        </Button>
      ))}
    </div>
  );
}
