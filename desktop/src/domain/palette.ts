/**
 * Each account keeps one colour everywhere it appears, so sessions and quota bars can be
 * told apart at a glance.
 *
 * [INPUT] 无项目内依赖
 * [OUTPUT]
 * - assignColors / colorOf / ColorAssignments: 分配与读取账号颜色，以及账号邮箱到色板序号的映射
 * - PALETTE / NEUTRAL: 色板与中性色
 * [POS] 账号配色。给每个账号一个固定颜色，会话与额度条处处一致。
 */

export const PALETTE = [
  '#2dd4bf',
  '#a78bfa',
  '#fbbf24',
  '#fb7185',
  '#38bdf8',
  '#a3e635',
  '#fb923c',
  '#f472b6',
] as const;

export const NEUTRAL = '#8b8fa3';

/** E-mail -> index in the palette. */
export type ColorAssignments = Record<string, number>;

/**
 * Keeps every existing assignment and gives each new account the first colour nobody uses
 * (the least used one once all are taken). Colours never change when accounts are removed.
 */
export function assignColors(
  current: ColorAssignments,
  emails: readonly string[],
): ColorAssignments {
  const next: ColorAssignments = { ...current };
  const uses = (index: number) => emails.filter((email) => next[email] === index).length;
  for (const email of emails) {
    if (next[email] !== undefined) continue;
    let chosen = 0;
    for (let index = 1; index < PALETTE.length && uses(chosen) > 0; index++) {
      if (uses(index) < uses(chosen)) chosen = index;
    }
    next[email] = chosen;
  }
  return next;
}

export function colorOf(assignments: ColorAssignments, email: string): string {
  const index = assignments[email];
  return (index === undefined ? undefined : PALETTE[index]) ?? NEUTRAL;
}
