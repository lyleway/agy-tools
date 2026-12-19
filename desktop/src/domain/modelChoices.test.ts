import { describe, expect, it } from 'vitest';
import {
  baseModelGroups,
  canStartChoice,
  canStartOn,
  groupStart,
  isOffered,
  modelChoices,
  pickVariant,
  splitModelName,
  startCandidates,
} from './modelChoices';
import { autoTarget } from './rotation';
import type { Account, Model } from './types';

const FLASH = { id: 'gemini-3.8-flash-low', name: 'Gemini 3.8 Flash (Low)' };
const SONNET = { id: 'claude-sonnet-4-6', name: 'Claude Sonnet 4.6 (Thinking)' };
const GPT = { id: 'gpt-oss-120b-medium', name: 'GPT-OSS 120B (Medium)' };
const NEON = { id: 'gemini-4-neon-high', name: 'Gemini 4 Neon (High)' };
const OTHER = { id: 'mystery-1', name: 'Mystery' };

function account(email: string, available?: Model[], overrides: Partial<Account> = {}): Account {
  return {
    email,
    auth_method: 'consumer',
    has_login: true,
    rotation_group: 'Pro',
    weight: 50,
    alias: '',
    quota: { state: 'ok' },
    ...(available === undefined ? {} : { available_models: available }),
    ...overrides,
  };
}

describe('startCandidates', () => {
  const accounts = [
    account('a'),
    account('b', undefined, { rotation_group: 'Free' }),
    account('c'),
    account('d', undefined, { rotation_group: null }),
    account('e', undefined, { has_login: false }),
  ];
  const emails = (choice: string) => startCandidates(accounts, choice).map((a) => a.email);

  it('is the usable accounts of the group for a rotating choice', () => {
    expect(emails(autoTarget('Pro'))).toEqual(['a', 'c']);
    expect(emails(autoTarget('Free'))).toEqual(['b']);
    expect(emails(autoTarget('Nobody'))).toEqual([]);
  });

  it('is the one account otherwise, whatever group it is in', () => {
    expect(emails('b')).toEqual(['b']);
    expect(emails('d')).toEqual(['d']);
    expect(emails('gone')).toEqual([]);
  });
});

describe('modelChoices', () => {
  it('groups the models by family, in the order agy lists them', () => {
    const choices = modelChoices([account('a', [GPT, NEON, SONNET, OTHER, FLASH])]);

    expect(choices.known).toBe(1);
    expect(choices.groups).toEqual([
      { label: 'Gemini', options: [{ ...NEON, count: 1 }, { ...FLASH, count: 1 }] },
      { label: 'Claude · GPT', options: [{ ...GPT, count: 1 }, { ...SONNET, count: 1 }] },
      { label: null, options: [{ ...OTHER, count: 1 }] },
    ]);
  });

  it('counts how many of the accounts offer each model, and leaves out the ones not read yet', () => {
    const choices = modelChoices([account('a', [NEON, FLASH]), account('b', [FLASH, SONNET]), account('c')]);

    expect(choices.known).toBe(2);
    const counts = Object.fromEntries(
      choices.groups.flatMap((group) => group.options).map((option) => [option.id, option.count]),
    );
    expect(counts).toEqual({ [NEON.id]: 1, [FLASH.id]: 2, [SONNET.id]: 1 });
  });

  it('has nothing to offer when no account has a list', () => {
    expect(modelChoices([account('a')])).toEqual({ groups: [], known: 0 });
    expect(modelChoices([])).toEqual({ groups: [], known: 0 });
  });
});

describe('isOffered', () => {
  it('finds a model in any group', () => {
    const choices = modelChoices([account('a', [NEON, SONNET])]);
    expect(isOffered(choices, SONNET.id)).toBe(true);
    expect(isOffered(choices, FLASH.id)).toBe(false);
  });
});

describe('canStartOn', () => {
  const standard = account('standard', [FLASH, SONNET]);
  const gemini4 = account('gemini4', [NEON, FLASH]);

  it('only asks the account to run the model when the model cannot change', () => {
    expect(canStartOn(gemini4, SONNET.id, false)).toBe(true);
    expect(canStartOn(gemini4, SONNET.id, true)).toBe(false);
    expect(canStartOn(standard, SONNET.id, true)).toBe(true);
  });

  it('never offers an account that cannot be used at all', () => {
    expect(canStartOn(account('x', [FLASH], { has_login: false }), FLASH.id, true)).toBe(false);
  });
});

const NOW = Date.parse('2026-11-18T00:00:00Z');

