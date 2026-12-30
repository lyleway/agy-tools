/**
 * What the update prompt is about: the release the backend found and how often to look for one.
 *
 * [INPUT]
 * - ../../package.json::version (POS: 当前应用版本)
 * [OUTPUT]
 * - ReleaseUpdate: 后端检查到的新版本信息，含安装包地址与 SHA-256
 * - AgyCliVersion: 官方 agy CLI 的本机版本与最新版（读不到为 null，表示未知）
 * - CURRENT_VERSION / UPDATE_CHECK_INTERVAL_MS / UPDATE_FOCUS_COOLDOWN_MS /
 *   UPDATE_FAILURE_RETRY_MS: 当前版本与后台检查节奏（失败时按更短的间隔重试）
 * [POS] 更新检查的数据与节奏。新版本由后端解析 GitHub 最新 Release 的更新清单得出，这里只定义交给界面的信息与检查间隔。
 */

import pkg from '../../package.json';

export interface ReleaseUpdate {
  version: string;
  /** The release page on GitHub, opened when the user asks what changed. */
  url: string;
  /** The HTTPS installer URL on GitHub Releases. */
  download_url: string;
  /** The installer's 64-character hexadecimal SHA-256 digest. */
  sha256: string;
}

/** What the core reports about the official agy CLI; a null version means unknown. */
export interface AgyCliVersion {
  agy_installed: boolean;
  installed_version: string | null;
  latest_version: string | null;
  auto_update_enabled: boolean;
  /** Whether the newest version is newer than the installed one; null when either is unknown. */
  update_available: boolean | null;
}

export const CURRENT_VERSION = pkg.version;
export const UPDATE_CHECK_INTERVAL_MS = 6 * 3_600_000;
export const UPDATE_FOCUS_COOLDOWN_MS = 30 * 60_000;
/** How soon a failed check may be retried on the next focus, instead of the full cooldown. */
export const UPDATE_FAILURE_RETRY_MS = 60_000;
