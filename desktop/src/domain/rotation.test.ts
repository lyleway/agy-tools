import { describe, expect, it } from 'vitest';
import {
  autoGroup,
  autoTarget,
  groupNames,
  membersOf,
  normalizeStoredTarget,
  switchableGroups,
  withAppAutoGroup,
} from './rotation';
import type { Account, AccountsSnapshot } from './types';

function account(email: string, rotation_group: string | null): Account {
  return {
    email,
    auth_method: 'consumer',
    has_login: true,
    rotation_group,
    weight: 50,
    alias: '',
    quota: { state: 'unknown' },
  };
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

describe('normalizeStoredTarget', () => {
  it('reads the bare auto older versions stored as rotating in the group their pool became', () => {
    expect(normalizeStoredTarget('auto')).toBe('auto:默认');
    expect(autoGroup(normalizeStoredTarget('auto'))).toBe('默认');
  });

  it('leaves every other target as it was', () => {
    for (const target of ['alice@gmail.com', 'auto:Pro', 'auto:默认', 'auto:auto', 'Auto', '']) {
      expect(normalizeStoredTarget(target)).toBe(target);
    }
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

describe('switchableGroups', () => {
  it('keeps the groups with at least two accounts, in the order groupNames lists them', () => {
    const accounts = [
      account('a', 'Pro'),
      account('b', 'Solo'),
      account('c', 'Free'),
      account('d', 'Pro'),
      account('e', null),
      account('f', 'Free'),
    ];

    expect(switchableGroups(accounts)).toEqual(['Pro', 'Free']);
  });

  it('is empty when no group has company', () => {
    expect(switchableGroups([account('a', 'Solo'), account('b', null)])).toEqual([]);
    expect(switchableGroups([])).toEqual([]);
  });
});

describe('withAppAutoGroup', () => {
  const snapshot: AccountsSnapshot = { slot_email: null, accounts: [], app_email: 'a@gmail.com' };

  it('sets the group, and clears it by leaving the field out', () => {
    const chosen = withAppAutoGroup(snapshot, 'Pro');
    expect(chosen.app_auto_group).toBe('Pro');
    expect(chosen.app_email).toBe('a@gmail.com');

    const cleared = withAppAutoGroup(chosen, null);
    expect('app_auto_group' in cleared).toBe(false);
    expect(cleared.app_email).toBe('a@gmail.com');
  });

  it('leaves the snapshot it was given as it was', () => {
    withAppAutoGroup(snapshot, 'Pro');

    expect('app_auto_group' in snapshot).toBe(false);
  });
});
