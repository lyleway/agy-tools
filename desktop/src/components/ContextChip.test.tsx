import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';
import { contextOf } from '../domain/context';
import type { SessionContext } from '../domain/types';
import { resetApp } from '../test/harness';
import { sessionHolding } from '../test/sessionStatus';
import { ContextChip } from './ContextChip';

function gaugeOf(used: number, context: Partial<SessionContext> = {}) {
  const gauge = contextOf(sessionHolding(used, { context }));
  if (gauge === null) throw new Error('no reading');
  return gauge;
}

function chipFor(used: number, context: Partial<SessionContext> = {}) {
  return render(<ContextChip gauge={gaugeOf(used, context)} />);
}

const OPEN = { name: /^上下文已用/ };

beforeEach(() => {
  resetApp();
});

describe('the context chip', () => {
  it('shows the share beside a ring, coloured by how full it is', () => {
    for (const [used, percent, tone] of [
      [14_337, 3, 'good'],
      [358_400, 70, 'warn'],
      [460_800, 90, 'low'],
      [558_000, 109, 'low'],
    ] as const) {
      const { unmount } = chipFor(used);
      const chip = screen.getByRole('button', OPEN);
      expect(chip).toHaveAccessibleName(`上下文已用 ${percent}%，查看详情`);
      expect(chip).toHaveTextContent(`${percent}%`);
      expect(chip).toHaveClass(`tone-${tone}`);
      unmount();
    }
  });

  it('opens a card of figures on a click and closes it on the next', async () => {
    const user = userEvent.setup();
    chipFor(14_337);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', OPEN));
    const card = screen.getByRole('dialog', { name: '上下文用量' });
    expect(screen.getByRole('button', OPEN)).toHaveAttribute('aria-expanded', 'true');
    expect(within(card).getByText('1.4万')).toBeInTheDocument();
    expect(within(card).getByText('/ 51.2万')).toBeInTheDocument();
    expect(within(card).getByText('占自动压缩线')).toBeInTheDocument();
    expect(within(card).getByText('3%')).toBeInTheDocument();
    expect(within(card).getByText('充裕')).toBeInTheDocument();
    expect(within(card).getByText('距自动压缩线')).toBeInTheDocument();
    expect(within(card).getByText('还差 49.8万')).toBeInTheDocument();
    expect(within(card).getByText('占模型窗口')).toBeInTheDocument();
    expect(within(card).getByText('1.4% · 共 104.9万')).toBeInTheDocument();
    expect(within(card).getByRole('progressbar')).toHaveAttribute('aria-valuenow', '3');

    await user.click(screen.getByRole('button', OPEN));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('says by how much the length is passed once it is, without holding the share to 100', async () => {
    chipFor(558_000);
    await userEvent.setup().click(screen.getByRole('button', OPEN));
    const card = screen.getByRole('dialog');
    expect(within(card).getByText('已超线')).toBeInTheDocument();
    expect(within(card).getByText('109%')).toBeInTheDocument();
    expect(within(card).getByText('已超自动压缩线')).toBeInTheDocument();
    expect(within(card).getByText('4.6万')).toBeInTheDocument();
    expect(within(card).getByText('+4.6万')).toBeInTheDocument();
    expect(within(card).getByRole('progressbar')).toHaveAttribute('aria-valuenow', '100');
    expect(card.querySelector<HTMLElement>('.context-card__fill')?.style.width).toBe('100%');
  });

  it('says it is at the length when too near it to tell the distance', async () => {
    chipFor(512_000 + 100);
    await userEvent.setup().click(screen.getByRole('button', OPEN));
    const card = screen.getByRole('dialog');
    expect(within(card).getByText('自动压缩线')).toBeInTheDocument();
    expect(within(card).getByText('已到')).toBeInTheDocument();
    expect(within(card).queryByText(/^\+/)).not.toBeInTheDocument();
  });

  it('leaves the model window out when agy does not give it', async () => {
    chipFor(14_337, { window: 0 });
    await userEvent.setup().click(screen.getByRole('button', OPEN));
    expect(screen.queryByText('占模型窗口')).not.toBeInTheDocument();
  });

  it('never uses a word the user would have to look up', async () => {
    chipFor(558_000);
    await userEvent.setup().click(screen.getByRole('button', OPEN));
    expect(screen.getByRole('dialog').textContent).not.toMatch(/token|缓存|cache/i);
  });
});

describe('closing the card', () => {
  it('closes on Escape, and on a press anywhere outside it', async () => {
    const user = userEvent.setup();
    render(
      <>
        <ContextChip gauge={gaugeOf(14_337)} />
        <p>elsewhere</p>
      </>,
    );
    for (const close of [
      () => user.keyboard('{Escape}'),
      () => user.click(screen.getByText('elsewhere')),
    ]) {
      await user.click(screen.getByRole('button', OPEN));
      expect(screen.getByRole('dialog')).toBeInTheDocument();
      await close();
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    }
  });

  it('stays open for a press inside it', async () => {
    const user = userEvent.setup();
    chipFor(14_337);
    await user.click(screen.getByRole('button', OPEN));
    await user.click(screen.getByText('距自动压缩线'));
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('closes when the window loses focus', async () => {
    const user = userEvent.setup();
    chipFor(14_337);
    await user.click(screen.getByRole('button', OPEN));
    window.dispatchEvent(new Event('blur'));
    expect(await screen.findByRole('button', { ...OPEN, expanded: false })).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
});
