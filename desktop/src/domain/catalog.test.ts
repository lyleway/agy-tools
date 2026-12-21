import { describe, expect, it } from 'vitest';
import { canRun, capable, listed, modelName, offers } from './catalog';
import type { Account, Model } from './types';

const SONNET_46 = { id: 'claude-sonnet-4-6', name: 'Claude Sonnet 4.6 (Thinking)' };
const NEON = { id: 'gemini-4-neon-high', name: 'Gemini 4 Neon (High)' };
const FLASH = { id: 'gemini-3.8-flash-low', name: 'Gemini 3.8 Flash (Low)' };

function account(email: string, available?: Model[]): Account {
  return {
    email,
    auth_method: 'consumer',
    has_login: true,
    rotation_group: null,
    weight: 50,
    alias: '',
    quota: { state: 'ok' },
    ...(available === undefined ? {} : { available_models: available }),
  };
}

const standard = account('standard', [FLASH, SONNET_46]);
const gemini4 = account('gemini4', [NEON, FLASH]);
const unread = account('unread');

describe('listed and offers', () => {
  it('tell a list that lacks the model from a list not read yet', () => {
    expect(listed(standard)).toEqual([FLASH, SONNET_46]);
    expect(listed(unread)).toBeNull();
    expect(offers(standard, SONNET_46.id)).toBe(true);
    expect(offers(gemini4, SONNET_46.id)).toBe(false);
    expect(offers(unread, SONNET_46.id)).toBe(false);
  });
});

describe('capable', () => {
  const all = [standard, gemini4, unread];

  it('narrows to the accounts that list the model', () => {
    expect(capable(all, SONNET_46.id)).toEqual([standard]);
    expect(capable(all, NEON.id)).toEqual([gemini4]);
    expect(capable(all, FLASH.id)).toEqual([standard, gemini4]);
  });

  it('leaves everything in play for the default model and for an id nobody lists', () => {
    expect(capable(all, '')).toBe(all);
    expect(capable(all, 'some-future-model')).toBe(all);
  });

  it('judges whether anyone lists the model over everyone, not just the pool asked about', () => {
    expect(capable([unread, gemini4], SONNET_46.id, all)).toEqual([]);
    expect(capable([unread, gemini4], SONNET_46.id)).toEqual([unread, gemini4]);
  });
});

describe('canRun', () => {
  it('rules out only an account whose known list lacks the model', () => {
    expect(canRun(gemini4, SONNET_46.id)).toBe(false);
    expect(canRun(standard, SONNET_46.id)).toBe(true);
    expect(canRun(unread, SONNET_46.id)).toBe(true);
    expect(canRun(gemini4, '')).toBe(true);
  });
});

describe('modelName', () => {
  it('is the name from the first account that lists the model', () => {
    expect(modelName([unread, standard, gemini4], FLASH.id)).toBe('Gemini 3.8 Flash (Low)');
    expect(modelName([unread, standard], NEON.id)).toBeUndefined();
  });
});
