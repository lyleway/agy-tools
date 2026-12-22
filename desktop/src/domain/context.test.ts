import { describe, expect, it } from 'vitest';
import { contextOf, wan } from './context';
import type { Session, SessionContext, SessionStatus } from './types';

const COMPACTS_AT = 512_000;
const WINDOW = 1_048_576;

function session(
  context: Partial<SessionContext> | null,
  status: Partial<SessionStatus> = {},
  exitCode?: number | null,
): Session {
  return {
    id: 's-1',
    title: 'demo',
    cwd: '/work/demo',
    account: 'auto:Pro',
    model: '',
    status: {
      mode: 'auto',
      model: '',
      account: 'a@x.com',
      state: 'running',
      conversation_id: 'c1',
      message: '',
      updated_at: 0,
      ...(context === null
        ? {}
        : { context: { used: 14_337, compacts_at: COMPACTS_AT, window: WINDOW, ...context } }),
      ...status,
    },
    ...(exitCode === undefined ? {} : { exitCode }),
  };
}

function reading(used: number) {
  const gauge = contextOf(session({ used }));
  if (gauge === null) throw new Error('no reading');
  return gauge;
}

describe('the reading of a context', () => {
  it('tells the share of the length agy compacts at, and how far it is', () => {
    expect(reading(14_337)).toMatchObject({
      percent: 3,
      fill: 14_337 / COMPACTS_AT,
      tone: 'good',
      level: '充裕',
      used: 14_337,
      compactsAt: COMPACTS_AT,
      left: COMPACTS_AT - 14_337,
      over: 0,
      modelWindow: WINDOW,
      windowShare: 14_337 / WINDOW,
    });
  });

  it('turns yellow at six tenths and red at eighty-five hundredths, as the terminal does', () => {
    const at = (used: number) => {
      const { tone, level } = reading(used);
      return [tone, level];
    };
    expect(at(307_199)).toEqual(['good', '充裕']);
    expect(at(307_200)).toEqual(['warn', '注意']);
    expect(at(435_199)).toEqual(['warn', '注意']);
    expect(at(435_200)).toEqual(['low', '快满了']);
    expect(at(COMPACTS_AT)).toEqual(['low', '快满了']);
    expect(at(COMPACTS_AT + 499)).toEqual(['low', '快满了']);
    expect(at(COMPACTS_AT + 500)).toEqual(['low', '已超线']);
  });

  it('calls a distance too short to read as 0.0万 being at the length', () => {
    for (const used of [COMPACTS_AT - 499, COMPACTS_AT, COMPACTS_AT + 499]) {
      expect(reading(used), String(used)).toMatchObject({ left: 0, over: 0 });
    }
    expect(reading(COMPACTS_AT - 500)).toMatchObject({ left: 500, over: 0 });
    expect(reading(COMPACTS_AT + 500)).toMatchObject({ left: 0, over: 500 });
  });

  it('does not hold the share to 100, only what is filled', () => {
    expect(reading(558_000)).toMatchObject({
      percent: 109,
      fill: 1,
      left: 0,
      over: 46_000,
      level: '已超线',
    });
    expect(reading(COMPACTS_AT)).toMatchObject({ percent: 100, left: 0, over: 0 });
  });

  it('leaves the share of the model window out when agy does not give the window', () => {
    const gauge = contextOf(session({ window: 0 }));
    expect(gauge?.modelWindow).toBe(0);
    expect(gauge?.windowShare).toBeNull();
  });

  it('rounds a half-percent to even, as the terminal HUD does', () => {
    expect(reading(320_000).percent).toBe(62); // 62.5%: Python's %.0f writes 62
    expect(reading(384_000).percent).toBe(75);
  });
});

describe('when there is nothing to read', () => {
  it('is nothing before agy has said the length, or has said none', () => {
    expect(contextOf(session(null))).toBeNull();
    expect(contextOf(session({ compacts_at: 0 }))).toBeNull();
    expect(contextOf({ ...session(null), status: null })).toBeNull();
  });

  it('is nothing for a session that is not running', () => {
    for (const state of ['starting', 'switching', 'exhausted', 'failed'] as const) {
      expect(contextOf(session({}, { state })), state).toBeNull();
    }
    expect(contextOf(session({}, {}, 0))).toBeNull();
  });
});

describe('the way a count of tokens is written', () => {
  it('is in tens of thousands, to a tenth', () => {
    expect(wan(0)).toBe('0.0万');
    expect(wan(14_337)).toBe('1.4万');
    expect(wan(COMPACTS_AT)).toBe('51.2万');
    expect(wan(558_000)).toBe('55.8万');
    expect(wan(WINDOW)).toBe('104.9万');
  });

  it('rounds a half to even, as the terminal HUD does', () => {
    expect(wan(12_500)).toBe('1.2万');
    expect(wan(37_500)).toBe('3.8万'); // 3.75 rounds to the even tenth, 3.8
  });
});
