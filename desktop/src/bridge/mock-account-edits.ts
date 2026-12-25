/**
 * Editing one account in the simulated bridge: its rotation group, weight, alias and local
 * subscription details, refused the way the core refuses them.
 *
 * [INPUT]
 * - bridge/types::Bridge (POS: 后端桥接口)
 * - domain/accountTraits::ALIAS_MAX, WEIGHT_MAX, WEIGHT_MIN (POS: 账号的权重与别名)
 * - domain/rotation::GROUP_NAME_MAX (POS: 轮换分组)
 * - domain/subscription::hasSubscription, subscriptionProblem, trimSubscription (POS: 账号订阅档案)
 * - domain/types::Account, AccountsSnapshot (POS: 领域类型)
 * [OUTPUT]
 * - createMockAccountEdits: 模拟桥里设置轮换分组、权重、别名与订阅档案的部分
 * [POS] 模拟桥的账号编辑部分。取舍与核心一致：分组名整理空白并并入已有的同名分组，权重只收 1 到 100，
 *       别名有固定的写法且不能与别的账号重名（不分大小写），订阅档案按核心同样的规则校验并在清空时移除。
 */

import { ALIAS_MAX, WEIGHT_MAX, WEIGHT_MIN } from '../domain/accountTraits';
import { GROUP_NAME_MAX } from '../domain/rotation';
import { hasSubscription, subscriptionProblem, trimSubscription } from '../domain/subscription';
import type { Account, AccountsSnapshot } from '../domain/types';
import type { Bridge } from './types';

export type MockAccountEdits = Pick<
  Bridge,
  'setRotationGroup' | 'setWeight' | 'setAlias' | 'setSubscription'
>;

const ALIAS_SHAPE = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;

function weightProblem(weight: number): string | null {
  return Number.isInteger(weight) && weight >= WEIGHT_MIN && weight <= WEIGHT_MAX
    ? null
    : `权重要在 ${String(WEIGHT_MIN)} 到 ${String(WEIGHT_MAX)} 之间；不想让账号参与自动换号，请把它移出轮换分组`;
}

function aliasProblem(accounts: readonly Account[], email: string, alias: string): string | null {
  if (alias === '') return null;
  if (alias.length > ALIAS_MAX || !ALIAS_SHAPE.test(alias) || /^\d+$/.test(alias)) {
    return `别名只能用字母、数字、点、下划线和短横线，以字母或数字开头，最长 ${String(ALIAS_MAX)} 个字符，而且不能全是数字（数字是账号的序号）`;
  }
  const owner = accounts.find(
    (item) => item.email !== email && item.alias.toLowerCase() === alias.toLowerCase(),
  );
  return owner === undefined ? null : `别名「${alias}」已经是 ${owner.email} 的了，请换一个`;
}

export function createMockAccountEdits(
  read: () => AccountsSnapshot,
  write: (snapshot: AccountsSnapshot) => void,
  answer: <T>(value: T) => Promise<T>,
): MockAccountEdits {
  const change = (email: string, patch: Partial<Account>) => {
    const snapshot = read();
    write({
      ...snapshot,
      accounts: snapshot.accounts.map((item) =>
        item.email === email ? { ...item, ...patch } : item,
      ),
    });
  };

  return {
    setRotationGroup: (email, group) => {
      // Like the core: spaces collapse, and a name spelled like an existing group joins it.
      const name = group.split(/\s+/).filter(Boolean).join(' ');
      if (name.length > GROUP_NAME_MAX) {
        return Promise.reject(new Error(`分组名最多 ${String(GROUP_NAME_MAX)} 个字，且不能含有特殊字符`));
      }
      const joined = read().accounts.find(
        (item) => item.rotation_group?.toLowerCase() === name.toLowerCase(),
      )?.rotation_group;
      const stored = name === '' ? null : (joined ?? name);
      change(email, { rotation_group: stored });
      return answer(stored);
    },

    setWeight: (email, weight) => {
      const problem = weightProblem(weight);
      if (problem !== null) return Promise.reject(new Error(problem));
      change(email, { weight });
      return answer(weight);
    },

    setAlias: (email, alias) => {
      const problem = aliasProblem(read().accounts, email, alias);
      if (problem !== null) return Promise.reject(new Error(problem));
      change(email, { alias });
      return answer(alias);
    },

    setSubscription: (email, subscription) => {
      const cleaned = trimSubscription(subscription);
      const problem = subscriptionProblem(cleaned);
      if (problem !== null) return Promise.reject(new Error(problem));
      const snapshot = read();
      write({
        ...snapshot,
        accounts: snapshot.accounts.map((item) => {
          if (item.email !== email) return item;
          const next = { ...item };
          if (hasSubscription(cleaned)) next.subscription = cleaned;
          else delete next.subscription;
          return next;
        }),
      });
      return answer(hasSubscription(cleaned) ? cleaned : null);
    },
  };
}