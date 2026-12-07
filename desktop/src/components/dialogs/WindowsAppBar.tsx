import { useId, useState } from 'react';
import { getBridge } from '../../bridge';
import { useAccounts } from '../../state/accounts';
import { errorMessage, useUi } from '../../state/ui';
import { Button } from '../ui/Button';

export function WindowsAppBar() {
  const installed = useAccounts((state) => state.snapshot?.windows_app_installed);
  const [opening, setOpening] = useState(false);
  const hintId = useId();

  if (installed === undefined) return null;

  async function openApp() {
    setOpening(true);
    try {
      await getBridge().openAntigravity();
    } catch (error) {
      useUi.getState().notify(errorMessage(error), 'error');
    } finally {
      setOpening(false);
    }
  }

  return (
    <div className="proxy-bar app-auto-bar">
      <div className="proxy-bar__summary">
        <span className="proxy-bar__label">Antigravity 桌面版</span>
        <span className="muted">{installed ? '已检测到' : '未检测到'}</span>
      </div>
      {installed && (
        <Button small busy={opening} aria-describedby={hintId} onClick={() => void openApp()}>
          打开桌面版换号
        </Button>
      )}
      <p id={hintId} className="field__hint app-auto-bar__hint">
        {installed
          ? '打开后进入「设置 → 账号」，退出当前账号，再用目标 Google 账号登录。'
          : '安装 Windows 版 Antigravity 后，重新打开账号管理即可检测。'}
      </p>
    </div>
  );
}
