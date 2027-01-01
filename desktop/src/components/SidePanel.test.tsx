import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { SidePanel } from './SidePanel';

function setup(
  side: 'left' | 'right' = 'left',
  options: { collapsed?: boolean; activity?: boolean } = {},
) {
  const onToggle = vi.fn();
  const onResize = vi.fn();
  const onResizeEnd = vi.fn();
  const onDraggingChange = vi.fn();
  const title = side === 'left' ? '会话' : '额度';
  render(
    <SidePanel
      side={side}
      title={title}
      width={280}
      minWidth={240}
      maxWidth={440}
      collapsed={options.collapsed}
      activity={options.activity}
      onToggle={onToggle}
      onResize={onResize}
      onResizeEnd={onResizeEnd}
      onDraggingChange={onDraggingChange}
      tools={<button type="button">工具</button>}
    >
      <p>内容</p>
    </SidePanel>,
  );
  return { title, onToggle, onResize, onResizeEnd, onDraggingChange };
}

describe('SidePanel', () => {
  it('shows its title, tools, body, collapse control and resize separator', async () => {
    const { onToggle } = setup('left');

    expect(screen.getByRole('complementary', { name: '会话' })).toBeInTheDocument();
    expect(screen.getByText('内容')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '工具' })).toBeInTheDocument();
    const separator = screen.getByRole('separator', { name: '调整会话栏宽度' });
    expect(separator).toHaveAttribute('aria-valuemin', '240');
    expect(separator).toHaveAttribute('aria-valuemax', '440');
    expect(separator).toHaveAttribute('aria-valuenow', '280');
    const collapse = screen.getByRole('button', { name: '收起会话栏' });
    expect(collapse).toHaveAttribute('aria-expanded', 'true');

    await userEvent.setup().click(collapse);

    expect(onToggle).toHaveBeenCalledTimes(1);
  });

  it('collapses into a rail with an expand control, activity dot and no resize separator', async () => {
    const { onToggle } = setup('right', { collapsed: true, activity: true });

    expect(screen.getByRole('complementary', { name: '额度' })).toBeInTheDocument();
    expect(screen.queryByText('内容')).not.toBeInTheDocument();
    expect(screen.queryByRole('separator')).not.toBeInTheDocument();
    const expand = screen.getByRole('button', { name: '展开额度栏' });
    expect(expand).toHaveAttribute('aria-expanded', 'false');
    expect(expand).toHaveAttribute(
      'title',
      // The activity dot is announced only through the tooltip, never as a second label.
      '展开额度栏（后台正在更新）',
    );
    expect(expand.querySelector('.side-panel__activity')).not.toBeNull();

    await userEvent.setup().click(expand);

    expect(onToggle).toHaveBeenCalledTimes(1);
  });

  it('drags a left panel by pointer movement and saves the final width', () => {
    const { onResize, onResizeEnd, onDraggingChange } = setup('left');
    const separator = screen.getByRole('separator', { name: '调整会话栏宽度' });

    fireEvent.mouseDown(separator, { clientX: 300 });
    expect(onDraggingChange).toHaveBeenCalledWith(true);
    fireEvent.mouseMove(window, { clientX: 340 });
    expect(onResize).toHaveBeenLastCalledWith(320);
    fireEvent.mouseUp(window);
    expect(onDraggingChange).toHaveBeenLastCalledWith(false);
    expect(onResizeEnd).toHaveBeenCalledWith(320);
  });

  it('reverses the movement for a right panel, whose width grows as its edge moves left', () => {
    const { onResize, onResizeEnd } = setup('right');
    const separator = screen.getByRole('separator', { name: '调整额度栏宽度' });

    fireEvent.mouseDown(separator, { clientX: 300 });
    fireEvent.mouseMove(window, { clientX: 260 });
    fireEvent.mouseUp(window);

    expect(onResize).toHaveBeenLastCalledWith(320);
    expect(onResizeEnd).toHaveBeenCalledWith(320);
  });

  it('resizes with the arrow keys in the direction the separator moves', () => {
    const left = setup('left');
    const leftSeparator = screen.getByRole('separator', { name: '调整会话栏宽度' });
    fireEvent.keyDown(leftSeparator, { key: 'ArrowRight' });
    expect(left.onResize).toHaveBeenLastCalledWith(296);
    expect(left.onResizeEnd).toHaveBeenLastCalledWith(296);
    fireEvent.keyDown(leftSeparator, { key: 'ArrowLeft' });
    expect(left.onResize).toHaveBeenLastCalledWith(264);
    expect(left.onResizeEnd).toHaveBeenLastCalledWith(264);
    fireEvent.keyDown(leftSeparator, { key: 'Enter' });
    expect(left.onResize).toHaveBeenCalledTimes(2);

    const right = setup('right');
    const rightSeparator = screen.getAllByRole('separator', { name: '调整额度栏宽度' })[0];
    if (!rightSeparator) throw new Error('missing right separator');
    fireEvent.keyDown(rightSeparator, { key: 'ArrowLeft' });
    expect(right.onResize).toHaveBeenLastCalledWith(296);
    expect(right.onResizeEnd).toHaveBeenLastCalledWith(296);
    fireEvent.keyDown(rightSeparator, { key: 'ArrowRight' });
    expect(right.onResize).toHaveBeenLastCalledWith(264);
    expect(right.onResizeEnd).toHaveBeenLastCalledWith(264);
  });
});
