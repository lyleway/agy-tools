/**
 * [INPUT]
 * - bridge::getBridge (POS: 后端桥入口)
 * - components/ui/BrandMark::BrandMark (POS: 应用品牌徽标)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Dialog::Dialog (POS: 对话框外壳)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/updateCheck::AgyCliVersion, CURRENT_VERSION (POS: 更新检查的数据与节奏)
 * - state/ui::useUi (POS: 界面状态)
 * - state/wiring::checkForUpdateNow (POS: 后端接线)
 * [OUTPUT]
 * - AboutDialog: 关于应用对话框
 * [POS] 关于对话框。展示应用版本、官方 agy CLI 版本与更新提示、作者署名、开源协议与可直达浏览器打开的 GitHub / X 入口。
 */

import { useEffect, useState } from 'react';
import { getBridge } from '../../bridge';
import type { AgyCliVersion } from '../../domain/updateCheck';
import { CURRENT_VERSION } from '../../domain/updateCheck';
import { useUi } from '../../state/ui';
import { checkForUpdateNow } from '../../state/wiring';
import { BrandMark } from '../ui/BrandMark';
import { Button } from '../ui/Button';
import { Dialog } from '../ui/Dialog';
import { Icon } from '../ui/Icon';

const AUTHOR_LABEL = 'Lyleway';
const REPOSITORY_URL = 'https://github.com/lyleway/agy-tools';
const X_URL = 'https://x.com/lylewayio';
const UPDATE_COMMAND = 'agy update';

type CliVersionState =
  | { kind: 'loading' }
  | { kind: 'failed' }
  | { kind: 'ready'; version: AgyCliVersion };

export function AboutDialog({ inert }: { inert: boolean }) {
  const close = useUi((state) => state.close);
  const notify = useUi((state) => state.notify);
  const [cli, setCli] = useState<CliVersionState>({ kind: 'loading' });
  const [attempt, setAttempt] = useState(0);
  const [checkingUpdate, setCheckingUpdate] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getBridge()
      .agyVersion()
      .then((version) => {
        if (!cancelled) setCli({ kind: 'ready', version });
      })
      .catch(() => {
        if (!cancelled) setCli({ kind: 'failed' });
      });
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  const recheck = () => {
    setCli({ kind: 'loading' });
    setAttempt((value) => value + 1);
  };

  const onCheckForUpdate = () => {
    setCheckingUpdate(true);
    void checkForUpdateNow(getBridge()).finally(() => {
      setCheckingUpdate(false);
    });
  };

  const copyUpdateCommand = () => {
    void navigator.clipboard
      .writeText(UPDATE_COMMAND)
      .then(() => {
        notify('已复制更新命令', 'success');
      })
      .catch(() => {
        notify('未能复制更新命令', 'error');
      });
  };

  const version = cli.kind === 'ready' ? cli.version : null;
  const needsManualUpdate =
    version !== null && version.update_available === true && !version.auto_update_enabled;
  const isLatest =
    version !== null &&
    version.installed_version !== null &&
    version.installed_version === version.latest_version;
  const installedLabel =
    cli.kind === 'loading'
      ? '检查中…'
      : cli.kind === 'failed'
        ? '检查失败'
        : !version?.agy_installed
          ? '未安装'
          : version.installed_version
            ? `v${version.installed_version}`
            : '未知';
  const hint = (() => {
    if (cli.kind === 'failed') return '检查官方 agy CLI 版本失败，请稍后重试。';
    if (version === null) return null;
    if (!version.agy_installed) return '未找到官方 agy CLI，请先安装官方 CLI。';
    if (version.installed_version === null) return '读不到本机 agy 的版本，可能 agy 安装异常。';
    if (version.update_available === true && version.latest_version !== null) {
      return version.auto_update_enabled
        ? `有新版本 v${version.latest_version}，agy 将自行更新到该版本，无需手动更新；更新完成后可重新检查确认。`
        : `有新版本 v${version.latest_version}，请在终端运行更新命令，完成后回到这里重新检查。`;
    }
    if (version.latest_version === null) {
      return '暂时无法检查最新版本（可能网络不可用），请检查网络后重新检查。';
    }
    return null;
  })();

  return (
    <Dialog
      title="关于 Agy 管家"
      inert={inert}
      onClose={close}
      width={440}
      footer={
        <>
          <span className="dialog__foot-note">Copyright © 2026 Lyleway</span>
          <Button variant="primary" data-autofocus onClick={close}>
            完成
          </Button>
        </>
      }
    >
      <div className="about-hero">
        <div className="about-hero__emblem">
          <BrandMark size={64} />
        </div>
        <div className="about-hero__title">
          <h3>Agy 管家</h3>
          <span className="about-hero__version">v{CURRENT_VERSION}</span>
          <Button
            variant="ghost"
            small
            busy={checkingUpdate}
            icon={<Icon name="refresh" size={12} />}
            onClick={onCheckForUpdate}
          >
            检查更新
          </Button>
        </div>
        <p className="muted about-hero__desc">基于官方 agy CLI 的开源多账号桌面管家</p>
      </div>

      <div className="about-cli">
        <div className="about-cli__row">
          <span className="about-meta__label">官方 agy CLI 版本</span>
          <span className="about-cli__value">
            <span>{installedLabel}</span>
            {version?.update_available === true && version.latest_version !== null && (
              <span className="about-cli__badge about-cli__badge--update">
                有新版 v{version.latest_version}
              </span>
            )}
            {isLatest && <span className="about-cli__badge">已是最新</span>}
            {cli.kind !== 'loading' && (
              <Button
                variant="ghost"
                small
                icon={<Icon name="refresh" size={12} />}
                onClick={recheck}
              >
                重新检查
              </Button>
            )}
          </span>
        </div>
        {hint !== null && (
          <p className="about-cli__hint" aria-live="polite">
            {hint}
          </p>
        )}
        {needsManualUpdate && (
          <div className="about-cli__action">
            <code>{UPDATE_COMMAND}</code>
            <Button small icon={<Icon name="copy" size={12} />} onClick={copyUpdateCommand}>
              复制更新命令
            </Button>
          </div>
        )}
      </div>

      <div className="about-meta">
        <div className="about-meta__row">
          <span className="about-meta__label">作者</span>
          <span className="about-meta__value">{AUTHOR_LABEL}</span>
        </div>
        <div className="about-meta__row">
          <span className="about-meta__label">开源协议</span>
          <span className="about-meta__value">MIT License</span>
        </div>
        <button
          type="button"
          className="about-meta__action"
          onClick={() => {
            void getBridge().openUrl(REPOSITORY_URL);
          }}
        >
          <span className="about-meta__label">GitHub 仓库</span>
          <span className="about-meta__link">
            <span>lyleway/agy-tools</span>
            <Icon name="external" size={12} />
          </span>
        </button>
        <button
          type="button"
          className="about-meta__action"
          onClick={() => {
            void getBridge().openUrl(X_URL);
          }}
        >
          <span className="about-meta__label">X (Twitter)</span>
          <span className="about-meta__link">
            <span>@lylewayio</span>
            <Icon name="external" size={12} />
          </span>
        </button>
      </div>
    </Dialog>
  );
}
