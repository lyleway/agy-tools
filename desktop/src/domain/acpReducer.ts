/**
 * Pure reducer applying normalized ACP session events onto a `Session` timeline and metadata.
 *
 * [INPUT]
 * - domain/acp (POS: ACP 事件与时间线契约)
 * - domain/types::Session, SessionStatus (POS: 桌面会话领域类型)
 * [OUTPUT]
 * - applyAcpUpdate / parseToolCallRecord / assistantText: 时间线与结构化内容纯函数规约
 * [POS] ACP 事件规约器。处理流式文本、思考、工具 Diff、计划、权限/表单请求与 429 错误片段剥离。
 */

import type {
  AcpConfigOptionValue,
  AcpModeOption,
  ContextUsage,
  PlanEntry,
  SlashCommand,
  TimelineItem,
  ToolCallContentBlock,
  ToolCallLocation,
  ToolCallRecord,
  ToolCallStatus,
} from './acp';
import type { Session } from './types';

function str(value: unknown, fallback = ''): string {
  return typeof value === 'string' ? value : fallback;
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function formatJsonText(value: unknown): string | undefined {
  if (value === undefined || value === null) return undefined;
  if (typeof value === 'string') return value || undefined;
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return undefined;
  }
}

export function assistantText(item: Extract<TimelineItem, { kind: 'assistant' }>): string {
  return item.textChunks.join('');
}

function parseLocations(raw: unknown): ToolCallLocation[] {
  if (!Array.isArray(raw)) return [];
  const out: ToolCallLocation[] = [];
  for (const item of raw) {
    const rec = asRecord(item);
    if (!rec) continue;
    const path = str(rec.path);
    if (!path) continue;
    const line = typeof rec.line === 'number' ? rec.line : undefined;
    out.push(line !== undefined ? { path, line } : { path });
  }
  return out;
}

function parseToolContent(raw: unknown): ToolCallContentBlock[] {
  if (!Array.isArray(raw)) return [];
  const out: ToolCallContentBlock[] = [];
  for (const entry of raw) {
    const rec = asRecord(entry);
    if (!rec) continue;
    if (rec.type === 'diff') {
      const path = str(rec.path);
      const newText = str(rec.newText);
      const oldText = typeof rec.oldText === 'string' ? rec.oldText : undefined;
      out.push({ type: 'diff', path, oldText, newText });
    } else if (rec.type === 'content') {
      const inner = asRecord(rec.content);
      const text = inner ? str(inner.text) : str(rec.text);
      if (text) out.push({ type: 'content', text });
    }
  }
  return out;
}

function parseToolStatus(raw: unknown): ToolCallStatus {
  if (raw === 'pending' || raw === 'in_progress' || raw === 'completed' || raw === 'failed') {
    return raw;
  }
  return 'in_progress';
}

export function mergeToolCall(
  existing: ToolCallRecord | undefined,
  update: Record<string, unknown>,
): ToolCallRecord {
  const toolCallId = str(update.toolCallId, existing?.toolCallId ?? '');
  const title = str(update.title) || existing?.title || '工具调用';
  const kind = str(update.kind) || existing?.kind;
  const status = update.status !== undefined ? parseToolStatus(update.status) : (existing?.status ?? 'pending');
  const nextLocations = parseLocations(update.locations);
  const locations = nextLocations.length > 0 ? nextLocations : (existing?.locations ?? []);
  const nextContent = parseToolContent(update.content);
  const content = nextContent.length > 0 ? nextContent : (existing?.content ?? []);
  const rawInput = formatJsonText(update.rawInput) ?? existing?.rawInput;
  const rawOutput = formatJsonText(update.rawOutput) ?? existing?.rawOutput;
  return { toolCallId, title, kind, status, locations, content, rawInput, rawOutput };
}

function appendUserChunk(timeline: TimelineItem[], text: string): TimelineItem[] {
  if (!text) return timeline;
  const last = timeline[timeline.length - 1];
  if (last?.kind === 'user' && last.turnId === undefined) {
    return [
      ...timeline.slice(0, -1),
      { ...last, text: last.text + text },
    ];
  }
  return [
    ...timeline,
    { kind: 'user', id: `user-replay-${String(timeline.length)}`, text, attachments: [] },
  ];
}

