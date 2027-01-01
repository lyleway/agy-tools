/**
 * Rotation groups: the accounts automatic switching moves a session between. An account is in at
 * most one group, and a session only moves between the accounts of its own group. The core names,
 * stores and normalizes the groups; this only reads them.
 *
 * [INPUT]
 * - domain/types::Account, AccountsSnapshot (POS: 领域类型)
 * [OUTPUT]
 * - autoTarget / autoGroup: 会话目标 `auto:<分组>` 的组成与解析
 * - normalizeStoredTarget: 把本地保存里的裸 `auto`（没有分组名的「在全部账号间轮换」）读成 `auto:默认`
 * - groupNames / membersOf / switchableGroups: 在用的分组、其账号、以及能用来自动换号的分组
 * - withAppAutoGroup: 设定或清除快照里桌面应用自动换号用的分组
 * - GROUP_NAME_MAX: 分组名的长度上限
 * [POS] 轮换分组。把账号按用户命名的分组归拢，并约定自动轮换会话的目标写法（含本地保存里裸 `auto` 的读法）；
 *       不在任何分组里的账号不参与自动轮换。
 */

import type { Account, AccountsSnapshot } from './types';

const AUTO_PREFIX = 'auto:';

/** The target a bare `auto` stands for in storage: rotating in the whole pool, with no group named. */
const WHOLE_POOL_TARGET = 'auto';

/**
 * Where the core puts the accounts of that pool on its first read of the groups
 * (`rotation_groups.DEFAULT_GROUP`).
 */
const WHOLE_POOL_GROUP = '默认';

/** The longest group name the core accepts; it checks every name, this only stops typing there. */
export const GROUP_NAME_MAX = 24;

/** The session target that rotates inside `group`; any other target is an account's e-mail. */
export function autoTarget(group: string): string {
  return `${AUTO_PREFIX}${group}`;
}

/** The group an automatic session target rotates in; null when the target is an account. */
export function autoGroup(target: string): string | null {
  return target.startsWith(AUTO_PREFIX) ? target.slice(AUTO_PREFIX.length) : null;
}

/**
 * A target read back from storage, in the spelling used now: the bare `auto` rotates in the group
 * the core puts the whole pool in. Any other target (an e-mail, an `auto:<group>`) is as it is.
 */
export function normalizeStoredTarget(stored: string): string {
  return stored === WHOLE_POOL_TARGET ? autoTarget(WHOLE_POOL_GROUP) : stored;
}

/** The groups in use, in the order their first account is listed. */
export function groupNames(accounts: readonly Account[]): string[] {
  const names = new Set<string>();
  for (const { rotation_group: group } of accounts) {
    if (group !== null) names.add(group);
  }
  return [...names];
}

/** The accounts in `group`, in list order. */
export function membersOf(accounts: readonly Account[], group: string): Account[] {
  return accounts.filter((account) => account.rotation_group === group);
}

/** The groups with at least two accounts: a lone account has nobody to give way to. */
export function switchableGroups(accounts: readonly Account[]): string[] {
  return groupNames(accounts).filter((group) => membersOf(accounts, group).length >= 2);
}

/** The snapshot with the Antigravity app's automatic-switching group chosen, or cleared by null. */
export function withAppAutoGroup(snapshot: AccountsSnapshot, group: string | null): AccountsSnapshot {
  const next = { ...snapshot };
  if (group === null) delete next.app_auto_group;
  else next.app_auto_group = group;
  return next;
}
