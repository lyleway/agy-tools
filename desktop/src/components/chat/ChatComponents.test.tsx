import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { installBridge, resetApp } from '../../test/harness';
import { DiffView } from './DiffView';
import { ElicitationCard } from './ElicitationCard';
import { MarkdownView } from './MarkdownView';
import { PermissionCard } from './PermissionCard';
import { ToolCallCard } from './ToolCallCard';

beforeEach(() => {
  resetApp();
});

describe('MarkdownView', () => {
  it('renders AST headings, safe links via bridge.openUrl, strips unsafe protocols, and copies code blocks', async () => {
    const bridge = installBridge();
    const user = userEvent.setup();
    const openUrl = vi.spyOn(bridge, 'openUrl');
    const writeText = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue(undefined);

    render(
      <MarkdownView
        text={[
          '## 架构总结',
          '',
          '访问 [官网](https://example.com) 或 [危险链接](javascript:alert(1))。',
          '',
          '```ts',
          'const x = 42;',
          '```',
        ].join('\n')}
      />,
    );

    expect(screen.getByRole('heading', { name: '架构总结' })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: '危险链接' })).not.toBeInTheDocument();

    await user.click(screen.getByRole('link', { name: '官网' }));
    expect(openUrl).toHaveBeenCalledWith('https://example.com');

    await user.click(screen.getByRole('button', { name: '复制代码' }));
    expect(writeText).toHaveBeenCalledWith('const x = 42;');
    await waitFor(() => {
      expect(screen.getByText('已复制')).toBeInTheDocument();
    });
  });
});

describe('DiffView', () => {
  it('renders added, deleted, and context lines for file diffs', () => {
    const { container } = render(
      <DiffView
        diff={{
          type: 'diff',
          path: 'src/app.ts',
          oldText: 'line1\noldLine\nline3',
          newText: 'line1\nnewLine\nline3',
        }}
      />,
    );

    expect(screen.getByText('src/app.ts')).toBeInTheDocument();
    expect(container.querySelectorAll('.diff-line--del')).toHaveLength(1);
    expect(container.querySelectorAll('.diff-line--add')).toHaveLength(1);
    expect(container.querySelectorAll('.diff-line--context')).toHaveLength(2);
    expect(screen.getByText('oldLine')).toBeInTheDocument();
    expect(screen.getByText('newLine')).toBeInTheDocument();
  });
});

describe('PermissionCard', () => {
  it('submits selected optionId or cancellation cleanly', async () => {
    const onReply = vi.fn();
    const user = userEvent.setup();

    render(
      <PermissionCard
        request={{
          requestId: 'req-1',
          sessionId: 'conv-1',
          toolCall: { toolCallId: 'tc-1', title: '运行 pnpm test', kind: 'execute' },
          options: [
            { optionId: 'allow-once', name: '允许本次', kind: 'allow_once' },
            { optionId: 'reject', name: '拒绝', kind: 'reject_once' },
          ],
        }}
        onReply={onReply}
      />,
    );

    await user.click(screen.getByRole('button', { name: '允许本次' }));
    expect(onReply).toHaveBeenCalledWith('selected', 'allow-once');

    await user.click(screen.getByRole('button', { name: '取消' }));
    expect(onReply).toHaveBeenCalledWith('cancelled');
  });
});

describe('ElicitationCard', () => {
  it('renders JSON Schema controls and submits structured answers, decline, or cancel', async () => {
    const onReply = vi.fn();
    const user = userEvent.setup();

    render(
      <ElicitationCard
        request={{
          requestId: 'el-1',
          sessionId: 'conv-1',
          elicitationId: 'e-1',
          message: '配置构建参数',
          schema: {
            type: 'object',
            required: ['env'],
            properties: {
              env: { type: 'string', title: '环境', enum: ['staging', 'production'] },
              dryRun: { type: 'boolean', title: '仅演练', default: false },
              note: { type: 'string', title: '备注' },
            },
          },
        }}
        onReply={onReply}
      />,
    );

    await user.selectOptions(screen.getByRole('combobox', { name: /环境/ }), 'production');
    await user.click(screen.getByRole('checkbox', { name: /仅演练/ }));
    await user.type(screen.getByRole('textbox', { name: /备注/ }), 'nightly');
    await user.click(screen.getByRole('button', { name: '提交' }));

    expect(onReply).toHaveBeenCalledWith('accept', {
      env: 'production',
      dryRun: true,
      note: 'nightly',
    });

    await user.click(screen.getByRole('button', { name: '拒绝' }));
    expect(onReply).toHaveBeenCalledWith('decline');
  });

  it('keeps cleared numeric fields unset instead of coercing empty strings to zero', async () => {
    const onReply = vi.fn();
    const user = userEvent.setup();

    render(
      <ElicitationCard
        request={{
          requestId: 'el-num',
          sessionId: 'conv-1',
          elicitationId: 'e-2',
          message: '可选数字参数',
          schema: {
            type: 'object',
            required: ['label'],
            properties: {
              retries: { type: 'integer', title: '重试次数' },
              label: { type: 'string', title: '标签' },
            },
          },
        }}
        onReply={onReply}
      />,
    );

    const numInput = screen.getByRole('spinbutton', { name: /重试次数/ });
    await user.type(numInput, '5');
    await user.clear(numInput);
    await user.type(screen.getByRole('textbox', { name: /标签/ }), 'canary');
    await user.click(screen.getByRole('button', { name: '提交' }));

    expect(onReply).toHaveBeenCalledWith('accept', { label: 'canary' });
  });
});

describe('ToolCallCard', () => {
  it('auto-expands when an in-progress tool updates with diff or failure while respecting manual toggles', async () => {
    const user = userEvent.setup();
    const { rerender } = render(
      <ToolCallCard
        toolCall={{
          toolCallId: 'tc-auto',
          title: '编辑文件',
          kind: 'edit',
          status: 'in_progress',
          locations: [],
          content: [],
        }}
      />,
    );

    expect(screen.getByRole('button', { name: /编辑文件/ })).toHaveAttribute('aria-expanded', 'false');

    rerender(
      <ToolCallCard
        toolCall={{
          toolCallId: 'tc-auto',
          title: '编辑文件',
          kind: 'edit',
          status: 'completed',
          locations: [],
          content: [{ type: 'diff', path: 'src/a.ts', oldText: 'old', newText: 'new' }],
        }}
      />,
    );

    expect(screen.getByRole('button', { name: /编辑文件/ })).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText('src/a.ts')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /编辑文件/ }));
    expect(screen.getByRole('button', { name: /编辑文件/ })).toHaveAttribute('aria-expanded', 'false');

    rerender(
      <ToolCallCard
        key="tc-fail"
        toolCall={{
          toolCallId: 'tc-fail',
          title: '运行命令',
          kind: 'execute',
          status: 'in_progress',
          locations: [],
          content: [],
        }}
      />,
    );
    expect(screen.getByRole('button', { name: /运行命令/ })).toHaveAttribute('aria-expanded', 'false');

    rerender(
      <ToolCallCard
        key="tc-fail"
        toolCall={{
          toolCallId: 'tc-fail',
          title: '运行命令',
          kind: 'execute',
          status: 'failed',
          locations: [],
          content: [{ type: 'content', text: 'exit code 1' }],
        }}
      />,
    );
    expect(screen.getByRole('button', { name: /运行命令/ })).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText('exit code 1')).toBeInTheDocument();
  });
});
