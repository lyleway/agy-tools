import { describe, expect, it } from 'vitest';
import { autoGroup, autoTarget, groupNames, membersOf } from './rotation';
import type { Account } from './types';

function account(email: string, rotation_group: string | null): Account {
  return { email, auth_method: 'consumer', has_login: true, rotation_group, quota: { state: 'unknown' } };
}

describe('autoTarget and autoGroup', () => {
  it('write and read back whatever name the group has', () => {
    for (const name of ['Pro', 'Pro 组', '-个人 组', 'a:b', 'auto:x']) {
      expect(autoGroup(autoTarget(name))).toBe(name);
    }
  });

  it('read an account as no group, whatever its e-mail looks like', () => {
    expect(autoGroup('alice@gmail.com')).toBeNull();
    expect(autoGroup('auto')).toBeNull();
    expect(autoGroup('')).toBeNull();
  });

  it('tell a group named like an account from the account itself', () => {
    expect(autoTarget('bob@gmail.com')).not.toBe('bob@gmail.com');
    expect(autoGroup('auto:bob@gmail.com')).toBe('bob@gmail.com');
  });
});

describe('groupNames and membersOf', () => {
  const accounts = [
    account('a', 'Pro'),
    account('b', null),
    account('c', 'Free'),
    account('d', 'Pro'),
  ];

  it('list each group in use once, in the order its first account is listed', () => {
    expect(groupNames(accounts)).toEqual(['Pro', 'Free']);
    expect(groupNames([account('x', null)])).toEqual([]);
    expect(groupNames([])).toEqual([]);
  });

  it('give the accounts of a group in list order, and nobody for a group not in use', () => {
    expect(membersOf(accounts, 'Pro').map((item) => item.email)).toEqual(['a', 'd']);
    expect(membersOf(accounts, 'Free').map((item) => item.email)).toEqual(['c']);
    expect(membersOf(accounts, 'Nobody')).toEqual([]);
  });
});
