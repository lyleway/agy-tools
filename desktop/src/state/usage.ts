/**
 * [INPUT]
 * - bridge::getBridge (POS: 后端桥入口)
 * - domain/usage::UsagePeriod, UsageReports (POS: 用量报告的数据)
 * - state/ui::errorMessage (POS: 界面状态)
 * [OUTPUT]
 * - useUsage: 用量统计状态仓库
 * [POS] 用量统计。一次读出四个时间范围的报告，切换范围不再向后端要；再次打开面板时先显示上一次读到的
 *       数字、同时在后台重读，读不出来就保留旧数字并说明原因。不轮询，只在打开与手动刷新时读。
 */

import { create } from 'zustand';
import { getBridge } from '../bridge';
import type { UsagePeriod, UsageReports } from '../domain/usage';
import { errorMessage } from './ui';

interface UsageState {
  /** The last reading that worked; null until one has. */
  reports: UsageReports | null;
  /** When `reports` was read, in epoch milliseconds; 0 until it was. */
  readAt: number;
  /** Why the last reading failed, for the panel to say; empty when it did not. */
  failure: string;
  /** A reading is under way. */
  loading: boolean;
  /** The period the panel shows; kept while the app runs. */
  period: UsagePeriod;
  /** Reads the reports again; while a reading is under way, that one reports and this does nothing. */
  load: () => Promise<void>;
  choosePeriod: (period: UsagePeriod) => void;
}

export const useUsage = create<UsageState>()((set, get) => ({
  reports: null,
  readAt: 0,
  failure: '',
  loading: false,
  period: '7d',

  load: async () => {
    if (get().loading) return;
    set({ loading: true });
    try {
      set({ reports: await getBridge().usage(), readAt: Date.now(), failure: '' });
    } catch (error) {
      set({ failure: errorMessage(error) });
    } finally {
      set({ loading: false });
    }
  },

  choosePeriod: (period) => {
    set({ period });
  },
}));
