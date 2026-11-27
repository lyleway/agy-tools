/**
 * [INPUT]
 * - bridge::getBridge (POS: 原生文件选择器与拖拽监听)
 * - components/composer/attachmentHelpers::attachFilePaths, readBrowserFiles (POS: 附件构建与校验)
 * - components/composer/AttachmentBar::AttachmentBar (POS: 附件条)
 * - components/composer/AutocompleteMenu::AutocompleteItem, AutocompleteMenu (POS: 补全弹窗)
 * - components/composer/ComposerControls::ComposerControls (POS: 模型/深度/权限与操作栏)
 * - domain/acp::Attachment, SlashCommand, WorkspaceFileItem (POS: ACP 类型)
 * - domain/session::effectiveModelOf, effectivePermissionModeOf, effectiveThoughtLevelOf (POS: 会话有效值)
 * - domain/types::Session (POS: 会话领域模型)
 * - state/sessions::isAlive (POS: 会话存活判断)
 * - state/ui::useUi (POS: 界面提示)
 * [OUTPUT]
 * - ChatComposer: 原生编辑体验的智能输入框（系统级删词、10MB 贴图守卫、`@` 防抖补全与原生多选附件）
 * [POS] 原生对话输入区。彻底替代 PTY 输入，原生支持 macOS/Windows 全套文本快捷键与多媒体上下文附带。
 */

import {
  memo,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ClipboardEvent,
  type DragEvent,
  type KeyboardEvent,
} from 'react';
import { getBridge } from '../../bridge';
import type { Attachment, SlashCommand, WorkspaceFileItem } from '../../domain/acp';
import {
  effectiveModelOf,
  effectivePermissionModeOf,
  effectiveThoughtLevelOf,
} from '../../domain/session';
import type { Session } from '../../domain/types';
import { isAlive } from '../../state/sessions';
import { useUi } from '../../state/ui';
import { attachFilePaths, readBrowserFiles } from './attachmentHelpers';
import { AttachmentBar } from './AttachmentBar';
import { AutocompleteMenu, type AutocompleteItem } from './AutocompleteMenu';
import { ComposerControls } from './ComposerControls';
import { Button } from '../ui/Button';

interface ChatComposerProps {
  session: Session;
  active: boolean;
  workspaceFiles: readonly WorkspaceFileItem[];
  onSend: (text: string, attachments: Attachment[]) => void;
  onCancel: () => void;
  onChangeConfig: (configId: 'model' | 'thought_level' | 'mode', value: string) => void;
  onRequestFiles: (query: string) => void;
  onUpdateDraft: (text: string, attachments: Attachment[]) => void;
  onNewSessionHere: () => void;
  onReloadEnded?: () => void;
}

const FILE_SEARCH_INTERVAL_MS = 80;

function detectTrigger(text: string, caret: number): { kind: '@' | '/'; query: string; start: number } | null {
  const before = text.slice(0, caret);
  const slashMatch = /(?:^|\s)\/([^\s]*)$/.exec(before);
  if (slashMatch?.[1] !== undefined) {
    const start = before.lastIndexOf('/');
    return { kind: '/', query: slashMatch[1], start };
  }
  const atMatch = /(?:^|\s)@([^\s]*)$/.exec(before);
  if (atMatch?.[1] !== undefined) {
    const start = before.lastIndexOf('@');
    return { kind: '@', query: atMatch[1], start };
  }
  return null;
}

