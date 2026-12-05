/**
 * What the update prompt is about: the release the backend found and how often to look for one.
 *
 * [INPUT]
 * - ../../package.json::version (POS: 当前应用版本)
 * [OUTPUT]
 * - ReleaseUpdate: 后端检查到的新版本信息，含发布说明
 * - CURRENT_VERSION / UPDATE_CHECK_INTERVAL_MS / UPDATE_FOCUS_COOLDOWN_MS: 当前版本与后台检查节奏
 * [POS] 更新检查的数据与节奏。新版本由后端对比 GitHub 最新 Release 得出，这里只定义交给界面的信息与检查间隔。
 */

import pkg from '../../package.json';

export interface ReleaseUpdate {
  version: string;
  url: string;
  download_url?: string | null;
  sha256?: string | null;
  /** What the release changes, in the release description's own markup. */
  notes?: string | null;
}

export const CURRENT_VERSION = pkg.version;
export const UPDATE_CHECK_INTERVAL_MS = 6 * 3_600_000;
export const UPDATE_FOCUS_COOLDOWN_MS = 30 * 60_000;
