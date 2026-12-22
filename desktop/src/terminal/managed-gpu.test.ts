import { afterEach, describe, expect, it, vi } from 'vitest';
import { disposeTerminal, ManagedTerminal, registerTerminal, setAllTerminalsGpu } from './managed';
import type { TerminalOptions } from './managed';

// Which renderer draws is xterm's business (gpu.test.ts covers the real addon's failure); what
// matters here is when ManagedTerminal asks for the GPU and when it lets it go.
const gpu = vi.hoisted(() => {
  class FakeGpuRenderer {
    static last: FakeGpuRenderer | undefined;
    static available = true;
    running = false;
    starts = 0;
    stops = 0;

    constructor() {
      FakeGpuRenderer.last = this;
    }

    start(): boolean {
      this.starts += 1;
      this.running = FakeGpuRenderer.available;
      return this.running;
    }

    stop(): void {
      this.stops += 1;
      this.running = false;
    }
  }
  return { FakeGpuRenderer };
});

vi.mock('./gpu', () => ({ GpuRenderer: gpu.FakeGpuRenderer }));

function create(options: TerminalOptions = {}) {
  const managed = new ManagedTerminal(
    { cols: 80, rows: 24 },
    { send: vi.fn(), resize: vi.fn(), openLink: vi.fn() },
    options,
  );
  const renderer = gpu.FakeGpuRenderer.last;
  if (!renderer) throw new Error('the terminal made no GPU renderer');
  return { managed, renderer };
}

const newHost = () => document.body.appendChild(document.createElement('div'));

afterEach(() => {
  gpu.FakeGpuRenderer.available = true;
  document.body.replaceChildren();
});

describe('a terminal and the GPU', () => {
  it('is drawn by the GPU while it is on screen', () => {
    const { managed, renderer } = create();
    managed.attach(newHost());
    expect(renderer.starts).toBe(0);

    managed.setVisible(true);
    managed.setVisible(true);

    expect(renderer.running).toBe(true);
    expect(renderer.starts).toBe(1);
  });

  it('gives the GPU back as soon as it leaves the screen', () => {
    const { managed, renderer } = create();
    managed.attach(newHost());
    managed.setVisible(true);

    managed.setVisible(false);
    managed.setVisible(false);

    expect(renderer.running).toBe(false);
    expect(renderer.stops).toBe(1);
  });

  it('waits for a screen of its own before it asks for the GPU', () => {
    const { managed, renderer } = create();

    managed.setVisible(true);
    expect(renderer.starts).toBe(0);

    managed.attach(newHost());
    expect(renderer.starts).toBe(1);
  });

  it('stays on the DOM renderer while the GPU is not allowed', () => {
    const { managed, renderer } = create({ gpu: false });
    managed.attach(newHost());

    managed.setVisible(true);
    expect(renderer.starts).toBe(0);

    managed.setGpu(true);
    expect(renderer.running).toBe(true);

    managed.setGpu(false);
    expect(renderer.running).toBe(false);
    expect(renderer.stops).toBe(1);
  });

  it('fits again only when the renderer changed, since each measures a cell its own way', () => {
    const { managed } = create();
    managed.attach(newHost());
    const fit = vi.spyOn(managed, 'fit');

    managed.setVisible(true);
    expect(fit).toHaveBeenCalledTimes(1);

    managed.setVisible(true);
    expect(fit).toHaveBeenCalledTimes(1);

    managed.setVisible(false);
    expect(fit).toHaveBeenCalledTimes(2);
  });

  it('keeps working when the GPU cannot start', () => {
    gpu.FakeGpuRenderer.available = false;
    const { managed, renderer } = create();
    managed.attach(newHost());

    expect(() => {
      managed.setVisible(true);
    }).not.toThrow();

    expect(renderer.running).toBe(false);
    expect(() => {
      managed.write(new TextEncoder().encode('still shown'));
    }).not.toThrow();
  });

  it('leaves the GPU alone once it is disposed of', () => {
    const { managed, renderer } = create();
    managed.attach(newHost());
    managed.dispose();

    managed.setVisible(true);
    managed.setGpu(true);

    expect(renderer.starts).toBe(0);
  });

  it('follows the choice made for all terminals at once', () => {
    const first = create();
    const second = create();
    for (const { managed } of [first, second]) {
      managed.attach(newHost());
      managed.setVisible(true);
    }
    registerTerminal('first', first.managed);
    registerTerminal('second', second.managed);

    setAllTerminalsGpu(false);
    expect([first.renderer.running, second.renderer.running]).toEqual([false, false]);

    setAllTerminalsGpu(true);
    expect([first.renderer.running, second.renderer.running]).toEqual([true, true]);

    disposeTerminal('first');
    disposeTerminal('second');
  });
});
