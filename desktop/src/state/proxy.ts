/**
 * [INPUT]
 * - bridge::getBridge (POS: 后端桥入口)
 * - domain/proxy::parseProxyInput, ProxyChange, ProxyStatus (POS: 网络代理规则)
 * - state/prefs::forgetLegacyProxy, rememberRecentProxy, takeLegacyProxy (POS: 本地偏好)
 * - state/ui::errorMessage (POS: 界面状态)
 * [OUTPUT]
 * - useProxy: 网络代理设置的状态仓库
 * [POS] 网络代理设置。代理由核心保存，终端和本应用共用同一份：这里读取它此刻会让会话走哪个代理、
 *       按用户的选择修改它，并在启动时把旧版本只存在本应用里的默认代理交给核心。
 */

import { create } from 'zustand';
import { getBridge } from '../bridge';
import { parseProxyInput } from '../domain/proxy';
import type { ProxyChange, ProxyStatus } from '../domain/proxy';
import { forgetLegacyProxy, rememberRecentProxy, takeLegacyProxy } from './prefs';
import { errorMessage } from './ui';

interface ProxyState {
  status: ProxyStatus | null;
  /** Why the setting could not be read; empty while it can. */
  problem: string;
  working: boolean;
  load: () => Promise<void>;
  /** Rejects with the reason when the core refuses a change; the setting is read again then. */
  apply: (change: ProxyChange) => Promise<void>;
  /** Hands the default proxy an earlier version kept here over to the core, once. */
  adoptLegacy: () => Promise<void>;
}

const sameHosts = (a: readonly string[], b: readonly string[]): boolean =>
  a.length === b.length && a.every((host, index) => host === b[index]);

export const useProxy = create<ProxyState>((set, get) => {
  // Counts the changes made, so that a read begun before one cannot put its older answer over it.
  let revision = 0;

  return {
    status: null,
    problem: '',
    working: false,

    load: async () => {
      const asked = revision;
      try {
        const status = await getBridge().proxyStatus();
        if (revision === asked) set({ status, problem: '' });
      } catch (error) {
        if (revision === asked) set({ problem: errorMessage(error) });
      }
    },

    apply: async (change) => {
      const bridge = getBridge();
      revision += 1;
      set({ working: true });
      try {
        let status = await bridge.proxySet(change.mode, change.url);
        if (change.bypass !== undefined && !sameHosts(status.bypass, change.bypass)) {
          status = await bridge.proxyBypass(change.bypass);
        }
        revision += 1;
        set({ status, problem: '' });
        if (change.mode === 'manual') rememberRecentProxy(status.url);
      } catch (error) {
        await get().load();
        throw error;
      } finally {
        set({ working: false });
      }
    },

    adoptLegacy: async () => {
      const legacy = takeLegacyProxy();
      await get().load();
      const { status } = get();
      // The setting could not be read: the address is kept for the next start.
      if (status === null) return;
      const address = parseProxyInput(legacy);
      // Only a setting nobody touched is replaced; one the user chose in the core stays.
      if (address.ok && address.value !== '' && status.mode === 'off' && status.url === '') {
        try {
          const adopted = await getBridge().proxySet('manual', address.value);
          revision += 1;
          set({ status: adopted });
        } catch {
          return;
        }
      }
      forgetLegacyProxy();
    },
  };
});
