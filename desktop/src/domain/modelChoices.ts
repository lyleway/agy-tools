/**
 * The model choice of the new-session dialog: what the accounts a session may start on can run.
 *
 * [INPUT]
 * - domain/catalog::canRun, listed (POS: 账号模型清单判定)
 * - domain/quota::FAMILY_LABEL, familyOf, rotationPool, selectable (POS: 额度读取与自动选号)
 * - domain/types::Account, AUTO, Family (POS: 领域类型)
 * [OUTPUT]
 * - startCandidates / canStartOn: 候选账号与能否在某账号上开始
 * - modelChoices / isOffered / baseModelGroups / pickVariant / splitModelName: 分组与两级模型选项
 * - ModelOption / ModelGroup / ModelChoices / BaseModelOption / BaseModelGroup / ModelVariant: 选项类型
 * [POS] 新会话候选与模型选项。按所选账号（或自动轮换的参与者）算出新会话的候选账号与模型选项，
 *       并统计每个模型有几个账号提供。
 */

import { canRun, listed } from './catalog';
import { FAMILY_LABEL, familyOf, rotationPool, selectable } from './quota';
import type { Account, Family } from './types';
import { AUTO } from './types';

export interface ModelOption {
  id: string;
  name: string;
  /** How many of the accounts considered list this model. */
  count: number;
}

export interface ModelGroup {
  /** The family's name; `null` for models that belong to none, which are listed unlabelled. */
  label: string | null;
  options: ModelOption[];
}

export interface ModelChoices {
  groups: ModelGroup[];
  /** How many of the accounts considered have a model list at all. */
  known: number;
}

export interface ModelVariant {
  id: string;
  depth: string | null;
  count: number;
}

export interface BaseModelOption {
  key: string;
  name: string;
  count: number;
  variants: ModelVariant[];
}

export interface BaseModelGroup {
  label: string | null;
  options: BaseModelOption[];
}

const THINKING_DEPTH_RE = /^(.*?)\s*\((Minimal|Low|Medium|High|XHigh)\)$/i;
const DEPTH_ORDER: Record<string, number> = {
  Minimal: 0,
  Low: 1,
  Medium: 2,
  High: 3,
  XHigh: 4,
};

/** Normalize casing of a thinking depth token (e.g. `xhigh` -> `XHigh`). */
function normalizeDepth(raw: string): string {
  const lower = raw.toLowerCase();
  if (lower === 'xhigh') return 'XHigh';
  return lower.charAt(0).toUpperCase() + lower.slice(1);
}

/** Split a model display name into its base name and optional thinking depth. */
export function splitModelName(name: string): { baseName: string; depth: string | null } {
  const match = THINKING_DEPTH_RE.exec(name.trim());
  const baseName = match?.[1];
  const rawDepth = match?.[2];
  if (!baseName || !rawDepth) return { baseName: name, depth: null };
  return { baseName, depth: normalizeDepth(rawDepth) };
}

/** Pick the default variant when switching to a base model, preserving `preferredDepth` if offered. */
export function pickVariant(
  variants: readonly ModelVariant[],
  preferredDepth: string | null = null,
): ModelVariant | undefined {
  if (preferredDepth !== null) {
    const matched = variants.find((v) => v.depth === preferredDepth);
    if (matched) return matched;
  }
  return (
    variants.find((v) => v.depth === 'Medium') ??
    variants.find((v) => v.depth === 'High') ??
    variants[0]
  );
}

/** Collapse flat model variants into base models with sorted thinking depths per family group. */
export function baseModelGroups(choices: ModelChoices): BaseModelGroup[] {
  return choices.groups.map((group) => {
    const byBase = new Map<string, BaseModelOption>();
    for (const option of group.options) {
      const { baseName, depth } = splitModelName(option.name);
      const variant: ModelVariant = { id: option.id, depth, count: option.count };
      const existing = byBase.get(baseName);
      if (existing) {
        existing.variants.push(variant);
        existing.count = Math.max(existing.count, option.count);
      } else {
        byBase.set(baseName, { key: baseName, name: baseName, count: option.count, variants: [variant] });
      }
    }
    const options = Array.from(byBase.values()).map((base) => {
      const only = base.variants[0];
      if (base.variants.length === 1 && only && only.depth !== null) {
        // Keep the full display name when a model has only one variant (e.g. GPT-OSS 120B (Medium)).
        const original = group.options.find((opt) => opt.id === only.id);
        return { ...base, name: original ? original.name : base.name };
      }
      const sorted = [...base.variants].sort(
        (a, b) => (DEPTH_ORDER[a.depth ?? ''] ?? 99) - (DEPTH_ORDER[b.depth ?? ''] ?? 99),
      );
      return { ...base, variants: sorted };
    });
    return { label: group.label, options };
  });
}

const FAMILY_ORDER: readonly (Family | null)[] = ['gemini', 'claude', null];

/** The accounts a session may start on: the one picked, or the rotation for auto rotation. */
export function startCandidates(accounts: readonly Account[], choice: string): readonly Account[] {
  return choice === AUTO ? rotationPool(accounts) : accounts.filter((a) => a.email === choice);
}

/**
 * Whether a session may be pinned to `account`. When `modelFixed` (a conversation being moved
 * on) the account also has to be able to run the model the conversation uses.
 */
export function canStartOn(account: Account, model: string, modelFixed: boolean): boolean {
  return selectable(account) && (!modelFixed || canRun(account, model));
}

/**
 * The models any of `candidates` can run, grouped by family and in the order agy lists them
 * (the first account's list first). A candidate whose list is unknown adds nothing.
 */
export function modelChoices(candidates: readonly Account[]): ModelChoices {
  const found = new Map<string, { name: string; count: number }>();
  let known = 0;
  for (const account of candidates) {
    const models = listed(account);
    if (models === null) continue;
    known += 1;
    for (const { id, name } of models) {
      const entry = found.get(id);
      if (entry) entry.count += 1;
      else found.set(id, { name, count: 1 });
    }
  }
  const byFamily = new Map<Family | null, ModelOption[]>();
  for (const [id, { name, count }] of found) {
    const family = familyOf(id);
    byFamily.set(family, [...(byFamily.get(family) ?? []), { id, name, count }]);
  }
  const groups = FAMILY_ORDER.flatMap((family) => {
    const options = byFamily.get(family);
    return options ? [{ label: family === null ? null : FAMILY_LABEL[family], options }] : [];
  });
  return { groups, known };
}

export function isOffered(choices: ModelChoices, modelId: string): boolean {
  return choices.groups.some((group) => group.options.some((option) => option.id === modelId));
}
