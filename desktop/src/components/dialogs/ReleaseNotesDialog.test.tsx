import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DialogHost } from '../DialogHost';
import { useUi } from '../../state/ui';
import { installBridge, resetApp } from '../../test/harness';

vi.mock('../../terminal/managed', () => import('../../test/fakeTerminal'));

const UPDATE = {
  version: '1.0.4',
  url: 'https://github.com/lyleway/agy-tools/releases/tag/v1.0.4',
  notes: [
    '### 本次更新',
    '- **额度来自官方 `agy`**，自动轮换更稳',
    '- 修复 `PATH` 的查找',
    '<script>alert(1)</script> [详情](https://example.com/evil)',
  ].join('\r\n'),
};

function openNotes() {
  useUi.getState().open({ kind: 'release-notes', update: UPDATE });
  render(<DialogHost />);
  return screen.getByRole('dialog', { name: 'v1.0.4 更新内容' });
}

describe('ReleaseNotesDialog', () => {
  beforeEach(() => {
    resetApp();
  });

  afterEach(() => {
    cleanup();
  });

  it('shows the notes under the version with their headings, list items, bold text and code', () => {
    installBridge();
    const dialog = openNotes();

    expect(within(dialog).getByRole('heading', { level: 3, name: '本次更新' })).toBeInTheDocument();
    expect(within(dialog).getAllByRole('listitem')).toHaveLength(2);
    expect(dialog.querySelector('strong')).toHaveTextContent('额度来自官方 agy');
    expect(dialog.querySelector('strong code')).toHaveTextContent('agy');
    expect(within(dialog).getByText('PATH', { selector: 'code' })).toBeInTheDocument();
  });

  it('never turns the notes into markup or links', () => {
    installBridge();
    const dialog = openNotes();

    expect(within(dialog).getByText(/<script>alert\(1\)<\/script>/)).toBeInTheDocument();
    expect(dialog.querySelector('script')).toBeNull();
    expect(dialog.querySelector('a')).toBeNull();
  });

  it('opens the release page from the footer and closes with 完成', () => {
    const bridge = installBridge();
    const openUrl = vi.spyOn(bridge, 'openUrl');
    const dialog = openNotes();

    fireEvent.click(within(dialog).getByRole('button', { name: '在 GitHub 查看' }));
    expect(openUrl).toHaveBeenCalledWith(UPDATE.url);
    expect(dialog).toBeInTheDocument();

    fireEvent.click(within(dialog).getByRole('button', { name: '完成' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
});