export const ChatComposer = memo(function ChatComposer({
  session,
  active,
  workspaceFiles,
  onSend,
  onCancel,
  onChangeConfig,
  onRequestFiles,
  onUpdateDraft,
  onNewSessionHere,
  onReloadEnded,
}: ChatComposerProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const draftRef = useRef(session.draft);
  const updateDraftRef = useRef(onUpdateDraft);
  const lastFileReqAtRef = useRef(0);
  const fileTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [caret, setCaret] = useState(0);
  const [dismissedTrigger, setDismissedTrigger] = useState<string | null>(null);
  const notify = useUi((state) => state.notify);

  useEffect(() => {
    draftRef.current = session.draft;
    updateDraftRef.current = onUpdateDraft;
  }, [session.draft, onUpdateDraft]);

  const alive = isAlive(session);
  const running = Boolean(session.activeTurnId);
  const text = session.draft.text;
  const attachments = session.draft.attachments;

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${String(Math.min(220, Math.max(44, el.scrollHeight)))}px`;
  }, [text]);

  useEffect(() => {
    const el = textareaRef.current;
    if (el && active && alive && session.ready) el.focus();
  }, [session.id, active, alive, session.ready]);

  const trigger = useMemo(() => detectTrigger(text, caret), [text, caret]);
  const triggerKey = trigger ? `${trigger.kind}:${String(trigger.start)}` : null;
  const triggerKind = trigger?.kind ?? null;
  const triggerQuery = trigger?.query ?? '';

  useEffect(() => {
    if (fileTimerRef.current !== null) {
      clearTimeout(fileTimerRef.current);
      fileTimerRef.current = null;
    }
    if (triggerKind !== '@') return;
    const elapsed = Date.now() - lastFileReqAtRef.current;
    if (elapsed >= FILE_SEARCH_INTERVAL_MS) {
      lastFileReqAtRef.current = Date.now();
      onRequestFiles(triggerQuery);
      return;
    }
    fileTimerRef.current = setTimeout(() => {
      fileTimerRef.current = null;
      lastFileReqAtRef.current = Date.now();
      onRequestFiles(triggerQuery);
    }, FILE_SEARCH_INTERVAL_MS - elapsed);
    return () => {
      if (fileTimerRef.current !== null) {
        clearTimeout(fileTimerRef.current);
        fileTimerRef.current = null;
      }
    };
  }, [triggerKind, triggerQuery, onRequestFiles]);

  const suggestions = useMemo<AutocompleteItem[]>(() => {
    if (!trigger || triggerKey === dismissedTrigger) return [];
    if (trigger.kind === '/') {
      const q = trigger.query.toLowerCase();
      return session.slashCommands
        .filter((cmd: SlashCommand) => !q || cmd.name.toLowerCase().includes(q))
        .slice(0, 10)
        .map((cmd) => ({
          key: `cmd-${cmd.name}`,
          label: `/${cmd.name}`,
          detail: cmd.description,
          kind: 'command',
          insertText: `/${cmd.name} `,
        }));
    }
    return workspaceFiles.slice(0, 12).map((file) => ({
      key: `file-${file.path}`,
      label: file.path,
      detail: '',
      kind: 'file',
      insertText: `@${file.path} `,
    }));
  }, [trigger, triggerKey, dismissedTrigger, session.slashCommands, workspaceFiles]);

  const triggerSig = trigger ? `${trigger.kind}:${trigger.query}:${String(suggestions.length)}` : '';
  const [selection, setSelection] = useState({ sig: triggerSig, index: 0 });
  const selectedIndex = selection.sig === triggerSig ? selection.index : 0;

  const setSelectedIndex = (updater: number | ((idx: number) => number)) => {
    const next = typeof updater === 'function' ? updater(selectedIndex) : updater;
    setSelection({ sig: triggerSig, index: next });
  };

  const setDraft = (nextText: string, nextAtts: Attachment[]) => {
    const nextDraft = { text: nextText, attachments: nextAtts };
    draftRef.current = nextDraft;
    onUpdateDraft(nextText, nextAtts);
  };

  const applySuggestion = (item: AutocompleteItem) => {
    if (!trigger) return;
    const before = text.slice(0, trigger.start);
    const after = text.slice(caret);
    const nextText = `${before}${item.insertText}${after}`;
    setDraft(nextText, attachments);
    setDismissedTrigger(null);
    const nextCaret = before.length + item.insertText.length;
    setTimeout(() => {
      textareaRef.current?.focus();
      textareaRef.current?.setSelectionRange(nextCaret, nextCaret);
      setCaret(nextCaret);
    }, 0);
  };

  const appendAttachment = useCallback((att: Attachment) => {
    const latest = draftRef.current;
    const nextDraft = { text: latest.text, attachments: [...latest.attachments, att] };
    draftRef.current = nextDraft;
    updateDraftRef.current(nextDraft.text, nextDraft.attachments);
  }, []);

  const notifyError = useCallback((message: string) => {
    notify(message, 'error');
  }, [notify]);

  const handlePaste = (e: ClipboardEvent<HTMLTextAreaElement>) => {
    const files: File[] = [];
    for (const item of Array.from(e.clipboardData.items)) {
      if (item.kind === 'file') {
        const f = item.getAsFile();
        if (f) files.push(f);
      }
    }
    if (files.length > 0) {
      e.preventDefault();
      readBrowserFiles(files, appendAttachment, notifyError);
    }
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    if (e.dataTransfer.files.length > 0) {
      e.preventDefault();
      readBrowserFiles(e.dataTransfer.files, appendAttachment, notifyError);
    }
  };

  useEffect(() => {
    if (!active || !alive) return;
    return getBridge().onFileDrag((ev) => {
      if (ev.kind === 'drop') attachFilePaths(ev.paths, appendAttachment, notifyError);
    });
  }, [session.id, active, alive, appendAttachment, notifyError]);

  const handlePickAttachment = () => {
    void getBridge()
      .pickFiles(session.cwd)
      .then((paths) => {
        if (paths && paths.length > 0) attachFilePaths(paths, appendAttachment, notifyError);
      })
      .catch(() => undefined);
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (suggestions.length > 0) {
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        setSelectedIndex((idx) => (idx + 1) % suggestions.length);
        return;
      }
      if (e.key === 'ArrowUp') {
        e.preventDefault();
        setSelectedIndex((idx) => (idx - 1 + suggestions.length) % suggestions.length);
        return;
      }
      if (e.key === 'Tab' || (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing)) {
        const chosen = suggestions[selectedIndex];
        if (chosen) {
          e.preventDefault();
          applySuggestion(chosen);
          return;
        }
      }
      if (e.key === 'Escape') {
        e.preventDefault();
        setDismissedTrigger(triggerKey);
        return;
      }
    }

    if (e.key === 'Escape' && running) {
      e.preventDefault();
      onCancel();
      return;
    }

    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      if (alive && session.ready && (text.trim() !== '' || attachments.length > 0)) {
        onSend(text, attachments);
      }
    }
  };

  if (!alive) {
    return (
      <div className="composer-ended">
        <span>当前会话已结束</span>
        <div className="composer-ended__actions">
          {onReloadEnded && session.status?.conversation_id && (
            <Button variant="secondary" small onClick={onReloadEnded}>
              重新加载并继续
            </Button>
          )}
          <Button variant="primary" small onClick={onNewSessionHere}>
            在此目录新建对话
          </Button>
        </div>
      </div>
    );
  }

  return (
    <div className="composer-wrap" onDragOver={(e) => { e.preventDefault(); }} onDrop={handleDrop}>
      <AutocompleteMenu
        items={suggestions}
        selectedIndex={selectedIndex}
        onHover={setSelectedIndex}
        onSelect={applySuggestion}
      />

      <div className={`composer-box${!session.ready ? ' is-booting' : ''}`}>
        <AttachmentBar
          attachments={attachments}
          onRemove={(attId) => { setDraft(
              text,
              attachments.filter((a) => a.id !== attId),
            ); }
          }
        />

        <textarea
          ref={textareaRef}
          className="composer-textarea"
          rows={2}
          disabled={!session.ready}
          value={text}
          placeholder={session.ready ? '输入消息… (Enter 发送，Shift+Enter 换行，@ 引用文件，/ 命令，⌘V 粘贴截图)' : '正在建立会话连接…'}
          aria-label="对话输入框"
          onChange={(e) => {
            setDismissedTrigger(null);
            setDraft(e.target.value, attachments);
            setCaret(e.target.selectionStart);
          }}
          onClick={(e) => { setCaret(e.currentTarget.selectionStart); }}
          onKeyUp={(e) => { setCaret(e.currentTarget.selectionStart); }}
          onKeyDown={handleKeyDown}
          onPaste={handlePaste}
        />

        <ComposerControls
          disabled={!alive}
          ready={session.ready}
          running={running}
          canSend={text.trim() !== '' || attachments.length > 0}
          model={effectiveModelOf(session)}
          thoughtLevel={effectiveThoughtLevelOf(session)}
          permissionMode={effectivePermissionModeOf(session)}
          availableModels={session.availableModels}
          thoughtLevels={session.thoughtLevels}
          availableModes={session.availableModes}
          contextUsage={session.contextUsage}
          onPickAttachment={handlePickAttachment}
          onChangeConfig={onChangeConfig}
          onSend={() => { onSend(text, attachments); }}
          onCancel={onCancel}
        />
      </div>
    </div>
  );
});
