/**
 * [INPUT]
 * - components/ContextChip::ContextChip (POS: 上下文芯片)
 * - components/SessionStateBadge::SessionStateBadge (POS: 会话状态徽章)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/catalog::modelName (POS: 账号模型清单判定)
 * - domain/context::contextOf (POS: 上下文用量语义)
 * - domain/format::localPart, tildePath (POS: 文案格式化)
 * - domain/palette::colorOf (POS: 账号配色)
 * - domain/proxy::maskProxyCredentials, proxyLabel (POS: 网络代理规则)
 * - domain/session::conversationOf, currentAccount, displayStateOf, isMidTurn, isRotating, modeLabel,
 *   needsUser (POS: 会话状态语义)
 * - domain/types::Session (POS: 领域类型)
 * - platform/env::modShortcut (POS: 前端平台工具)
 * - state/accounts::useAccounts (POS: 账号状态)
 * - state/commands::requestCloseSession (POS: 用户命令)
 * - state/ui::useUi (POS: 界面状态)
 * - terminal/theme::TerminalAppearance (POS: 终端外观)
 * [OUTPUT]
 * - SessionHeader: 会话标题栏
 * [POS] 会话标题栏。当前会话的标题栏：标题、目录、上下文用量、所用账号与模型、脱敏代理标签，以及关闭按钮。
 */

import { modelName } from '../domain/catalog';
import { contextOf } from '../domain/context';
import { localPart, tildePath } from '../domain/format';
import { maskProxyCredentials, proxyLabel } from '../domain/proxy';
import {
  conversationOf,
  currentAccount,
  displayStateOf,
  isMidTurn,
  isRotating,
  modeLabel,
  needsUser,
} from '../domain/session';
import type { Session } from '../domain/types';
import { colorOf } from '../domain/palette';
import { modShortcut } from '../platform/env';
import { useAccounts } from '../state/accounts';
import { requestCloseSession } from '../state/commands';
import { useUi } from '../state/ui';
import type { TerminalAppearance } from '../terminal/theme';
import { ContextChip } from './ContextChip';
import { SessionStateBadge } from './SessionStateBadge';
import { Button } from './ui/Button';
import { Icon } from './ui/Icon';

function AccountChip({ session }: { session: Session }) {
  const openDialog = useUi((state) => state.open);
  const account = currentAccount(session);
  const color = useAccounts((state) => colorOf(state.colors, account));
  const rotating = isRotating(session);
  const conversationId = conversationOf(session);
  const display = displayStateOf(session);
  const busy = isMidTurn(display);
  const alive = session.exitCode === undefined;
  const canSwitch = conversationId !== '' && !busy && display !== 'switching';
  const label = (
    <>
      {account !== '' && <span className="dot" style={{ background: color }} />}
      {rotating ? (
        <>
          <Icon name="rotate" size={12} />
          {modeLabel(session)}
          {account !== '' && ` · ${localPart(account)}`}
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
        title={
          alive ? '换个账号（原地续接，不重开终端）' : '换个账号继续（将重开终端）'
        }
        onClick={() => {
          if (alive) {
            openDialog({ kind: 'swap-account', sessionId: session.id });
            return;
          }
          openDialog({
            kind: 'new-session',
            preset: {
              cwd: session.cwd,
              model: session.model,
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

  const busyHint = needsUser(display) ? '会话在等你处理，处理完可换号' : '回复进行中，完成后可换号';
  const disabledHint = busy
    ? busyHint
    : conversationId === ''
      ? '对话尚未开始，暂不可换号'
      : account;
  return (
    <span className="chip" title={disabledHint}>
      {label}
    </span>
  );
}

const APPEARANCE_LABEL: Record<TerminalAppearance, { text: string; hint: string }> = {
  auto: { text: '自动', hint: '终端外观：跟随系统（点击切换）' },
  dark: { text: '暗夜', hint: '终端外观：暗夜（点击切换）' },
  light: { text: '柔白', hint: '终端外观：柔白（点击切换）' },
};

export function SessionHeader({
  session,
  appearance = 'auto',
  isDark = true,
  onCycleAppearance,
}: {
  session: Session;
  appearance?: TerminalAppearance;
  isDark?: boolean;
  onCycleAppearance?: () => void;
}) {
  const home = useUi((state) => state.home);
  const notify = useUi((state) => state.notify);
  const modelLabel = useAccounts((state) => modelName(state.snapshot?.accounts ?? [], session.model));
  const themeMeta = APPEARANCE_LABEL[appearance];
  const context = contextOf(session);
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
        {context && <ContextChip key={session.id} gauge={context} />}
        <AccountChip session={session} />
        <span className="chip">{session.model === '' ? '默认模型' : (modelLabel ?? session.model)}</span>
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
