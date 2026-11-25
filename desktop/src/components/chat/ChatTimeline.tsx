/**
 * [INPUT]
 * - components/chat/ElicitationCard::ElicitationCard (POS: 结构化表单审批卡片)
 * - components/chat/MarkdownView::MarkdownView (POS: Markdown AST 渲染)
 * - components/chat/PermissionCard::PermissionCard (POS: 工具权限审批卡片)
 * - components/chat/ThinkingBlock::ThinkingBlock (POS: 思考过程折叠块)
 * - components/chat/ToolCallCard::ToolCallCard (POS: 工具执行与 Diff 卡片)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/acp (POS: ACP 时间线数据)
 * - domain/acpReducer::assistantText (POS: 文本拼合)
 * [OUTPUT]
 * - ChatTimeline: 原生滚动时间线，支持智能粘底滚动、Prompt 导航锚点与搜索定位
 * [POS] 对话时间线。渲染用户消息（含附件）、AI 思考、Markdown 回复、工具调用/Diff、计划与待审批交互卡片。
 */

import { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { PendingElicitation, PendingPermission, TimelineItem } from '../../domain/acp';
import { assistantText } from '../../domain/acpReducer';
import { Icon } from '../ui/Icon';
import { ElicitationCard } from './ElicitationCard';
import { MarkdownView } from './MarkdownView';
import { PermissionCard } from './PermissionCard';
import { ThinkingBlock } from './ThinkingBlock';
import { ToolCallCard } from './ToolCallCard';

interface ChatTimelineProps {
  sessionId: string;
  timeline: TimelineItem[];
  pendingPermissions: PendingPermission[];
  pendingElicitations: PendingElicitation[];
  isRunning: boolean;
  replaying: boolean;
  searchQuery: string;
  matchedItemIds: string[];
  activeMatchedId: string | null;
  onReplyPermission: (reqId: string | number, outcome: 'selected' | 'cancelled', optionId?: string) => void;
  onReplyElicitation: (
    reqId: string | number,
    action: 'accept' | 'decline' | 'cancel',
    content?: Record<string, string | number | boolean | string[]>,
  ) => void;
}

interface TimelineRowProps {
  item: TimelineItem;
  isMatch: boolean;
  isActiveMatch: boolean;
  onRowRef: (id: string, el: HTMLElement | null) => void;
}

const TimelineRow = memo(function TimelineRow({
  item,
  isMatch,
  isActiveMatch,
  onRowRef,
}: TimelineRowProps) {
  const cls = isMatch ? (isActiveMatch ? ' is-match-active' : ' is-match') : '';
  const bindRef = (el: HTMLElement | null) => { onRowRef(item.id, el); };

  if (item.kind === 'user') {
    return (
      <article ref={bindRef} className={`msg msg--user${cls}`}>
        {item.attachments.length > 0 && (
          <div className="msg__attachments">
            {item.attachments.map((att) =>
              att.kind === 'image' ? (
                <img key={att.id} src={att.previewUrl} alt={att.name} className="msg__img" />
              ) : (
                <span key={att.id} className="msg__file-chip">
                  <Icon name="file" size={12} />
                  <span>{att.name}</span>
                </span>
              ),
            )}
          </div>
        )}
        {item.text && <div className="msg__bubble-user">{item.text}</div>}
      </article>
    );
  }

  if (item.kind === 'assistant') {
    const text = assistantText(item);
    return (
      <article ref={bindRef} className={`msg msg--assistant${cls}`}>
        {item.thinkingText && <ThinkingBlock text={item.thinkingText} streaming={item.streaming && !text} />}
        {text && <MarkdownView text={text} />}
        {item.streaming && <span className="msg__cursor" aria-label="正在生成回复" />}
      </article>
    );
  }

  if (item.kind === 'tool_call') {
    return (
      <div ref={bindRef} className={`msg msg--tool${cls}`}>
        <ToolCallCard toolCall={item.toolCall} />
      </div>
    );
  }

  if (item.kind === 'plan') {
    return (
      <div ref={bindRef} className={`plan-card${cls}`}>
        <div className="plan-card__head">
          <Icon name="list" size={13} />
          <span>执行计划</span>
        </div>
        <ul className="plan-card__items">
          {item.entries.map((entry, idx) => (
            <li key={idx} className={`plan-card__item plan-card__item--${entry.status}`}>
              <span className="plan-card__dot" />
              <span>{entry.content}</span>
            </li>
          ))}
        </ul>
      </div>
    );
  }

  return (
    <div ref={bindRef} className={`timeline-notice timeline-notice--${item.level}${cls}`}>
      <span>{item.message}</span>
    </div>
  );
});

export function ChatTimeline({
  sessionId,
  timeline,
  pendingPermissions,
  pendingElicitations,
  isRunning,
  replaying,
  searchQuery,
  matchedItemIds,
  activeMatchedId,
  onReplyPermission,
  onReplyElicitation,
}: ChatTimelineProps) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const itemRefs = useRef<Map<string, HTMLElement>>(new Map());
  const stickBottomRef = useRef(true);
  const scrollRafRef = useRef<number | null>(null);
  const [scrolledAwaySession, setScrolledAwaySession] = useState<string | null>(null);
  const showScrollBottom = scrolledAwaySession === sessionId && timeline.length > 0;

  const setRowRef = useCallback((id: string, el: HTMLElement | null) => {
    if (el) itemRefs.current.set(id, el);
    else itemRefs.current.delete(id);
  }, []);

  useEffect(() => {
    return () => {
      if (scrollRafRef.current !== null && typeof cancelAnimationFrame === 'function') {
        cancelAnimationFrame(scrollRafRef.current);
      }
    };
  }, []);

  useEffect(() => {
    stickBottomRef.current = true;
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [sessionId]);

  useEffect(() => {
    if (!stickBottomRef.current) return;
    const el = scrollRef.current;
    if (!el) return;
    if (typeof requestAnimationFrame !== 'function') {
      el.scrollTop = el.scrollHeight;
      return;
    }
    if (scrollRafRef.current !== null) return;
    scrollRafRef.current = requestAnimationFrame(() => {
      scrollRafRef.current = null;
      const box = scrollRef.current;
      if (box && stickBottomRef.current) box.scrollTop = box.scrollHeight;
    });
  }, [timeline, pendingPermissions.length, pendingElicitations.length]);

  useEffect(() => {
    if (!activeMatchedId) return;
    const target = itemRefs.current.get(activeMatchedId);
    target?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }, [activeMatchedId]);

  const handleScroll = () => {
    const el = scrollRef.current;
    if (!el) return;
    const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
    const nearBottom = distance < 72;
    stickBottomRef.current = nearBottom;
    setScrolledAwaySession(nearBottom ? null : sessionId);
  };

  const jumpToBottom = () => {
    const el = scrollRef.current;
    if (!el) return;
    stickBottomRef.current = true;
    setScrolledAwaySession(null);
    el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' });
  };

  const userAnchors = useMemo(
    () =>
      timeline.filter(
        (item): item is Extract<TimelineItem, { kind: 'user' }> => item.kind === 'user',
      ),
    [timeline],
  );
  const matchSet = useMemo(() => new Set(matchedItemIds), [matchedItemIds]);

  return (
    <div className="chat-timeline-wrap">
      <div ref={scrollRef} className="chat-timeline" onScroll={handleScroll}>
        <div className="chat-timeline__inner">
          {timeline.length === 0 && !isRunning && !replaying && (
            <div className="chat-empty-hint">
              <p>已连接到 Antigravity 原生工作区</p>
              <span>输入问题、粘贴截图、拖入文件，或输入 / 调用技能与 @ 引用文件</span>
            </div>
          )}

          {timeline.map((item) => (
            <TimelineRow
              key={item.id}
              item={item}
              isMatch={searchQuery !== '' && matchSet.has(item.id)}
              isActiveMatch={item.id === activeMatchedId}
              onRowRef={setRowRef}
            />
          ))}

          {pendingPermissions.map((req) => (
            <PermissionCard
              key={String(req.requestId)}
              request={req}
              onReply={(outcome, opt) => { onReplyPermission(req.requestId, outcome, opt); }}
            />
          ))}

          {pendingElicitations.map((req) => (
            <ElicitationCard
              key={String(req.requestId)}
              request={req}
              onReply={(action, content) => { onReplyElicitation(req.requestId, action, content); }}
            />
          ))}
        </div>
      </div>

      {userAnchors.length > 1 && (
        <nav className="chat-anchor-rail" aria-label="问题跳转">
          {userAnchors.map((anchor, idx) => (
            <button
              key={anchor.id}
              type="button"
              className="chat-anchor-rail__dot"
              title={anchor.text.slice(0, 60) || `第 ${String(idx + 1)} 轮`}
              aria-label={`跳转到第 ${String(idx + 1)} 轮提问`}
              onClick={() => itemRefs.current.get(anchor.id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
            />
          ))}
        </nav>
      )}

      {showScrollBottom && (
        <button type="button" className="chat-jump-bottom" onClick={jumpToBottom} aria-label="回到底部">
          <Icon name="arrowDown" size={14} />
          <span>回到底部</span>
        </button>
      )}
    </div>
  );
}
