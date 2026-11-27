/**
 * Pure event-level ACP state transitions mapping normalized `AcpEvent` payloads to updated sessions.
 *
 * [INPUT]
 * - domain/acp::AcpEvent (POS: ACP 事件类型)
 * - domain/acpReducer::applySessionUpdate, finishTurnTimeline (POS: 更新事件规约)
 * - domain/format::folderName, localPart (POS: 文案格式化)
 * - domain/session::currentAccount, displayStateOf, isRotating, phaseOf, sessionTitle (POS: 会话语义)
 * - domain/types::AUTO, Session, SessionStatus (POS: 领域类型)
 * [OUTPUT]
 * - reduceAcpEvent / EventTransitionResult: 单条事件纯状态规约与后台通知元数据
 * [POS] ACP 会话事件规约器。把 ready/turn/permission/elicitation/status/exit 等后端事件转为不可变状态及提醒摘要。
 */

import type { AcpEvent } from './acp';
import { applySessionUpdate, finishTurnTimeline } from './acpReducer';
import { folderName, localPart } from './format';
import { currentAccount, displayStateOf, isRotating, phaseOf, sessionTitle } from './session';
import type { Session, SessionStatus } from './types';
import { AUTO } from './types';

export interface EventTransitionResult {
  session: Session;
  persist: boolean;
  desktopNotification?: { title: string; body: string };
  toast?: string;
}

let noticeSeq = 1;

