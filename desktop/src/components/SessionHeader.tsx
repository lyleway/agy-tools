/**
 * [INPUT]
 * - components/SessionStateBadge::SessionStateBadge (POS: 会话状态徽章)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/catalog::modelName (POS: 账号模型清单判定)
 * - domain/format::localPart, tildePath (POS: 文案格式化)
 * - domain/palette::colorOf (POS: 账号配色)
 * - domain/proxy::maskProxyCredentials, proxyLabel (POS: 网络代理规则)
 * - domain/session::currentAccount, effectiveModelOf, isRotating (POS: 会话状态语义)
 * - domain/types::Session (POS: 领域类型)
 * - state/accounts::useAccounts (POS: 账号状态)
 * - state/commands::requestCloseSession (POS: 用户命令)
 * - state/prefs::UiAppearance (POS: 界面外观枚举)
 * - state/ui::useUi (POS: 界面状态)
 * [OUTPUT]
 * - SessionHeader: 会话标题栏
 * [POS] 会话标题栏。当前会话的标题栏：标题、目录、所用账号与实时模型、脱敏代理标签、外观切换与关闭按钮。
 */

import { modelName } from '../domain/catalog';
import { localPart, tildePath } from '../domain/format';
import { maskProxyCredentials, proxyLabel } from '../domain/proxy';
import { currentAccount, effectiveModelOf, isRotating } from '../domain/session';
import type { Session } from '../domain/types';
import { colorOf } from '../domain/palette';
import { modShortcut } from '../platform/env';
import { useAccounts } from '../state/accounts';
import { requestCloseSession } from '../state/commands';
import type { UiAppearance } from '../state/prefs';
import { useUi } from '../state/ui';
import { SessionStateBadge } from './SessionStateBadge';
import { Button } from './ui/Button';
import { Icon } from './ui/Icon';

function AccountChip({ session }: { session: Session }) {
  const openDialog = useUi((state) => state.open);
  const account = currentAccount(session);
  const color = useAccounts((state) => colorOf(state.colors, account));
  const rotating = isRotating(session);
  const conversationId = session.status?.conversation_id ?? '';
  const busy = session.status?.activity === 'busy' && session.exitCode === undefined;
  const canSwitch = conversationId !== '' && !busy;
  const label = (
    <>
      {account !== '' && <span className="dot" style={{ background: color }} />}
      {rotating ? (
        <>
          <Icon name="rotate" size={12} />
          自动轮换{account !== '' && ` · ${localPart(account)}`}
        </>
      ) : (
        `固定 · ${localPart(account)}`
      )}
    </>
  );

  if (canSwitch) {
    return (
      <button
        type="button"
        className="chip chip--button"
        title="切换账号或轮换模式"
        onClick={() => {
          openDialog({
            kind: 'new-session',
            preset: {
              cwd: session.cwd,
              model: effectiveModelOf(session),
              proxy: session.proxy ?? '',
              resume: { conversationId, replaces: session.id, unlockModel: true },
            },
          });
        }}
      >
        {label}
      </button>
    );
  }

  const disabledHint = busy
    ? '回复进行中，完成后可换号'
    : conversationId === ''
      ? '对话尚未开始，暂不可换号'
      : account;
  return (
    <span className="chip" title={disabledHint}>
      {label}
    </span>
  );
}

const APPEARANCE_LABEL: Record<UiAppearance, { text: string; hint: string }> = {
  auto: { text: '自动', hint: '界面外观：跟随系统（点击切换）' },
  dark: { text: '暗夜', hint: '界面外观：暗夜（点击切换）' },
  light: { text: '柔白', hint: '界面外观：柔白（点击切换）' },
};

export function SessionHeader({
  session,
  appearance = 'auto',
  isDark = true,
  onCycleAppearance,
}: {
  session: Session;
  appearance?: UiAppearance;
  isDark?: boolean;
  onCycleAppearance?: () => void;
}) {
  const home = useUi((state) => state.home);
  const notify = useUi((state) => state.notify);
  const activeModel = effectiveModelOf(session);
  const modelLabel = useAccounts((state) => modelName(state.snapshot?.accounts ?? [], activeModel));
  const themeMeta = APPEARANCE_LABEL[appearance];
  const copyPath = () => {
    void navigator.clipboard
      .writeText(session.cwd)
      .then(() => {
        notify('已复制工作目录路径', 'success');
      })
      .catch(() => {
        notify('未能复制工作目录路径', 'error');
      });
  };
  return (
    <header className="session-header" data-tauri-drag-region>
      <div className="session-header__where">
        <span className="session-header__title" title={session.title}>
          {session.title}
        </span>
        <SessionStateBadge session={session} />
        <button
          type="button"
          className="session-header__path"
          title={`复制路径：${session.cwd}`}
          aria-label={`复制工作目录路径 ${session.cwd}`}
          onClick={copyPath}
        >
          <span>{tildePath(session.cwd, home)}</span>
          <Icon name="copy" size={11} />
        </button>
      </div>
      <div className="session-header__chips">
        <AccountChip session={session} />
        <span className="chip">{activeModel === '' ? '默认模型' : (modelLabel ?? activeModel)}</span>
        {session.proxy && (
          <span className="chip" title={`会话代理：${maskProxyCredentials(session.proxy)}`}>
            <Icon name="globe" size={12} />
            {proxyLabel(session.proxy)}
          </span>
        )}
        {onCycleAppearance && (
          <button
            type="button"
            className="chip chip--button"
            title={themeMeta.hint}
            aria-label={themeMeta.hint}
            onClick={onCycleAppearance}
          >
            <Icon name={isDark ? 'moon' : 'sun'} size={12} />
            {themeMeta.text}
          </button>
        )}
        <Button
          variant="ghost"
          small
          aria-label="关闭会话"
          title={`关闭会话 ${modShortcut('W')}`}
          icon={<Icon name="x" />}
          onClick={() => {
            requestCloseSession(session.id);
          }}
        />
      </div>
    </header>
  );
}
