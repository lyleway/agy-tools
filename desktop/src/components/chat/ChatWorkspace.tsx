/**
 * [INPUT]
 * - components/chat/ChatSearchBar::ChatSearchBar (POS: 会话内搜索)
 * - components/chat/ChatTimeline::ChatTimeline (POS: 对话时间线)
 * - components/composer/ChatComposer::ChatComposer (POS: 原生输入框)
 * - domain/acp::WorkspaceFileItem (POS: 工作区文件候选项)
 * - domain/acpReducer::assistantText (POS: 回复文本聚合)
 * - domain/types::Session (POS: 会话领域模型)
 * - state/commands::openNewSession, resumeSession (POS: 用户命令)
 * - state/sessions::useSessions (POS: 会话状态仓库)
 * - state/ui::useUi (POS: 界面状态)
 * [OUTPUT]
 * - ChatWorkspace: 完整原生 ACP 工作区（时间线 + 查找 + 拖拽蒙层 + 输入区）
 * [POS] 会话主工作区。协调单个激活会话的搜索、拖拽提示、时间线展示与消息发送控制。
 */

import { useCallback, useEffect, useMemo, useState } from 'react';
import type { Attachment, TimelineItem } from '../../domain/acp';
import { assistantText } from '../../domain/acpReducer';
import type { Session } from '../../domain/types';
import { openNewSession, resumeSession } from '../../state/commands';
import { useSessions } from '../../state/sessions';
import { useUi } from '../../state/ui';
import { ChatSearchBar } from './ChatSearchBar';
import { ChatTimeline } from './ChatTimeline';
import { ChatComposer } from '../composer/ChatComposer';

interface ChatWorkspaceProps {
  session: Session;
  active: boolean;
}

const EMPTY_FILES = [] as const;

function itemSearchText(item: TimelineItem): string {
  switch (item.kind) {
    case 'user':
      return item.text;
    case 'assistant':
      return `${item.thinkingText}\n${assistantText(item)}`;
    case 'tool_call':
      return `${item.toolCall.title}\n${item.toolCall.rawOutput ?? ''}`;
    case 'plan':
      return item.entries.map((e) => e.content).join('\n');
    case 'notice':
      return item.message;
  }
}

export function ChatWorkspace({ session, active }: ChatWorkspaceProps) {
  const workspaceFiles = useSessions(
    (s) => s.workspaceFiles[session.id] ?? EMPTY_FILES,
  );
  const fileDragOver = useUi((s) => s.fileDragOver);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const searchKey = `${session.id}\0${searchQuery}`;
  const [matchCursor, setMatchCursor] = useState({ key: searchKey, index: 0 });

  useEffect(() => {
    if (!active) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && !e.shiftKey && e.key.toLowerCase() === 'f') {
        e.preventDefault();
        setSearchOpen(true);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => { window.removeEventListener('keydown', onKeyDown); };
  }, [active]);

  const matchedItemIds = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return [];
    const ids: string[] = [];
    for (const item of session.timeline) {
      if (itemSearchText(item).toLowerCase().includes(q)) ids.push(item.id);
    }
    return ids;
  }, [session.timeline, searchQuery]);

  const activeMatchIdx = matchCursor.key === searchKey ? matchCursor.index : 0;
  const activeMatchedId = matchedItemIds[activeMatchIdx] ?? null;

  const handleReplyPermission = useCallback(
    (reqId: string | number, outcome: 'selected' | 'cancelled', opt?: string) => {
      useSessions.getState().replyPermission(session.id, reqId, outcome, opt);
    },
    [session.id],
  );
  const handleReplyElicitation = useCallback(
    (
      reqId: string | number,
      action: 'accept' | 'decline' | 'cancel',
      content?: Record<string, string | number | boolean | string[]>,
    ) => {
      useSessions.getState().replyElicitation(session.id, reqId, action, content);
    },
    [session.id],
  );
  const handleSend = useCallback(
    (txt: string, atts: Attachment[]) => {
      void useSessions.getState().sendPrompt(session.id, txt, atts);
    },
    [session.id],
  );
  const handleCancel = useCallback(() => {
    useSessions.getState().cancelTurn(session.id);
  }, [session.id]);
  const handleChangeConfig = useCallback(
    (cid: 'model' | 'thought_level' | 'mode', val: string) => {
      useSessions.getState().setConfig(session.id, cid, val);
    },
    [session.id],
  );
  const handleRequestFiles = useCallback(
    (q: string) => {
      useSessions.getState().requestFiles(session.id, q);
    },
    [session.id],
  );
  const handleUpdateDraft = useCallback(
    (txt: string, atts: Attachment[]) => {
      useSessions.getState().updateDraft(session.id, { text: txt, attachments: atts });
    },
    [session.id],
  );
  const handleNewSessionHere = useCallback(() => {
    openNewSession({
      cwd: session.cwd,
      account: session.account,
      model: session.model,
      ...(session.proxy ? { proxy: session.proxy } : {}),
    });
  }, [session.cwd, session.account, session.model, session.proxy]);
  const conversationId = session.status?.conversation_id ?? '';
  const handleReloadEnded = useMemo(
    () =>
      conversationId
        ? () => {
            void resumeSession(session, session.account);
          }
        : undefined,
    [conversationId, session],
  );

  return (
    <div className={`chat-workspace${active ? ' is-active' : ''}`} hidden={!active}>
      {active && fileDragOver && (
        <div className="chat-drop-overlay" aria-hidden="true">
          <span>拖放文件或图片到此处，添加到对话上下文</span>
        </div>
      )}

      <ChatSearchBar
        open={searchOpen}
        query={searchQuery}
        matchCount={matchedItemIds.length}
        activeMatch={activeMatchIdx}
        onQueryChange={setSearchQuery}
        onStep={(delta) => {
          setMatchCursor({
            key: searchKey,
            index:
              matchedItemIds.length === 0
                ? 0
                : (activeMatchIdx + delta + matchedItemIds.length) % matchedItemIds.length,
          });
        }}
        onClose={() => {
          setSearchOpen(false);
          setSearchQuery('');
        }}
      />

      <ChatTimeline
        sessionId={session.id}
        timeline={session.timeline}
        pendingPermissions={session.pendingPermissions}
        pendingElicitations={session.pendingElicitations}
        isRunning={Boolean(session.activeTurnId)}
        replaying={session.replaying}
        searchQuery={searchQuery}
        matchedItemIds={matchedItemIds}
        activeMatchedId={activeMatchedId}
        onReplyPermission={handleReplyPermission}
        onReplyElicitation={handleReplyElicitation}
      />

      <ChatComposer
        session={session}
        active={active}
        workspaceFiles={workspaceFiles}
        onSend={handleSend}
        onCancel={handleCancel}
        onChangeConfig={handleChangeConfig}
        onRequestFiles={handleRequestFiles}
        onUpdateDraft={handleUpdateDraft}
        onNewSessionHere={handleNewSessionHere}
        onReloadEnded={handleReloadEnded}
      />
    </div>
  );
}
