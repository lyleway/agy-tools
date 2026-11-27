import { describe, expect, it } from 'vitest';
import { applySessionUpdate, assistantText, finishTurnTimeline } from './acpReducer';
import type { Session } from './types';

function makeSession(overrides: Partial<Session> = {}): Session {
  return {
    id: 's1',
    title: 'demo',
    cwd: '/w/demo',
    account: 'auto',
    model: 'gemini-3.8-flash-high',
    thoughtLevel: 'high',
    permissionMode: 'default',
    availableModels: [],
    thoughtLevels: [],
    availableModes: [],
    slashCommands: [],
    status: null,
    ready: true,
    replaying: false,
    timeline: [],
    pendingPermissions: [],
    pendingElicitations: [],
    draft: { text: '', attachments: [] },
    ...overrides,
  };
}

describe('applySessionUpdate & finishTurnTimeline', () => {
  it('accumulates thinking, text chunks, tool diffs, usage, and strips 429 tail chunks cleanly', () => {
    let s = makeSession({ activeTurnId: 't1' });
    s = applySessionUpdate(s, {
      sessionUpdate: 'agent_thought_chunk',
      content: { type: 'text', text: 'Plan: edit file' },
    });
    s = applySessionUpdate(s, {
      sessionUpdate: 'agent_message_chunk',
      content: { type: 'text', text: 'Part 1. ' },
    });
    s = applySessionUpdate(s, {
      sessionUpdate: 'agent_message_chunk',
      content: { type: 'text', text: 'RESOURCE_EXHAUSTED (code 429)' },
    });
    s = applySessionUpdate(s, {
      sessionUpdate: 'tool_call',
      toolCallId: 'tc-1',
      title: 'Edit main.ts',
      status: 'in_progress',
    });
    s = applySessionUpdate(s, {
      sessionUpdate: 'tool_call_update',
      toolCallId: 'tc-1',
      status: 'completed',
      content: [{ type: 'diff', path: 'src/main.ts', oldText: 'a', newText: 'b' }],
    });
    s = applySessionUpdate(s, {
      sessionUpdate: 'usage_update',
      used: 512,
      size: 200000,
    });

    expect(s.contextUsage).toEqual({ used: 512, size: 200000 });
    expect(s.timeline).toHaveLength(2);
    const asst = s.timeline[0];
    expect(asst?.kind).toBe('assistant');
    if (asst?.kind === 'assistant') {
      expect(asst.thinkingText).toBe('Plan: edit file');
      expect(assistantText(asst)).toBe('Part 1. RESOURCE_EXHAUSTED (code 429)');
    }

    const finalized = finishTurnTimeline(s.timeline, 1);
    const strippedAsst = finalized[0];
    expect(strippedAsst?.kind).toBe('assistant');
    if (strippedAsst?.kind === 'assistant') {
      expect(strippedAsst.streaming).toBe(false);
      expect(assistantText(strippedAsst)).toBe('Part 1. ');
    }
    const tc = finalized[1];
    expect(tc?.kind).toBe('tool_call');
    if (tc?.kind === 'tool_call') {
      expect(tc.toolCall.status).toBe('completed');
      expect(tc.toolCall.content[0]).toEqual({
        type: 'diff',
        path: 'src/main.ts',
        oldText: 'a',
        newText: 'b',
      });
    }
  });

  it('prunes empty assistant placeholder when trailing 429 chunk was its only text', () => {
    let s = makeSession({ activeTurnId: 't1' });
    s = applySessionUpdate(s, {
      sessionUpdate: 'agent_message_chunk',
      content: { type: 'text', text: '⚠ RESOURCE_EXHAUSTED (code 429)' },
    });
    expect(finishTurnTimeline(s.timeline, 1)).toEqual([]);
  });

  it('replays user chunks, slash commands, config updates, and plans cleanly', () => {
    let s = makeSession();
    s = applySessionUpdate(s, {
      sessionUpdate: 'user_message_chunk',
      content: { type: 'text', text: 'Hello ' },
    });
    s = applySessionUpdate(s, {
      sessionUpdate: 'user_message_chunk',
      content: { type: 'text', text: 'ACP' },
    });
    s = applySessionUpdate(s, {
      sessionUpdate: 'plan',
      entries: [{ content: 'Step 1', status: 'completed' }],
    });
    s = applySessionUpdate(s, {
      sessionUpdate: 'available_commands_update',
      availableCommands: [{ name: 'plan', description: '规划', input: { hint: '目标' } }],
    });
    s = applySessionUpdate(s, {
      sessionUpdate: 'config_option_update',
      configOptions: [{ id: 'model', currentValue: 'gemini-4-neon-high', options: [] }],
    });

    expect(s.timeline[0]).toMatchObject({ kind: 'user', text: 'Hello ACP' });
    expect(s.timeline[1]).toMatchObject({ kind: 'plan', entries: [{ content: 'Step 1', status: 'completed' }] });
    expect(s.slashCommands).toEqual([{ name: 'plan', description: '规划', inputHint: '目标' }]);
    expect(s.model).toBe('gemini-4-neon-high');
  });

  it('compacts long streams of chunks cleanly without losing trailing quota stripping', () => {
    let s = makeSession({ activeTurnId: 't1' });
    for (let i = 0; i < 80; i += 1) {
      s = applySessionUpdate(s, {
        sessionUpdate: 'agent_message_chunk',
        content: { type: 'text', text: `${String(i)},` },
      });
    }
    s = applySessionUpdate(s, {
      sessionUpdate: 'agent_message_chunk',
      content: { type: 'text', text: '⚠ 429 ' },
    });
    s = applySessionUpdate(s, {
      sessionUpdate: 'agent_message_chunk',
      content: { type: 'text', text: 'RESOURCE_EXHAUSTED' },
    });

    const finalized = finishTurnTimeline(s.timeline, 2);
    const asst = finalized[0];
    expect(asst?.kind).toBe('assistant');
    if (asst?.kind === 'assistant') {
      const expected = Array.from({ length: 80 }, (_, idx) => `${String(idx)},`).join('');
      expect(assistantText(asst)).toBe(expected);
      expect(asst.textChunks.length).toBeLessThan(40);
    }
  });
});
