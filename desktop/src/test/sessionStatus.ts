import type { Session, SessionContext, SessionState, SessionStatus } from '../domain/types';

/** What the core reports of a running auto-rotating session signed in as `account`. */
export const statusOn = (account: string): SessionStatus => ({
  mode: 'auto',
  model: '',
  account,
  state: 'running',
  conversation_id: 'c1',
  message: '',
  updated_at: 0,
});

interface Holding {
  context?: Partial<SessionContext>;
  state?: SessionState;
  /** Also the session's id. */
  title?: string;
}

/** A session whose conversation holds `used` tokens of the 512 000 agy compacts it at. */
export const sessionHolding = (
  used: number,
  { context = {}, state = 'running', title = 'demo' }: Holding = {},
): Session => ({
  id: title,
  title,
  cwd: '/Users/me/demo',
  account: 'auto:Pro',
  model: '',
  status: {
    ...statusOn('a@x.com'),
    state,
    activity: 'idle',
    context: { used, compacts_at: 512_000, window: 1_048_576, ...context },
  },
});
