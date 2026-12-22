import { describe, expect, it } from 'vitest';
import { allLinked, blockedCommands, setupOf } from './terminal';
import type { LinkState, TerminalStatus } from './terminal';

function terminal(
  agy: 'wrapped' | 'plain' | 'custom' | 'custom-auto',
  auto: LinkState,
  core: LinkState = auto,
): TerminalStatus {
  return {
    supported: true,
    commands: { 'agy-auto': auto, 'agy-core': core },
    agy,
    shell: 'zsh',
    rc_file: '/Users/me/.zshrc',
    command_dir: '/Users/me/.local/bin',
    on_path: true,
  };
}

describe('how the terminal commands are read as a whole', () => {
  it('is on when agy runs agy-auto and both commands are linked', () => {
    expect(setupOf(terminal('wrapped', 'linked'))).toBe('on');
  });

  it('is off only when nothing of it is there', () => {
    expect(setupOf(terminal('plain', 'missing'))).toBe('off');
  });

  it.each([
    ['a link that points elsewhere', terminal('wrapped', 'linked', 'stale')],
    ['a link that is gone', terminal('wrapped', 'missing')],
    ['a command that something else occupies', terminal('wrapped', 'linked', 'blocked')],
    ['links without the function that uses them', terminal('plain', 'linked')],
    ['a leftover link only', terminal('plain', 'missing', 'stale')],
  ])('is only partly set up with %s', (_what, status) => {
    expect(setupOf(status)).toBe('partial');
  });

  it('keeps the user’s own agy command in view whatever the links are', () => {
    expect(setupOf(terminal('custom', 'missing'))).toBe('custom');
    expect(setupOf(terminal('custom', 'linked'))).toBe('custom');
  });

  it('knows an own agy command that already runs agy-auto as its own state', () => {
    expect(setupOf(terminal('custom-auto', 'missing'))).toBe('custom-auto');
    expect(setupOf(terminal('custom-auto', 'linked'))).toBe('custom-auto');
  });

  it('is unsupported where the core says so', () => {
    expect(setupOf({ supported: false })).toBe('unsupported');
  });
});

describe('the commands themselves', () => {
  it('are all linked only when every one is', () => {
    const status = terminal('wrapped', 'linked', 'stale');
    if (!status.supported) throw new Error('expected a supported terminal');

    expect(allLinked(status)).toBe(false);
    expect(allLinked({ ...status, commands: { 'agy-auto': 'linked' } })).toBe(true);
  });

  it('are named as blocked only where something else sits in the way', () => {
    const status = terminal('plain', 'missing', 'blocked');
    if (!status.supported) throw new Error('expected a supported terminal');

    expect(blockedCommands(status)).toEqual(['agy-core']);
  });
});
