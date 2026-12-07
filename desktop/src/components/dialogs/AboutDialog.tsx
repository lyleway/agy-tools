/**
 * [INPUT]
 * - bridge::getBridge (POS: 后端桥入口)
 * - components/ui/BrandMark::BrandMark (POS: 应用品牌徽标)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Dialog::Dialog (POS: 对话框外壳)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/updateCheck::CURRENT_VERSION (POS: 更新检查的数据与节奏)
 * - state/ui::useUi (POS: 界面状态)
 * [OUTPUT]
 * - AboutDialog: 关于应用对话框
 * [POS] 关于对话框。展示应用版本、作者署名、开源协议与可直达浏览器打开的 GitHub / X 入口。
 */

import { getBridge } from '../../bridge';
import { CURRENT_VERSION } from '../../domain/updateCheck';
import { useUi } from '../../state/ui';
import { BrandMark } from '../ui/BrandMark';
import { Button } from '../ui/Button';
import { Dialog } from '../ui/Dialog';
import { Icon } from '../ui/Icon';

const AUTHOR_LABEL = 'Lyleway';
const REPOSITORY_URL = 'https://github.com/lyleway/agy-tools';
const X_URL = 'https://x.com/lylewayio';

export function AboutDialog({ inert }: { inert: boolean }) {
  const close = useUi((state) => state.close);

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
        </div>
        <p className="muted about-hero__desc">基于官方 agy CLI 的开源多账号桌面管家</p>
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