export function reduceAcpEvent(
  current: Session,
  event: AcpEvent,
  isBackground: boolean,
  windowUnfocused: boolean,
): EventTransitionResult {
  const shouldNotify = isBackground || windowUnfocused;

  if (event.event === 'ready') {
    const status: SessionStatus = {
      mode: event.mode,
      model: event.model,
      thought_level: event.thought_level,
      permission_mode: event.permission_mode,
      account: event.account,
      state: 'running',
      conversation_id: event.session_id,
      title: current.status?.title,
      activity: current.activeTurnId ? 'busy' : 'idle',
      message: '',
      updated_at: Date.now() / 1000,
    };
    return {
      persist: true,
      session: {
        ...current,
        ready: true,
        model: event.model || current.model,
        thoughtLevel: event.thought_level || current.thoughtLevel,
        permissionMode: event.permission_mode || current.permissionMode,
        availableModels: event.available_models,
        thoughtLevels: event.thought_levels,
        availableModes: event.available_modes,
        pendingPermissions: [],
        pendingElicitations: [],
        status,
      },
    };
  }

  if (event.event === 'replay_start' || event.event === 'replay_done') {
    return { persist: false, session: { ...current, replaying: event.event === 'replay_start' } };
  }

  if (event.event === 'update') {
    const next = applySessionUpdate(current, event.update);
    return { persist: next.title !== current.title, session: next };
  }

  if (event.event === 'turn_start') {
    const timeline = event.auto_continued
      ? [
          ...current.timeline,
          {
            kind: 'notice' as const,
            id: `cont-${event.turn_id}`,
            level: 'info' as const,
            message: `已自动切换账号并继续：${current.status?.account ?? ''}`,
          },
        ]
      : current.timeline;
    return {
      persist: false,
      session: {
        ...current,
        activeTurnId: event.turn_id,
        unread: false,
        timeline,
        status: current.status ? { ...current.status, activity: 'busy' } : current.status,
      },
    };
  }

  if (event.event === 'turn_done') {
    const desktopNotification =
      !current.replaying && shouldNotify ? { title: current.title, body: '回复已完成' } : undefined;
    return {
      persist: false,
      desktopNotification,
      session: {
        ...current,
        activeTurnId: undefined,
        unread: current.unread || (!current.replaying && isBackground),
        pendingPermissions: [],
        pendingElicitations: [],
        timeline: finishTurnTimeline(current.timeline, event.suppress_quota_chunks),
        status: current.status ? { ...current.status, activity: 'idle' } : current.status,
      },
    };
  }

  if (event.event === 'permission_request') {
    const tc = event.tool_call;
    const toolTitle = typeof tc.title === 'string' ? tc.title : '工具权限请求';
    return {
      persist: false,
      desktopNotification: shouldNotify
        ? { title: `${current.title} 需要确认`, body: toolTitle }
        : undefined,
      session: {
        ...current,
        unread: current.unread || isBackground,
        pendingPermissions: [
          ...current.pendingPermissions,
          {
            requestId: event.request_id,
            sessionId: event.session_id,
            toolCall: {
              toolCallId: typeof tc.toolCallId === 'string' ? tc.toolCallId : undefined,
              title: toolTitle,
              kind: typeof tc.kind === 'string' ? tc.kind : undefined,
            },
            options: event.options,
          },
        ],
      },
    };
  }

  if (event.event === 'elicitation_request') {
    return {
      persist: false,
      desktopNotification: shouldNotify
        ? { title: `${current.title} 等待你的输入`, body: event.message || '请填写表单信息' }
        : undefined,
      session: {
        ...current,
        unread: current.unread || isBackground,
        pendingElicitations: [
          ...current.pendingElicitations,
          {
            requestId: event.request_id,
            sessionId: event.session_id,
            elicitationId: event.elicitation_id,
            message: event.message,
            schema: event.schema,
            toolCallId: event.tool_call_id || undefined,
          },
        ],
      },
    };
  }

  if (event.event === 'notice') {
    return {
      persist: false,
      session: {
        ...current,
        timeline: [
          ...current.timeline,
          {
            kind: 'notice',
            id: `n-${String(noticeSeq++)}`,
            level: event.level,
            message: event.message,
          },
        ],
      },
    };
  }

  if (event.event === 'status') {
    const status: SessionStatus = {
      mode: event.mode,
      model: event.model || current.model,
      thought_level: event.thought_level || current.thoughtLevel,
      permission_mode: event.permission_mode || current.permissionMode,
      account: event.account,
      state: event.state,
      conversation_id: event.session_id || current.status?.conversation_id || '',
      title:
        current.status?.title ??
        (current.title !== folderName(current.cwd) ? current.title : undefined),
      activity: current.activeTurnId ? 'busy' : 'idle',
      message: event.message,
      updated_at: Date.now() / 1000,
      ...(event.connection_problem
        ? {
            connection_problem: event.connection_problem,
            connection_problem_at: current.status?.connection_problem_at ?? Date.now(),
          }
        : {}),
    };
    const nextTitle = sessionTitle({ ...current, status });
    const prevPhase = phaseOf(current);
    const prevDisplay = displayStateOf(current);
    const nextDisplay = displayStateOf({ ...current, status });
    const continuing = nextDisplay === 'busy' || nextDisplay === 'switching';
    const needsAttention =
      (prevDisplay === 'busy' && nextDisplay === 'idle') ||
      (prevPhase !== 'exhausted' && status.state === 'exhausted') ||
      (prevPhase !== 'failed' && status.state === 'failed');
    const before = currentAccount(current);
    const rotated =
      isRotating(current) && before !== '' && status.account !== '' && status.account !== before;
    return {
      persist: true,
      desktopNotification:
        needsAttention && shouldNotify
          ? { title: nextTitle, body: status.message || '需要处理' }
          : undefined,
      toast: rotated ? `「${nextTitle}」已自动换到 ${localPart(status.account)}` : undefined,
      session: {
        ...current,
        status,
        account: event.mode === 'auto' ? AUTO : event.account || current.account,
        model: status.model || current.model,
        thoughtLevel: status.thought_level || current.thoughtLevel,
        permissionMode: status.permission_mode || current.permissionMode,
        title: nextTitle,
        unread: continuing ? false : current.unread || (isBackground && needsAttention),
        ...(status.state === 'switching' || status.state === 'failed' || status.state === 'exhausted'
          ? { pendingPermissions: [], pendingElicitations: [] }
          : {}),
        ...(status.connection_problem ? {} : { dismissedProblemAt: undefined }),
      },
    };
  }

  if (event.event === 'exit') {
    return {
      persist: false,
      desktopNotification: shouldNotify ? { title: current.title, body: '会话已结束' } : undefined,
      session: {
        ...current,
        exitCode: event.code,
        activeTurnId: undefined,
        unread: current.unread || isBackground,
        pendingPermissions: [],
        pendingElicitations: [],
        timeline: finishTurnTimeline(current.timeline, 0),
        status: current.status ? { ...current.status, activity: 'idle' } : current.status,
      },
    };
  }

  return { persist: false, session: current };
}
