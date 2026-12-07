/**
 * Which models each account may select. The lists differ from account to account, and agy
 * refuses to start on a model its account does not list, so a session's account and model
 * have to fit each other.
 *
 * [INPUT]
 * - domain/types::Account, Model (POS: 领域类型)
 * [OUTPUT]
 * - listed / offers / capable / canRun: 账号的清单、是否提供某模型、是否可运行
 * - modelName: 模型 id 对应的显示名
 * [POS] 账号模型清单判定。判断账号能否运行某个模型；清单未知（桥未回报）时不下结论。
 */

import type { Account, Model } from './types';

/** The models agy lets the account select; `null` until agy has listed them for it. */
export function listed(account: Account): readonly Model[] | null {
  return account.available_models ?? null;
}

export function offers(account: Account, modelId: string): boolean {
  return listed(account)?.some((model) => model.id === modelId) ?? false;
}

/**
 * The accounts of `pool` a session on `modelId` can move between. Only once an account of
 * `everyone` (every listed account, as the core judges it) is known to list the model does it
 * narrow the choice: an id that appears in no list may just not have been read yet, and then the
 * whole pool stays in play. An account whose list is unknown is left out of a narrowed choice, as
 * it cannot be shown to offer the model.
 */
export function capable(
  pool: readonly Account[],
  modelId: string,
  everyone: readonly Account[] = pool,
): readonly Account[] {
  if (modelId === '' || !everyone.some((account) => offers(account, modelId))) return pool;
  return pool.filter((account) => offers(account, modelId));
}

/**
 * Whether a session on `modelId` can start on `account`. Only an account whose list is known
 * and lacks the model is ruled out: that is the case agy refuses; with no list, agy decides.
 */
export function canRun(account: Account, modelId: string): boolean {
  const models = listed(account);
  return modelId === '' || models === null || models.some((model) => model.id === modelId);
}

/** The name agy gives `modelId`, from the first account that lists it. */
export function modelName(accounts: readonly Account[], modelId: string): string | undefined {
  for (const account of accounts) {
    const found = listed(account)?.find((model) => model.id === modelId);
    if (found) return found.name;
  }
  return undefined;
}
