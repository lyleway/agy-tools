/**
 * [INPUT]
 * - bridge::getBridge (POS: 后端桥查询历史对话)
 * - components/ui/BrandMark::BrandMark (POS: 应用品牌徽标)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - state/accounts::useAccounts (POS: 账号状态)
 * - state/commands::openAccounts, openNewSession (POS: 用户命令)
 * - state/ui::useUi (POS: 界面状态)
 * [OUTPUT]
 * - EmptyStage: 空状态
 * [POS] 空状态引导。没有会话时的引导：没有账号时引导添加；有账号时引导开启新会话或从历史对话继续。
 */

import { useEffect, useState } from 'react';
import { getBridge } from '../bridge';
import { modShortcut } from '../platform/env';
import { useAccounts } from '../state/accounts';
import { openAccounts, openNewSession } from '../state/commands';
import { useUi } from '../state/ui';
import { BrandMark } from './ui/BrandMark';
import { Button } from './ui/Button';
import { Icon } from './ui/Icon';

export function EmptyStage() {
  const hasAccounts = useAccounts((state) => (state.snapshot?.accounts.length ?? 0) > 0);
  const openDialog = useUi((state) => state.open);
  const [hasHistory, setHasHistory] = useState(false);

  useEffect(() => {
    if (!hasAccounts) return;
    let cancelled = false;
    void getBridge()
      .conversations()
      .then((items) => {
        if (!cancelled) setHasHistory(items.length > 0);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [hasAccounts]);

  return (
    <div className="empty-stage">
      <BrandMark />
      {hasAccounts ? (
        <>
          <h1>开始一个新会话</h1>
          <p>选好文件夹和账号就能直接对话，支持多会话并发运行，也支持自由复制、拖放图片和无痛删词。</p>
          <div className="empty-stage__actions">
            <Button
              variant="primary"
              icon={<Icon name="plus" />}
              onClick={() => {
                openNewSession();
              }}
            >
              新建会话 <kbd className="empty-stage__kbd">{modShortcut('N')}</kbd>
            </Button>
            {hasHistory && (
              <Button
                icon={<Icon name="list" />}
                onClick={() => {
                  openNewSession({ tab: 'history' });
                }}
              >
                继续历史对话
              </Button>
            )}
            <Button onClick={openAccounts}>管理账号</Button>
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
