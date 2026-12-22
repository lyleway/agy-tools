import { describe, expect, it } from 'vitest';
import { modelOf, reportOf } from '../test/usageFactory';
import { familyOf, modelRows } from './usageModels';

describe('familyOf', () => {
  it('tells the families by the model id or its name, whatever the letter case', () => {
    expect(familyOf({ id: 'gemini-4-neon', label: 'Gemini 4 Neon' })).toBe('gemini');
    expect(familyOf({ id: '', label: 'GEMINI Something' })).toBe('gemini');
    expect(familyOf({ id: 'claude-sonnet-5-5', label: 'Claude Sonnet 5.5' })).toBe('claude');
    expect(familyOf({ id: 'gpt-oss-120b', label: 'GPT-OSS 120B' })).toBe('other');
    expect(familyOf({ id: '', label: '未知模型 #9' })).toBe('other');
  });
});

describe('modelRows', () => {
  it('lists each model with its share of the period and what a hover says', () => {
    const report = reportOf({
      usage: { tokens: 1000, requests: 12 },
      models: [
        modelOf('Gemini 4 Neon', {
          tokens: 750,
          requests: 9,
          cache_hit: 0.974,
          first_text_wait_seconds: 4.2,
          tokens_per_second: 63.4,
          cost: 12.5,
        }),
        modelOf('Claude Sonnet 5.5', { tokens: 250, requests: 3 }),
      ],
    });
    expect(modelRows(report)).toEqual([
      {
        label: 'Gemini 4 Neon',
        family: 'gemini',
        tokens: 750,
        share: 0.75,
        detail: '9 次请求 · 命中缓存 97% · 平均响应 4.2 秒 · 生成速度 63 tokens/秒 · 估算 $12.50',
      },
      {
        label: 'Claude Sonnet 5.5',
        family: 'claude',
        tokens: 250,
        share: 0.25,
        detail: '3 次请求',
      },
    ]);
  });

  it('merges the models beyond the fifth into one row so that nothing is lost', () => {
    const models = Array.from({ length: 8 }, (_, index) =>
      modelOf(`Model ${String(index)}`, { tokens: 100 - index, requests: 2 }),
    );
    const report = reportOf({ usage: { tokens: 772 }, models });
    const rows = modelRows(report);
    expect(rows.map((row) => row.label)).toEqual([
      'Model 0',
      'Model 1',
      'Model 2',
      'Model 3',
      'Model 4',
      '其余 3 个模型',
    ]);
    expect(rows.at(-1)).toMatchObject({ family: 'other', tokens: 95 + 94 + 93, detail: '6 次请求' });
    expect(rows.reduce((sum, row) => sum + row.tokens, 0)).toBe(
      models.reduce((sum, model) => sum + model.tokens, 0),
    );
  });

  it('gives no share to anything when the period used nothing', () => {
    const report = reportOf({
      usage: { tokens: 0, requests: 0 },
      models: [modelOf('Gemini', { tokens: 0 })],
    });
    expect(modelRows(report)[0]?.share).toBe(0);
  });

  it('leaves out of a hover what was never measured', () => {
    const report = reportOf({
      models: [modelOf('Gemini', { requests: 1, cache_hit: null, cost: 0 })],
    });
    expect(modelRows(report)[0]?.detail).toBe('1 次请求');
  });
});
