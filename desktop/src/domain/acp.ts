/**
 * Pure Agent Client Protocol (ACP) domain types for chat timelines, attachments, tools, and RPCs.
 *
 * [INPUT] 无项目内依赖
 * [OUTPUT]
 * - TimelineItem / ToolCallRecord / PlanEntry / Attachment / SlashCommand / WorkspaceFileItem
 * - PermissionOption / PendingPermission / PendingElicitation / ContextUsage
 * - AcpEvent / AcpCommand / AcpSessionPayload: 前后端归一化 ACP 事件与控制指令联合类型
 * [POS] ACP 领域契约。纯 TypeScript 协议模型与结构化时间线数据结构，零框架副作用。
 */

export interface AcpConfigOptionValue {
  value: string;
  name: string;
  description?: string;
}

export interface AcpModeOption {
  id: string;
  name: string;
  description?: string;
}

export interface SlashCommand {
  name: string;
  description: string;
  inputHint?: string;
}

export interface WorkspaceFileItem {
  path: string;
  name: string;
  ext: string;
  is_dir: boolean;
}

export type Attachment =
  | {
      id: string;
      kind: 'image';
      name: string;
      mimeType: string;
      dataBase64?: string;
      path?: string;
      previewUrl: string;
    }
  | {
      id: string;
      kind: 'file';
      name: string;
      path: string;
    };

export type ToolCallContentBlock =
  | { type: 'diff'; path: string; oldText?: string; newText: string }
  | { type: 'content'; text: string };

export interface ToolCallLocation {
  path: string;
  line?: number;
}

export type ToolCallStatus = 'pending' | 'in_progress' | 'completed' | 'failed';

export interface ToolCallRecord {
  toolCallId: string;
  title: string;
  kind?: string;
  status: ToolCallStatus;
  locations: ToolCallLocation[];
  content: ToolCallContentBlock[];
  rawInput?: string;
  rawOutput?: string;
}

export interface PlanEntry {
  content: string;
  status: 'pending' | 'in_progress' | 'completed';
}

export interface PermissionOption {
  optionId: string;
  name: string;
  kind?: string;
}

export interface PendingPermission {
  requestId: string | number;
  sessionId: string;
  toolCall: {
    toolCallId?: string;
    title?: string;
    kind?: string;
    rawInput?: string;
    locations?: ToolCallLocation[];
  };
  options: PermissionOption[];
}

export interface ElicitationPropertySchema {
  type?: string;
  title?: string;
  description?: string;
  enum?: string[];
  default?: unknown;
  oneOf?: Array<{ const?: string; title?: string }>;
}

export interface ElicitationSchema {
  type?: string;
  title?: string;
  description?: string;
  required?: string[];
  properties?: Record<string, ElicitationPropertySchema>;
}

export interface PendingElicitation {
  requestId: string | number;
  sessionId: string;
  elicitationId: string;
  message: string;
  schema: ElicitationSchema;
  toolCallId?: string;
}

export interface ContextUsage {
  used: number;
  size: number;
  costLabel?: string;
}

export interface ComposerDraft {
  text: string;
  attachments: Attachment[];
}

export type TimelineItem =
  | {
      kind: 'user';
      id: string;
      turnId?: string;
      text: string;
      attachments: Attachment[];
      autoContinued?: boolean;
    }
  | {
      kind: 'assistant';
      id: string;
      turnId?: string;
      textChunks: string[];
      thinkingText: string;
      streaming: boolean;
    }
  | {
      kind: 'tool_call';
      id: string;
      toolCall: ToolCallRecord;
    }
  | {
      kind: 'plan';
      id: string;
      entries: PlanEntry[];
    }
  | {
      kind: 'notice';
      id: string;
      level: 'info' | 'warning' | 'error';
      message: string;
    };

export type AcpState = 'starting' | 'running' | 'switching' | 'exhausted' | 'failed';
export type ConnectionProblem = 'auth' | 'network' | null;

export interface AcpStatusEvent {
  event: 'status';
  state: AcpState;
  mode: 'auto' | 'pinned';
  account: string;
  model: string;
  thought_level: string;
  permission_mode: string;
  session_id: string;
  message: string;
  connection_problem: ConnectionProblem;
}

export interface AcpReadyEvent {
  event: 'ready';
  session_id: string;
  account: string;
  mode: 'auto' | 'pinned';
  model: string;
  thought_level: string;
  permission_mode: string;
  available_models: AcpConfigOptionValue[];
  thought_levels: AcpConfigOptionValue[];
  available_modes: AcpModeOption[];
  resumed: boolean;
  loaded: boolean;
}

export interface AcpUpdateEvent {
  event: 'update';
  update: Record<string, unknown>;
}

export interface AcpTurnStartEvent {
  event: 'turn_start';
  session_id: string;
  turn_id: string;
  auto_continued: boolean;
}

export interface AcpTurnDoneEvent {
  event: 'turn_done';
  session_id: string;
  turn_id: string;
  stop_reason: string;
  suppress_quota_chunks: number;
}

export interface AcpPermissionRequestEvent {
  event: 'permission_request';
  request_id: string | number;
  session_id: string;
  tool_call: Record<string, unknown>;
  options: PermissionOption[];
}

export interface AcpElicitationRequestEvent {
  event: 'elicitation_request';
  request_id: string | number;
  session_id: string;
  elicitation_id: string;
  message: string;
  schema: ElicitationSchema;
  tool_call_id: string;
}

export interface AcpNoticeEvent {
  event: 'notice';
  level: 'info' | 'warning' | 'error';
  message: string;
}

export interface AcpWorkspaceFilesEvent {
  event: 'workspace_files';
  request_id: string;
  query: string;
  files: WorkspaceFileItem[];
}

export interface AcpExitEvent {
  event: 'exit';
  code: number | null;
}

export type AcpEvent =
  | AcpStatusEvent
  | AcpReadyEvent
  | AcpUpdateEvent
  | { event: 'replay_start'; session_id: string }
  | { event: 'replay_done'; session_id: string }
  | AcpTurnStartEvent
  | AcpTurnDoneEvent
  | AcpPermissionRequestEvent
  | AcpElicitationRequestEvent
  | AcpNoticeEvent
  | AcpWorkspaceFilesEvent
  | AcpExitEvent;

export type AcpCommand =
  | {
      cmd: 'prompt';
      turn_id: string;
      text: string;
      attachments?: Array<{
        kind: 'image' | 'file';
        name: string;
        mime_type?: string;
        data_base64?: string;
        path?: string;
      }>;
    }
  | { cmd: 'cancel' }
  | { cmd: 'set_config'; config_id: 'model' | 'thought_level' | 'mode'; value: string }
  | {
      cmd: 'permission_reply';
      request_id: string | number;
      outcome: 'selected' | 'cancelled';
      option_id?: string;
    }
  | {
      cmd: 'elicitation_reply';
      request_id: string | number;
      action: 'accept' | 'decline' | 'cancel';
      content?: Record<string, string | number | boolean | string[]>;
    }
  | { cmd: 'switch_account'; account: string }
  | { cmd: 'set_mode'; mode: 'auto' | 'pinned' }
  | { cmd: 'list_files'; request_id: string; query: string; limit?: number }
  | { cmd: 'shutdown' };
