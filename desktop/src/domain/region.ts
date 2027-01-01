/**
 * What Google said about where an account is served, and where Google itself names the country.
 *
 * [INPUT]
 * - domain/quota::Tone (POS: 额度读取与自动选号)
 * - domain/types::Account (POS: 领域类型)
 * [OUTPUT]
 * - Region / regionOf / countryPageUrl: 地区判定与国家页面地址
 * - REGION_MARK / RESTRICTED_NOTE: 地区标记与受限说明文案
 * [POS] 账号地区。Google 对账号所在地区的判定，以及 Google 自己说明所属国家的页面地址。
 */

import type { Tone } from './quota';
import type { Account } from './types';

/** Google's verdict on the account's location; unknown until a quota answer carries one. */
export type Region = 'supported' | 'restricted' | 'unknown';

export const REGION_MARK: Record<Exclude<Region, 'unknown'>, { label: string; tone: Tone }> = {
  supported: { label: '地区可用', tone: 'good' },
  restricted: { label: '地区受限', tone: 'warn' },
};

/** Says whose verdict this is: agy reports the refusal, never the country behind it. */
export const RESTRICTED_NOTE = 'Google 判定该账号所在地区暂不支持 Antigravity。';

const COUNTRY_PAGE =
  'https://policies.google.com/country-association-form?source=policies-site&pageId=none';

/** A quota report means Google accepted the account's location; a refusal names it unsupported. */
export function regionOf({ quota }: Account): Region {
  if (quota.state === 'ok') return 'supported';
  return quota.state === 'unsupported_region' ? 'restricted' : 'unknown';
}

/** Google's page naming the country an account is associated with; `authuser` picks the account. */
export function countryPageUrl(email: string): string {
  return `${COUNTRY_PAGE}&authuser=${encodeURIComponent(email)}`;
}
