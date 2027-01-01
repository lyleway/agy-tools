import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { SESSION_NAME_MAX } from '../domain/session';
import { SessionNameInput } from './SessionNameInput';

function setup(value = 'demo') {
  const onCommit = vi.fn();
  const onCancel = vi.fn();
  render(<SessionNameInput value={value} onCommit={onCommit} onCancel={onCancel} />);
  const input = screen.getByRole<HTMLInputElement>('textbox', { name: '会话名称' });
  return { input, onCommit, onCancel };
}

describe('SessionNameInput', () => {
  it('selects the current name and commits a trimmed new one on Enter', async () => {
    const user = userEvent.setup();
    const { input, onCommit, onCancel } = setup();

    expect(input).toHaveFocus();
    expect(input).toHaveValue('demo');
    expect(input).toHaveProperty('selectionStart', 0);
    expect(input).toHaveProperty('selectionEnd', 4);

    await user.clear(input);
    await user.type(input, '  登录排查  {Enter}');

    expect(onCommit).toHaveBeenCalledWith('登录排查');
    expect(onCancel).not.toHaveBeenCalled();
  });

  it('saves when focus leaves', async () => {
    const user = userEvent.setup();
    const { input, onCommit, onCancel } = setup();

    await user.clear(input);
    await user.type(input, '登录排查');
    await user.tab();

    expect(onCommit).toHaveBeenCalledWith('登录排查');
    expect(onCancel).not.toHaveBeenCalled();
  });

  it('asks for nothing when focus leaves without a real change', () => {
    const unchanged = setup('demo');
    fireEvent.blur(unchanged.input);
    expect(unchanged.onCommit).not.toHaveBeenCalled();
    expect(unchanged.onCancel).toHaveBeenCalledTimes(1);
  });

  it('treats a surrounding whitespace change as no change', () => {
    const { input, onCommit, onCancel } = setup('demo');
    fireEvent.change(input, { target: { value: '  demo  ' } });
    fireEvent.blur(input);
    expect(onCommit).not.toHaveBeenCalled();
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it('cancels with Escape without saving', async () => {
    const user = userEvent.setup();
    const { input, onCommit, onCancel } = setup();

    await user.clear(input);
    await user.type(input, '临时{Escape}');

    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onCommit).not.toHaveBeenCalled();
  });

  it('keeps IME composition keys out of editing and ignores submits during it', () => {
    const { input, onCommit, onCancel } = setup();
    const form = input.closest('form');
    if (form === null) throw new Error('missing form');

    fireEvent.compositionStart(input);
    fireEvent.change(input, { target: { value: '登录排查' } });
    fireEvent.keyDown(input, { key: 'Escape', isComposing: true });
    fireEvent.keyDown(input, { key: 'Escape' });
    fireEvent.submit(form);
    expect(onCommit).not.toHaveBeenCalled();
    expect(onCancel).not.toHaveBeenCalled();

    fireEvent.compositionEnd(input);
    fireEvent.submit(form);
    expect(onCommit).toHaveBeenCalledWith('登录排查');
    expect(onCancel).not.toHaveBeenCalled();
  });

  it('caps the draft at the limit in code points, without splitting emoji', () => {
    const { input } = setup();

    fireEvent.change(input, { target: { value: '😀'.repeat(SESSION_NAME_MAX + 10) } });

    expect(input).toHaveValue('😀'.repeat(SESSION_NAME_MAX));
    expect(Array.from(input.value)).toHaveLength(SESSION_NAME_MAX);
  });
});