const COMPACT_CHUNKS_LIMIT = 64;
const COMPACT_CHUNKS_TAIL = 32;

function pushAssistantChunk(chunks: string[], chunk: string): string[] {
  if (chunks.length >= COMPACT_CHUNKS_LIMIT) {
    const splitAt = chunks.length - COMPACT_CHUNKS_TAIL + 1;
    return [chunks.slice(0, splitAt).join(''), ...chunks.slice(splitAt), chunk];
  }
  return [...chunks, chunk];
}

function appendAssistantChunk(
  timeline: TimelineItem[],
  field: 'text' | 'thinking',
  chunk: string,
  turnId?: string,
): TimelineItem[] {
  if (!chunk) return timeline;
  const last = timeline[timeline.length - 1];
  if (last?.kind === 'assistant' && (!turnId || last.turnId === undefined || last.turnId === turnId)) {
    const updated =
      field === 'text'
        ? { ...last, textChunks: pushAssistantChunk(last.textChunks, chunk), streaming: true }
        : { ...last, thinkingText: last.thinkingText + chunk, streaming: true };
    const next = timeline.slice();
    next[next.length - 1] = updated;
    return next;
  }
  return [
    ...timeline,
    {
      kind: 'assistant',
      id: `asst-${turnId ?? 'replay'}-${String(timeline.length)}`,
      turnId,
      textChunks: field === 'text' ? [chunk] : [],
      thinkingText: field === 'thinking' ? chunk : '',
      streaming: true,
    },
  ];
}

function upsertToolCall(timeline: TimelineItem[], update: Record<string, unknown>): TimelineItem[] {
  const id = str(update.toolCallId);
  if (!id) return timeline;
  const idx = timeline.findIndex((item) => item.kind === 'tool_call' && item.toolCall.toolCallId === id);
  if (idx >= 0) {
    const existing = timeline[idx];
    if (existing?.kind !== 'tool_call') return timeline;
    const merged = mergeToolCall(existing.toolCall, update);
    return [...timeline.slice(0, idx), { ...existing, toolCall: merged }, ...timeline.slice(idx + 1)];
  }
  return [...timeline, { kind: 'tool_call', id: `tc-${id}`, toolCall: mergeToolCall(undefined, update) }];
}

function upsertPlan(timeline: TimelineItem[], rawEntries: unknown): TimelineItem[] {
  if (!Array.isArray(rawEntries)) return timeline;
  const entries: PlanEntry[] = [];
  for (const row of rawEntries) {
    const rec = asRecord(row);
    if (!rec) continue;
    const content = str(rec.content);
    if (!content) continue;
    const status =
      rec.status === 'pending' || rec.status === 'in_progress' || rec.status === 'completed'
        ? rec.status
        : 'pending';
    entries.push({ content, status });
  }
  const idx = timeline.findLastIndex((item) => item.kind === 'plan');
  if (idx >= 0) {
    const prev = timeline[idx];
    if (prev?.kind === 'plan') {
      return [...timeline.slice(0, idx), { ...prev, entries }, ...timeline.slice(idx + 1)];
    }
  }
  return [...timeline, { kind: 'plan', id: `plan-${String(timeline.length)}`, entries }];
}

function parseConfigUpdate(session: Session, rawOptions: unknown): Partial<Session> {
  if (!Array.isArray(rawOptions)) return {};
  let model = session.model;
  let thoughtLevel = session.thoughtLevel;
  let permissionMode = session.permissionMode;
  let availableModels = session.availableModels;
  let thoughtLevels = session.thoughtLevels;
  let availableModes = session.availableModes;

  for (const entry of rawOptions) {
    const opt = asRecord(entry);
    if (!opt) continue;
    const id = str(opt.id);
    const val = str(opt.currentValue);
    const rawChoices = Array.isArray(opt.options) ? opt.options : [];
    const choices: AcpConfigOptionValue[] = [];
    for (const rawChoice of rawChoices) {
      const c = asRecord(rawChoice);
      if (c && typeof c.value === 'string' && typeof c.name === 'string') {
        choices.push({
          value: c.value,
          name: c.name,
          description: typeof c.description === 'string' ? c.description : undefined,
        });
      }
    }
    if (id === 'model') {
      if (val) model = val;
      if (choices.length > 0) availableModels = choices;
    } else if (id === 'thought_level') {
      if (val) thoughtLevel = val;
      if (choices.length > 0) thoughtLevels = choices;
    } else if (id === 'mode') {
      if (val) permissionMode = val;
      if (choices.length > 0) {
        availableModes = choices.map<AcpModeOption>((c) => ({
          id: c.value,
          name: c.name,
          description: c.description,
        }));
      }
    }
  }
  return { model, thoughtLevel, permissionMode, availableModels, thoughtLevels, availableModes };
}

