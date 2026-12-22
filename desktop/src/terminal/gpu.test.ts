import type { Terminal } from '@xterm/xterm';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { GpuRenderer } from './gpu';

// The real addon needs a WebGL2 context, which jsdom cannot give; what matters here is how
// GpuRenderer reacts when xterm's renderer starts, refuses, or loses its context.
const webgl = vi.hoisted(() => {
  class FakeWebglAddon {
    static instances: FakeWebglAddon[] = [];
    static refuseToBuild = false;
    disposed = false;
    private readonly lossListeners: (() => void)[] = [];

    constructor() {
      if (FakeWebglAddon.refuseToBuild) {
        throw new Error('Webgl2 is only supported on Safari 16 and above');
      }
      FakeWebglAddon.instances.push(this);
    }

    readonly onContextLoss = (listener: () => void) => {
      this.lossListeners.push(listener);
      return { dispose: () => undefined };
    };

    loseContext(): void {
      this.lossListeners.forEach((listener) => {
        listener();
      });
    }

    dispose(): void {
      this.disposed = true;
    }
  }
  return { FakeWebglAddon };
});

vi.mock('@xterm/addon-webgl', () => ({ WebglAddon: webgl.FakeWebglAddon }));

const { FakeWebglAddon } = webgl;

/** A terminal that accepts addons, or throws the way xterm does when WebGL2 is missing. */
function terminal(options: { refuses?: boolean } = {}): { terminal: Terminal; loaded: unknown[] } {
  const loaded: unknown[] = [];
  const stub = {
    loadAddon: (addon: unknown) => {
      loaded.push(addon);
      if (options.refuses) throw new Error('WebGL2 not supported null');
    },
  };
  return { terminal: stub as unknown as Terminal, loaded };
}

beforeEach(() => {
  FakeWebglAddon.instances = [];
  FakeWebglAddon.refuseToBuild = false;
});

describe('GpuRenderer', () => {
  it('hands the terminal to the GPU once, however often it is asked', () => {
    const { terminal: stub, loaded } = terminal();
    const gpu = new GpuRenderer(stub);

    expect(gpu.running).toBe(false);
    expect(gpu.start()).toBe(true);
    expect(gpu.start()).toBe(true);

    expect(gpu.running).toBe(true);
    expect(loaded).toEqual([FakeWebglAddon.instances[0]]);
  });

  it('leaves the DOM renderer in charge when the addon cannot even be built', () => {
    FakeWebglAddon.refuseToBuild = true;
    const { terminal: stub, loaded } = terminal();
    const gpu = new GpuRenderer(stub);

    expect(gpu.start()).toBe(false);

    expect(gpu.running).toBe(false);
    expect(loaded).toEqual([]);
  });

  it('drops the half-registered addon when xterm cannot start it', () => {
    const { terminal: stub } = terminal({ refuses: true });
    const gpu = new GpuRenderer(stub);

    expect(gpu.start()).toBe(false);

    expect(gpu.running).toBe(false);
    expect(FakeWebglAddon.instances[0]?.disposed).toBe(true);
  });

  it('gives the terminal back to the DOM renderer, and can take it again', () => {
    const { terminal: stub } = terminal();
    const gpu = new GpuRenderer(stub);
    gpu.start();

    gpu.stop();
    gpu.stop();

    expect(gpu.running).toBe(false);
    expect(FakeWebglAddon.instances[0]?.disposed).toBe(true);
    expect(gpu.start()).toBe(true);
    expect(FakeWebglAddon.instances).toHaveLength(2);
  });

  it('falls back to the DOM renderer when the driver takes the context for good', () => {
    const { terminal: stub } = terminal();
    const gpu = new GpuRenderer(stub);
    gpu.start();

    FakeWebglAddon.instances[0]?.loseContext();

    expect(gpu.running).toBe(false);
    expect(FakeWebglAddon.instances[0]?.disposed).toBe(true);
    expect(gpu.start()).toBe(true);
  });

  it('ignores a context loss reported by an addon it has already let go of', () => {
    const { terminal: stub } = terminal();
    const gpu = new GpuRenderer(stub);
    gpu.start();
    gpu.stop();
    gpu.start();

    FakeWebglAddon.instances[0]?.loseContext();

    expect(gpu.running).toBe(true);
    expect(FakeWebglAddon.instances[1]?.disposed).toBe(false);
  });
});
