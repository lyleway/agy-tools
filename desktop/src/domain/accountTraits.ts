/**
 * What the user can tell about one account besides its login: how strongly automatic switching
 * prefers it (its weight) and the short name that stands for it (its alias). The core checks
 * both; the window only reads what is typed and knows the limits, to stop typing there.
 *
 * [INPUT] 无项目内依赖
 * [OUTPUT]
 * - WEIGHT_MIN / WEIGHT_MAX / WEIGHT_DEFAULT / ALIAS_MAX: 权重的范围与默认值、别名的长度上限
 * - parseWeight: 把输入框里的文字读成整数；读不成整数给出 null（范围由核心把关）
 * [POS] 账号的权重与别名。与核心一致的范围与默认值，以及输入框里文字的读法。
 */

export const WEIGHT_MIN = 1;
export const WEIGHT_MAX = 100;
/** The weight of an account nobody gave one. */
export const WEIGHT_DEFAULT = 50;
/** The longest alias the core accepts. */
export const ALIAS_MAX = 32;

/** The whole number typed; null for anything else. 0 and 101 are read as they are: the core refuses them. */
export function parseWeight(text: string): number | null {
  const typed = text.trim();
  return /^\d{1,9}$/.test(typed) ? Number(typed) : null;
}
