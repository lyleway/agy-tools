/**
 * What the usage panel says about the numbers it shows: why there are none, what they leave out,
 * what the cost is made of. Plain words, the same as the text report's.
 *
 * [INPUT]
 * - domain/usage::UsageReport (POS: 用量报告的数据)
 * - domain/usageFormat::count, money, shortDate (POS: 用量数字的写法)
 * [OUTPUT]
 * - Emptiness: 报告为空时的原因分类
 * - emptiness: 整份报告没有用量时，说明为什么
 * - periodRange: 一个时间范围的起止日期
 * - pendingNote / coverageNotes: 数字还不完整、没统计在内的部分
 * - costNote: 估算费用与它的来源、性质
 * [POS] 用量报告的文案。数字旁必须交代的话：哪里不完整、哪里没统计、费用只是估算，一个部分从不冒充整体。
 */

import type { UsageReport } from './usage';
import { count, money, shortDate } from './usageFormat';

export interface Emptiness {
  title: string;
  detail: string;
}

/** Why a report of no use at all has nothing to show, or null when agy has been used. */
export function emptiness(report: UsageReport): Emptiness | null {
  if (report.overview.everything.requests > 0) return null;
  const { databases, unrecognized, damaged } = report.coverage;
  if (databases > 0 && unrecognized === databases) {
    return {
      title: '暂时没法统计',
      detail: '这个版本的 agy管家 读不懂 agy 保存用量的方式，请更新 agy管家',
    };
  }
  if (damaged > 0) {
    return {
      title: '暂时没法统计',
      detail: `有 ${count(damaged)} 条记录读不懂，没有统计在内`,
    };
  }
  return { title: '还没有用量记录', detail: '用 agy 聊几句之后再来看' };
}

/** `12-12 至 12-18` for a period with a start; nothing for today, which is one day. */
export function periodRange(report: UsageReport): string {
  if (report.since === null || report.period === 'today') return '';
  return `${shortDate(report.since)} 至 ${shortDate(report.today)}`;
}

/** Said above the numbers while some conversations are not read yet; empty when all are. */
export function pendingNote(report: UsageReport): string {
  const { pending } = report.coverage;
  return pending > 0 ? `还有 ${count(pending)} 个对话没有读完，下面的数字还不完整；过一会儿再看会更完整` : '';
}

/** What the numbers leave out, one sentence each. */
export function coverageNotes(report: UsageReport): string[] {
  const { coverage, cost, models } = report;
  const notes: string[] = [];
  if (coverage.unrecognized > 0) {
    notes.push(`有 ${count(coverage.unrecognized)} 个对话的记录格式认不出来，没有统计在内`);
  }
  if (coverage.damaged > 0) notes.push(`有 ${count(coverage.damaged)} 条记录读不懂，没有统计在内`);
  if (cost.unpriced_requests > 0) {
    const named = models.filter((model) => model.cost === null && model.id !== '');
    const names = named.length > 0 ? `：${named.map((model) => model.id).join('、')}` : '';
    notes.push(`有 ${count(cost.unpriced_requests)} 次请求的模型没有价格，没有计入费用${names}`);
  }
  const ignored = cost.custom_prices_ignored;
  if (ignored.length > 0) {
    const names = ignored.map((name) => (name === '' ? '（没有名字）' : name)).join('、');
    notes.push(`有 ${count(ignored.length)} 项自定价格没有生效（写法不对或数字不合理）：${names}`);
  }
  return notes;
}

/**
 * The estimated cost and what it is: a number worked out from public prices, not a bill. Null
 * when there is nothing to say (no use, or no price anywhere and nothing unpriced either).
 */
export function costNote(report: UsageReport): { amount: string; why: string } | null {
  const { cost } = report;
  if (cost.estimated > 0) {
    const saved = cost.cache_saved >= 0.005 ? `（缓存省下约 ${money(cost.cache_saved)}）` : '';
    return {
      amount: `估算费用 ${money(cost.estimated)}${saved}`,
      why: `按 ${cost.prices_source} 在 ${cost.prices_date} 的公开价目折算，不是账单；agy 用的是订阅额度，不会按这个数收费`,
    };
  }
  if (cost.unpriced_requests > 0) {
    return { amount: '没法估算费用', why: '这些模型都没有价格' };
  }
  return null;
}
