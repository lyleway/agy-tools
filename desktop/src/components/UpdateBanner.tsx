/**
 * [INPUT]
 * - bridge::getBridge (POS: 后端桥入口)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - state/accounts::useAccounts (POS: 账号状态)
 * - state/commands::downloadUpdate, requestApplyUpdate, showReleaseNotes (POS: 用户命令)
 * - state/ui::useUi (POS: 界面状态)
 * [OUTPUT]
 * - UpdateBanner: 新版本提醒与一键更新横幅
 * [POS] 更新提醒横幅。展示新版本提示与更新内容入口，并直接在应用内完成下载校验与安全重启更新。
 */

import { getBridge } from '../bridge';
import { useAccounts } from '../state/accounts';
import { downloadUpdate, requestApplyUpdate, showReleaseNotes } from '../state/commands';
import { useUi } from '../state/ui';
import { Button } from './ui/Button';
import { Icon } from './ui/Icon';

export function UpdateBanner() {
  const updateState = useUi((state) => state.updateState);
  const dismissUpdate = useUi((state) => state.dismissUpdate);
  if (!updateState) return null;

  const { update } = updateState;
  const dismiss = () => {
    dismissUpdate();
    useAccounts.getState().syncTray();
  };
  const showNotes = () => {
    showReleaseNotes(update);
  };

  if (updateState.kind === 'error') {
    return (
      <div className="session-banner session-banner--warn" role="status">
        <Icon name="spark" size={15} />
        <span className="session-banner__text">更新 v{update.version} 未成功：{updateState.message}</span>
        {update.download_url && (
          <Button variant="primary" small onClick={() => void downloadUpdate()}>
            重试
          </Button>
        )}
        <Button small onClick={() => void getBridge().openUrl(update.url)}>
          前往下载
        </Button>
        <Button variant="ghost" small onClick={dismiss}>
          稍后
        </Button>
      </div>
    );
  }

  if (updateState.kind === 'downloading') {
    return (
      <div className="session-banner" role="status">
        <Icon name="spark" size={15} />
        <span className="session-banner__text">正在下载更新 v{update.version}…</span>
        <Button variant="primary" small busy>
          下载中…
        </Button>
        <Button variant="ghost" small onClick={showNotes}>
          更新内容
        </Button>
      </div>
    );
  }

  if (updateState.kind === 'ready' || updateState.kind === 'restarting') {
    const restarting = updateState.kind === 'restarting';
    return (
      <div className="session-banner" role="status">
        <Icon name="spark" size={15} />
        <span className="session-banner__text">
          {restarting ? `正在重启并安装 v${update.version}…` : `新版本 v${update.version} 已准备就绪`}
        </span>
        <Button variant="primary" small busy={restarting} onClick={requestApplyUpdate}>
          {restarting ? '重启中…' : '重启并更新'}
        </Button>
        {!restarting && (
          <>
            <Button small onClick={showNotes}>
              更新内容
            </Button>
            <Button variant="ghost" small onClick={dismiss}>
              稍后
            </Button>
          </>
        )}
      </div>
    );
  }

  return (
    <div className="session-banner" role="status">
      <Icon name="spark" size={15} />
      <span className="session-banner__text">发现新版本 v{update.version}</span>
      {update.download_url ? (
        <>
          <Button variant="primary" small onClick={() => void downloadUpdate()}>
            立即更新
          </Button>
          <Button small onClick={showNotes}>
            更新内容
          </Button>
        </>
      ) : (
        <Button variant="primary" small onClick={() => void getBridge().openUrl(update.url)}>
          前往下载
        </Button>
      )}
      <Button variant="ghost" small onClick={dismiss}>
        稍后
      </Button>
    </div>
  );
}
