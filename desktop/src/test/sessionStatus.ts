import type { SessionStatus } from '../domain/types';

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
