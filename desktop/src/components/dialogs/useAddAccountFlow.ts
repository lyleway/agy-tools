/**
 * [INPUT]
 * - bridge::getBridge (POS: 后端桥入口)
 * - state/accounts::useAccounts (POS: 账号状态)
 * - state/ui::errorMessage (POS: 界面状态)
 * [OUTPUT]
 * - useAddAccountFlow: 添加账号流程钩子
 * - AddAccountPhase: 流程阶段类型
 * [POS] 添加账号流程。一次添加账号尝试：启动、跟随事件、被放弃时取消；添加成功后立即核对该账号。
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { getBridge } from '../../bridge';
import { useAccounts } from '../../state/accounts';
import { errorMessage } from '../../state/ui';

export type AddAccountPhase =
  | { kind: 'starting' }
  | { kind: 'waiting' }
  | { kind: 'sign-in'; url: string; deadline: number; checking: boolean; opened: boolean }
  | { kind: 'added'; email: string; isNew: boolean }
  | { kind: 'failed'; message: string };

const INCOMPLETE = '添加没有完成，请重试';

/** Whether the browser really opened the page; the dialog says so either way. */
function openInBrowser(url: string): Promise<boolean> {
  return getBridge()
    .openUrl(url)
    .then(
      () => true,
      () => false,
    );
}

/** One attempt at adding an account: start it, follow its events, cancel it when abandoned. */
export function useAddAccountFlow() {
  const [phase, setPhase] = useState<AddAccountPhase>({ kind: 'starting' });
  /** The backend has an attempt under way. */
  const running = useRef(false);

  const launch = useCallback(() => {
    running.current = true;
    getBridge()
      .startAddAccount()
      .catch((error: unknown) => {
        running.current = false;
        setPhase({ kind: 'failed', message: errorMessage(error) });
      });
  }, []);

  const retry = useCallback(() => {
    setPhase({ kind: 'starting' });
    launch();
  }, [launch]);

  useEffect(() => {
    const bridge = getBridge();
    const unsubscribe = bridge.onAddAccount((event) => {
      switch (event.event) {
        case 'waiting':
          setPhase((current) => (current.kind === 'starting' ? { kind: 'waiting' } : current));
          break;
        case 'url': {
          const { url } = event;
          const deadline = Date.now() + event.expires_in * 1000;
          void openInBrowser(url).then((opened) => {
            setPhase((current) =>
              current.kind === 'starting' || current.kind === 'waiting'
                ? { kind: 'sign-in', url, deadline, checking: false, opened }
                : current,
            );
          });
          break;
        }
        case 'added':
          running.current = false;
          setPhase({ kind: 'added', email: event.email, isNew: event.is_new });
          void useAccounts.getState().reload();
          // The account's login just changed, so what was saved for it says nothing about it now.
          void useAccounts.getState().verifyAccount(event.email);
          break;
        case 'error':
          running.current = false;
          setPhase({ kind: 'failed', message: event.message });
          break;
        case 'cancelled':
          running.current = false;
          break;
        case 'exit':
          if (running.current) {
            running.current = false;
            setPhase((current) =>
              current.kind === 'added' || current.kind === 'failed'
                ? current
                : { kind: 'failed', message: INCOMPLETE },
            );
          }
          break;
      }
    });
    launch();
    return () => {
      unsubscribe();
      if (running.current) void bridge.cancelAddAccount();
    };
  }, [launch]);

  const submitCode = useCallback((code: string) => {
    setPhase((current) => (current.kind === 'sign-in' ? { ...current, checking: true } : current));
    getBridge()
      .submitAuthCode(code)
      .catch((error: unknown) => {
        running.current = false;
        setPhase({ kind: 'failed', message: errorMessage(error) });
      });
  }, []);

  const reopen = useCallback((url: string) => {
    void openInBrowser(url).then((opened) => {
      setPhase((current) => (current.kind === 'sign-in' ? { ...current, opened } : current));
    });
  }, []);

  return { phase, submitCode, reopen, retry };
}
