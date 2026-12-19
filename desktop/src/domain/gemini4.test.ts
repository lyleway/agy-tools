import { describe, expect, it } from 'vitest';
import { countGemini4, hasGemini4, isGemini4, modelsOf } from './gemini4';
import type { Account, Model, ModelGroups } from './types';

function account(options: { models?: ModelGroups; available?: Model[] } = {}): Account {
  return {
    email: 'a@gmail.com',
    auth_method: 'consumer',
    has_login: true,
    rotation_group: null,
    weight: 50,
    alias: '',
    quota: options.models === undefined ? { state: 'unknown' } : { state: 'ok', models: options.models },
    ...(options.available === undefined ? {} : { available_models: options.available }),
  };
}

const STANDARD = { gemini: ['Gemini 4 Hydrogen', 'Gemini 3.8 Flash'], claude: ['Claude Sonnet 4.6', 'GPT-OSS 120B'] };
const STANDARD_LIST = [
  { id: 'gemini-4-hydrogen-high', name: 'Gemini 4 Hydrogen (High)' },
  { id: 'gemini-3.8-flash-low', name: 'Gemini 3.8 Flash (Low)' },
  { id: 'claude-sonnet-4-6', name: 'Claude Sonnet 4.6 (Thinking)' },
];
const GEMINI_4_LIST = [
  { id: 'gemini-4-neon-high', name: 'Gemini 4 Neon (High)' },
  { id: 'gemini-4-carbon-medium', name: 'Gemini 4 Carbon (Medium)' },
  { id: 'gemini-pro-orchestrator-neon', name: 'Orchestrator (Neon)' },
  ...STANDARD_LIST,
];

describe('isGemini4', () => {
  it('recognises Gemini 4 Neon and Carbon by id or by name, whatever the letter case', () => {
    expect(isGemini4('gemini-4-neon-high')).toBe(true);
    expect(isGemini4('Gemini 4 Neon')).toBe(true);
    expect(isGemini4('gemini-4-carbon-medium')).toBe(true);
    expect(isGemini4('Gemini 4 Carbon')).toBe(true);
  });

  it('does not treat Hydrogen, Argon, or other models as Neon or Carbon', () => {
    expect(isGemini4('gemini-4-hydrogen-high')).toBe(false);
    expect(isGemini4('Gemini 4 Hydrogen')).toBe(false);
    expect(isGemini4('gemini-4-argon-high')).toBe(false);
    expect(isGemini4('Gemini 4 Argon')).toBe(false);
    expect(isGemini4('Gemini 4')).toBe(false);
    expect(isGemini4('gemini-3.8-flash-low')).toBe(false);
    expect(isGemini4('Gemini 3.8 Flash')).toBe(false);
    expect(isGemini4('Gemini 40 Pro')).toBe(false);
    expect(isGemini4('gemini-40-pro')).toBe(false);
    expect(isGemini4('gemini-pro-orchestrator-neon')).toBe(false);
    expect(isGemini4('Orchestrator (Neon)')).toBe(false);
    expect(isGemini4('claude-opus-5-5-low')).toBe(false);
  });
});

describe('modelsOf', () => {
  it('lists the models of one family for one account', () => {
    expect(modelsOf(account({ models: STANDARD }), 'claude')).toEqual(['Claude Sonnet 4.6', 'GPT-OSS 120B']);
  });

  it('is empty while agy has not said, so nothing is made up', () => {
    expect(modelsOf(account(), 'gemini')).toEqual([]);
    expect(modelsOf(account({ models: { claude: ['Claude Opus 5.5'] } }), 'gemini')).toEqual([]);
  });
});

describe('hasGemini4', () => {
  it('is true when the account may select both Gemini 4 Neon and Carbon', () => {
    expect(hasGemini4(account({ available: GEMINI_4_LIST }))).toBe(true);
  });

  it('is false when the account only has Hydrogen or lacks either Neon or Carbon', () => {
    expect(hasGemini4(account({ available: STANDARD_LIST }))).toBe(false);
    expect(
      hasGemini4(
        account({
          available: [{ id: 'gemini-4-neon-high', name: 'Gemini 4 Neon (High)' }, ...STANDARD_LIST],
        }),
      ),
    ).toBe(false);
    expect(
      hasGemini4(
        account({
          available: [{ id: 'gemini-4-carbon-high', name: 'Gemini 4 Carbon (High)' }, ...STANDARD_LIST],
        }),
      ),
    ).toBe(false);
  });

  it('is unknown, not false, while the account’s models have not been listed', () => {
    expect(hasGemini4(account())).toBeNull();
    // Its quota being known says nothing about what it may select.
    expect(hasGemini4(account({ models: STANDARD }))).toBeNull();
  });
});

describe('countGemini4', () => {
  it('counts only the accounts known to have it', () => {
    const accounts = [
      account({ available: GEMINI_4_LIST }),
      account({ available: STANDARD_LIST }),
      account(),
      account({ available: GEMINI_4_LIST }),
    ];
    expect(countGemini4(accounts)).toBe(2);
    expect(countGemini4([])).toBe(0);
  });
});
