/**
 * [INPUT]
 * - components/ui/BrandMark::BrandMark (POS: 应用品牌徽标)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - platform/env::modShortcut (POS: 前端平台工具)
 * - state/accounts::useAccounts (POS: 账号状态)
 * - state/commands::openAccounts, openNewSession (POS: 用户命令)
 * - state/ui::useUi (POS: 界面状态)
 * [OUTPUT]
 * - EmptyStage: 空状态
 * [POS] 空状态引导。没有会话时的引导：没有账号就引导添加，否则引导新建会话。
 */

import { useAccounts } from '../state/accounts';
import { modShortcut } from '../platform/env';
import { openAccounts, openNewSession } from '../state/commands';
import { useUi } from '../state/ui';
import { BrandMark } from './ui/BrandMark';
import { Button } from './ui/Button';
import { Icon } from './ui/Icon';

export function EmptyStage() {
  const hasAccounts = useAccounts((state) => (state.snapshot?.accounts.length ?? 0) > 0);
  const openDialog = useUi((state) => state.open);
  return (
    <div className="empty-stage">
      <BrandMark />
      {hasAccounts ? (
        <>
          <h1>开始一个新会话</h1>
          <p>选好文件夹和账号就能开始。要同时做几件事，就多开几个会话，每个会话可以用不同的账号。</p>
          <div className="empty-stage__actions">
            <Button variant="primary" icon={<Icon name="plus" />} onClick={() => {
              openNewSession();
            }}>
              新建会话 <kbd className="empty-stage__kbd">{modShortcut('N')}</kbd>
            </Button>
            <Button
              onClick={() => {
                openAccounts();
              }}
            >
              管理账号
            </Button>
          </div>
        </>
      ) : (
        <>
          <h1>欢迎使用 Agy 管家</h1>
          <p>先添加一个 Google 账号。添加多个账号后，额度用完会自动换到下一个。</p>
          <div className="empty-stage__actions">
            <Button
              variant="primary"
              icon={<Icon name="plus" />}
              onClick={() => {
                openDialog({ kind: 'add-account' });
              }}
            >
              添加账号
            </Button>
          </div>
        </>
      )}
    </div>
  );
}
