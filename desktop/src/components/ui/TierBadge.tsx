/**
 * [INPUT]
 * - domain/tier::tierMark (POS: 会员类型)
 * - domain/types::TierInfo (POS: 领域类型)
 * [OUTPUT]
 * - TierBadge: 会员等级徽标
 * [POS] 会员等级徽标。账号订阅等级（Ultra / Pro / Plus / Free）的统一标记，所有账号出现处外观一致；未知时不显示。
 */

import { tierMark } from '../../domain/tier';
import type { TierInfo } from '../../domain/types';

/** Subscription tier pill (Ultra / Pro / Plus / Free) shown wherever accounts appear; hidden when unknown. */
export function TierBadge({ tier }: { tier: TierInfo | undefined }) {
  const mark = tierMark(tier);
  if (mark === null) return null;
  return (
    <span className={`tier-badge tier-badge--${mark.kind}`} title={tier?.name || undefined}>
      {mark.label}
    </span>
  );
}