describe('groupStart', () => {
  const neonOnly = [
    account('a', [NEON], { rotation_group: 'Neon' }),
    account('b', [NEON], { rotation_group: 'Neon' }),
    account('c', [SONNET]),
  ];

  it('is the group’s best account for the model, among the ones that can run it', () => {
    expect(groupStart(neonOnly, 'Neon', NEON.id, false, NOW)?.email).toBe('a');
    expect(groupStart(neonOnly, 'Neon', NEON.id, true, NOW)?.email).toBe('a');
  });

  it('gives a model the group cannot run up for the default one, unless the model is fixed', () => {
    expect(groupStart(neonOnly, 'Neon', SONNET.id, false, NOW)?.email).toBe('a');
    expect(groupStart(neonOnly, 'Neon', SONNET.id, true, NOW)).toBeNull();
  });

  it('is nothing for a group too small to rotate in', () => {
    expect(groupStart(neonOnly, 'Pro', '', false, NOW)).toBeNull();
    expect(groupStart(neonOnly, 'Nobody', '', false, NOW)).toBeNull();
  });
});

describe('canStartChoice', () => {
  const standard = account('standard', [FLASH, SONNET]);
  const gemini4 = account('gemini4', [NEON, FLASH]);
  const loner = account('loner', undefined, { rotation_group: 'Solo' });
  const accounts = [standard, gemini4, loner];

  it('accepts an account that can take the model', () => {
    expect(canStartChoice(accounts, 'standard', SONNET.id, true, NOW)).toBe(true);
    expect(canStartChoice(accounts, 'gemini4', SONNET.id, true, NOW)).toBe(false);
    expect(canStartChoice(accounts, 'gone', '', false, NOW)).toBe(false);
  });

  it('accepts a group once it has two accounts and one of them can take the model', () => {
    expect(canStartChoice(accounts, autoTarget('Pro'), SONNET.id, false, NOW)).toBe(true);
    expect(canStartChoice(accounts, autoTarget('Solo'), '', false, NOW)).toBe(false);
    expect(canStartChoice(accounts, autoTarget('Nobody'), '', false, NOW)).toBe(false);
  });

  it('refuses a group whose accounts cannot run a fixed model that others list', () => {
    const neonOnly = [
      account('a', [NEON], { rotation_group: 'Neon' }),
      account('b', [NEON], { rotation_group: 'Neon' }),
      standard,
    ];

    expect(canStartChoice(neonOnly, autoTarget('Neon'), SONNET.id, true, NOW)).toBe(false);
    expect(canStartChoice(neonOnly, autoTarget('Neon'), SONNET.id, false, NOW)).toBe(true);
    expect(canStartChoice(neonOnly, autoTarget('Neon'), NEON.id, true, NOW)).toBe(true);
  });
});

describe('baseModelGroups', () => {
  it('groups thinking-depth variants under one base model sorted from Low to XHigh', () => {
    const choices = modelChoices([
      account('a', [
        { id: 'gemini-4-neon-xhigh', name: 'Gemini 4 Neon (XHigh)' },
        { id: 'gemini-4-neon-low', name: 'Gemini 4 Neon (Low)' },
        { id: 'gemini-4-neon-high', name: 'Gemini 4 Neon (High)' },
        { id: 'gemini-4-neon-medium', name: 'Gemini 4 Neon (Medium)' },
        SONNET,
        GPT,
      ]),
    ]);

    const grouped = baseModelGroups(choices);
    expect(grouped[0]?.options).toEqual([
      {
        key: 'Gemini 4 Neon',
        name: 'Gemini 4 Neon',
        count: 1,
        variants: [
          { id: 'gemini-4-neon-low', depth: 'Low', count: 1 },
          { id: 'gemini-4-neon-medium', depth: 'Medium', count: 1 },
          { id: 'gemini-4-neon-high', depth: 'High', count: 1 },
          { id: 'gemini-4-neon-xhigh', depth: 'XHigh', count: 1 },
        ],
      },
    ]);
    // Single-variant models keep their original full display name.
    expect(grouped[1]?.options.map((o) => o.name)).toEqual([
      'Claude Sonnet 4.6 (Thinking)',
      'GPT-OSS 120B (Medium)',
    ]);
  });

  it('preserves non-depth parenthetical suffixes and picks Medium -> High -> first variant', () => {
    expect(splitModelName('Orchestrator (Neon)')).toEqual({ baseName: 'Orchestrator (Neon)', depth: null });
    expect(splitModelName('Gemini 4 Neon (xhigh)')).toEqual({ baseName: 'Gemini 4 Neon', depth: 'XHigh' });

    const variants = [
      { id: 'm-low', depth: 'Low', count: 1 },
      { id: 'm-medium', depth: 'Medium', count: 1 },
      { id: 'm-high', depth: 'High', count: 1 },
    ];
    expect(pickVariant(variants, 'High')?.id).toBe('m-high');
    expect(pickVariant(variants, 'XHigh')?.id).toBe('m-medium');
    expect(pickVariant(variants, null)?.id).toBe('m-medium');
  });
});