function parseCommands(raw: unknown): SlashCommand[] {
  if (!Array.isArray(raw)) return [];
  const commands: SlashCommand[] = [];
  for (const item of raw) {
    const rec = asRecord(item);
    if (!rec) continue;
    const name = str(rec.name);
    if (!name) continue;
    const input = asRecord(rec.input);
    const hint = input ? str(input.hint) : undefined;
    commands.push({
      name,
      description: str(rec.description),
      inputHint: hint || undefined,
    });
  }
  return commands;
}

function parseUsage(update: Record<string, unknown>): ContextUsage | undefined {
  const used = typeof update.used === 'number' ? update.used : undefined;
  const size = typeof update.size === 'number' ? update.size : undefined;
  if (used === undefined || size === undefined || size <= 0) return undefined;
  const cost = asRecord(update.cost);
  const costLabel =
    cost && typeof cost.amount === 'number' && typeof cost.currency === 'string'
      ? `${cost.amount.toFixed(4)} ${cost.currency}`
      : undefined;
  return { used, size, costLabel };
}

export function applySessionUpdate(session: Session, update: Record<string, unknown>): Session {
  const kind = str(update.sessionUpdate);
  if (kind === 'user_message_chunk') {
    const content = asRecord(update.content);
    const text = content ? str(content.text) : '';
    return { ...session, timeline: appendUserChunk(session.timeline, text) };
  }
  if (kind === 'agent_message_chunk' || kind === 'agent_thought_chunk') {
    const content = asRecord(update.content);
    const text = content ? str(content.text) : '';
    const field = kind === 'agent_thought_chunk' ? 'thinking' : 'text';
    return {
      ...session,
      timeline: appendAssistantChunk(session.timeline, field, text, session.activeTurnId),
    };
  }
  if (kind === 'tool_call' || kind === 'tool_call_update') {
    return { ...session, timeline: upsertToolCall(session.timeline, update) };
  }
  if (kind === 'plan') {
    return { ...session, timeline: upsertPlan(session.timeline, update.entries) };
  }
  if (kind === 'config_option_update') {
    return { ...session, ...parseConfigUpdate(session, update.configOptions) };
  }
  if (kind === 'current_mode_update') {
    const modeId = str(update.currentModeId);
    return modeId ? { ...session, permissionMode: modeId } : session;
  }
  if (kind === 'available_commands_update') {
    return { ...session, slashCommands: parseCommands(update.availableCommands) };
  }
  if (kind === 'usage_update') {
    const usage = parseUsage(update);
    return usage ? { ...session, contextUsage: usage } : session;
  }
  if (kind === 'session_info_update') {
    const title = str(update.title).trim();
    return title ? { ...session, title } : session;
  }
  return session;
}

export function finishTurnTimeline(
  timeline: TimelineItem[],
  suppressQuotaChunks: number,
): TimelineItem[] {
  const updated = timeline.map((item) => {
    if (item.kind !== 'assistant' || !item.streaming) return item;
    const trimmedChunks =
      suppressQuotaChunks > 0
        ? item.textChunks.slice(0, Math.max(0, item.textChunks.length - suppressQuotaChunks))
        : item.textChunks;
    return { ...item, textChunks: trimmedChunks, streaming: false };
  });
  return updated.filter(
    (item) =>
      item.kind !== 'assistant' ||
      item.textChunks.some((chunk) => chunk.length > 0) ||
      item.thinkingText.length > 0,
  );
}
