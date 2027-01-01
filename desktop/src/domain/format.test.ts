import { describe, expect, it } from 'vitest';
import {
  ageLabel,
  compactDuration,
  compactResetLabel,
  duration,
  folderName,
  fullTimeLabel,
  localPart,
  parseReset,
  refreshingLabel,
  resetLabel,
  resetPassed,
  tildePath,
} from './format';

const NOW = Date.parse('2026-11-18T00:00:00Z');
const MIN = 60_000;
const HOUR = 60 * MIN;

describe('exact local times', () => {
  it('shows a date and minute for tooltips', () => {
    expect(fullTimeLabel(new Date(2026, 11, 31, 16, 40, 5).getTime())).toBe('2026-12-31 16:40');
    expect(fullTimeLabel(new Date(2027, 0, 2, 3, 4, 5).getTime())).toBe('2027-01-02 03:04');
  });
});

describe('reset times', () => {
  it('reads ISO times and zone-less times (Beijing)', () => {
    expect(parseReset('2026-11-18T07:12:49Z')).toBe(Date.parse('2026-11-18T07:12:49Z'));
    expect(parseReset('2026-11-18 15:12')).toBe(Date.parse('2026-11-18T07:12:00Z'));
    expect(parseReset('')).toBeNull();
    expect(parseReset('soon')).toBeNull();
  });

  it('says how long until the reset', () => {
    expect(resetLabel('2026-11-18T02:15:00Z', NOW)).toBe('2 小时 15 分钟后重置');
    expect(resetLabel('2026-11-18T00:20:00Z', NOW)).toBe('20 分钟后重置');
    expect(resetLabel('2026-11-17T23:00:00Z', NOW)).toBe('已重置');
    expect(resetLabel('garbage', NOW)).toBe('');
  });

  it('has a short form for narrow columns', () => {
    expect(compactResetLabel('2026-11-18T02:15:00Z', NOW)).toBe('2时15分后');
    expect(compactResetLabel('2026-11-18T00:20:00Z', NOW)).toBe('20分后');
    expect(compactResetLabel('2026-11-17T23:00:00Z', NOW)).toBe('已重置');
    expect(compactResetLabel('garbage', NOW)).toBe('');
  });

  it('knows whether a reset has passed', () => {
    expect(resetPassed('2026-11-17T23:59:00Z', NOW)).toBe(true);
    expect(resetPassed('2026-11-18T00:01:00Z', NOW)).toBe(false);
    expect(resetPassed('garbage', NOW)).toBe(false);
  });
});

describe('duration', () => {
  it('uses the two largest sensible units', () => {
    expect(duration(3 * 24 * HOUR + 4 * HOUR + 5 * MIN)).toBe('3 天 4 小时');
    expect(duration(2 * 24 * HOUR)).toBe('2 天');
    expect(duration(5 * HOUR)).toBe('5 小时');
    expect(duration(90 * MIN)).toBe('1 小时 30 分钟');
    expect(duration(10 * 1000)).toBe('1 分钟');
  });

  it('has a compact form with the same units', () => {
    expect(compactDuration(3 * 24 * HOUR + 4 * HOUR + 5 * MIN)).toBe('3天4时');
    expect(compactDuration(2 * 24 * HOUR)).toBe('2天');
    expect(compactDuration(5 * HOUR)).toBe('5时');
    expect(compactDuration(90 * MIN)).toBe('1时30分');
    expect(compactDuration(10 * 1000)).toBe('1分');
  });
});

describe('ageLabel', () => {
  it('rounds down to the coarsest unit', () => {
    expect(ageLabel(30)).toBe('刚刚');
    expect(ageLabel(5 * 60 + 20)).toBe('5 分钟前');
    expect(ageLabel(3 * 3600 + 100)).toBe('3 小时前');
    expect(ageLabel(2 * 86400)).toBe('2 天前');
  });
});

describe('paths and names', () => {
  it('names a folder by its last segment', () => {
    expect(folderName('/Users/me/projects/blog/')).toBe('blog');
    expect(folderName('/')).toBe('/');
  });

  it('abbreviates the home directory only on a whole segment', () => {
    expect(tildePath('/Users/me/work', '/Users/me')).toBe('~/work');
    expect(tildePath('/Users/me', '/Users/me')).toBe('~');
    expect(tildePath('/Users/mex/work', '/Users/me')).toBe('/Users/mex/work');
    expect(tildePath('/tmp/a', '/')).toBe('/tmp/a');
  });

  it('shows the part of an e-mail before the @', () => {
    expect(localPart('alice@gmail.com')).toBe('alice');
    expect(localPart('plain')).toBe('plain');
  });

  it('says which account is being refreshed by that name', () => {
    expect(refreshingLabel('alice@gmail.com')).toBe('正在刷新 alice…');
  });
});
