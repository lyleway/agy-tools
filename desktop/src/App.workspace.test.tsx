import { fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, onTestFinished } from 'vitest';
import { App } from './App';
import { installBridge, resetApp } from './test/harness';

beforeEach(() => {
  resetApp();
});

function launch() {
  installBridge();
  render(<App />);
  return userEvent.setup();
}

function useWindowWidth(width: number): void {
  const original = window.innerWidth;
  Object.defineProperty(window, 'innerWidth', {
    configurable: true,
    writable: true,
    value: width,
  });
  onTestFinished(() => {
    Object.defineProperty(window, 'innerWidth', {
      configurable: true,
      writable: true,
      value: original,
    });
  });
}

describe('the three-column workspace', () => {
  it('opens the session column on the left and the quota column on the right', async () => {
    launch();
    await screen.findByRole('heading', { name: '开始一个新会话' });

    const sessions = screen.getByRole('complementary', { name: '会话' });
    const quota = screen.getByRole('complementary', { name: '额度' });
    expect(within(sessions).getByRole('button', { name: /新建会话/ })).toBeInTheDocument();
    expect(within(quota).getByRole('button', { name: /^alice.*78%/ })).toBeInTheDocument();
    expect(screen.getByRole('main')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '收起会话栏' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '收起额度栏' })).toBeInTheDocument();
    expect(screen.getByRole('separator', { name: '调整会话栏宽度' })).toBeInTheDocument();
    expect(screen.getByRole('separator', { name: '调整额度栏宽度' })).toBeInTheDocument();
  });

  it('hides and reopens each side column independently and remembers it', async () => {
    const user = launch();
    await screen.findByRole('heading', { name: '开始一个新会话' });

    await user.click(screen.getByRole('button', { name: '收起额度栏' }));
    expect(screen.getByRole('button', { name: '展开额度栏' })).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('button', { name: /^alice.*78%/ })).not.toBeInTheDocument();
    expect(
      within(screen.getByRole('complementary', { name: '会话' })).getByRole('button', {
        name: /新建会话/,
      }),
    ).toBeInTheDocument();
    expect(localStorage.getItem('agy.quotaCollapsed')).toBe('true');

    await user.click(screen.getByRole('button', { name: '收起会话栏' }));
    const sessionRail = screen.getByRole('complementary', { name: '会话' });
    expect(screen.getByRole('button', { name: '展开会话栏' })).toHaveAttribute('aria-expanded', 'false');
    expect(within(sessionRail).queryByRole('button', { name: /新建会话/ })).not.toBeInTheDocument();
    expect(screen.queryAllByRole('separator')).toHaveLength(0);
    expect(localStorage.getItem('agy.sidebarCollapsed')).toBe('true');

    await user.click(screen.getByRole('button', { name: '展开会话栏' }));
    expect(screen.getByRole('button', { name: '收起会话栏' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '展开额度栏' })).toBeInTheDocument();
    expect(localStorage.getItem('agy.sidebarCollapsed')).toBe('false');
    expect(localStorage.getItem('agy.quotaCollapsed')).toBe('true');

    await user.click(screen.getByRole('button', { name: '展开额度栏' }));
    expect(await screen.findByRole('button', { name: /^alice.*78%/ })).toBeInTheDocument();
    expect(localStorage.getItem('agy.quotaCollapsed')).toBe('false');
  });

  it('resizes each side column by dragging its separator and saves the final width', async () => {
    useWindowWidth(1240);
    launch();
    await screen.findByRole('heading', { name: '开始一个新会话' });

    const sessionsSeparator = screen.getByRole('separator', { name: '调整会话栏宽度' });
    fireEvent.mouseDown(sessionsSeparator, { clientX: 260 });
    fireEvent.mouseMove(window, { clientX: 310 });
    fireEvent.mouseUp(window);
    expect(JSON.parse(localStorage.getItem('agy.sidebarWidth') ?? 'null')).toBe(310);

    const quotaSeparator = screen.getByRole('separator', { name: '调整额度栏宽度' });
    fireEvent.mouseDown(quotaSeparator, { clientX: 930 });
    fireEvent.mouseMove(window, { clientX: 900 });
    fireEvent.mouseUp(window);
    expect(JSON.parse(localStorage.getItem('agy.quotaWidth') ?? 'null')).toBe(310);
  });

  it('stops a side column at the workbench minimum while dragging wider', async () => {
    useWindowWidth(1240);
    launch();
    await screen.findByRole('heading', { name: '开始一个新会话' });

    const sessionsSeparator = screen.getByRole('separator', { name: '调整会话栏宽度' });
    fireEvent.mouseDown(sessionsSeparator, { clientX: 260 });
    fireEvent.mouseMove(window, { clientX: 700 });
    fireEvent.mouseUp(window);

    expect(JSON.parse(localStorage.getItem('agy.sidebarWidth') ?? 'null')).toBe(420);
  });
});
