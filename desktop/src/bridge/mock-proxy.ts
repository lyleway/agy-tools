/**
 * The network proxy of the simulated bridge: a setting kept the way the core keeps it, and the
 * proxy it leads to on the simulated machine.
 *
 * [INPUT]
 * - bridge/mock-types::Answer, MockControls, MockOptions (POS: 模拟桥类型)
 * - bridge/types::Bridge (POS: 后端桥接口)
 * - domain/proxy::maskProxyCredentials, parseProxyInput, ProxySetting, ProxySource, ProxyStatus
 *   (POS: 网络代理规则)
 * [OUTPUT]
 * - createMockProxy: 模拟代理设置的查看与修改
 * [POS] 模拟桥的代理部分。取舍与核心一致：终端环境里已有的代理优先，其次是手动填写的地址，自动识别
 *       找到本机运行的代理软件时用它；也会像核心那样报告需要告诉用户的提醒。
 */

import { maskProxyCredentials, parseProxyInput } from '../domain/proxy';
import type { ProxySetting, ProxySource, ProxyStatus } from '../domain/proxy';
import type { Answer, MockControls, MockOptions } from './mock-types';
import type { Bridge } from './types';

export type MockProxy = Pick<Bridge, 'proxyStatus' | 'proxySet' | 'proxyBypass'>;

const MISSING_ADDRESS = '请填写代理地址，例如 http://127.0.0.1:7890';
const HOST = /^[A-Za-z0-9*._:[\]-]{1,253}(?:\/\d{1,3})?$/;

function hostProblem(hosts: readonly string[]): string | null {
  const wrong = hosts.find((host) => !HOST.test(host));
  return wrong === undefined
    ? null
    : `直连名单里的“${wrong}”写法不对，请填写域名（如 .corp.com）、IP 或网段（如 10.0.0.0/8），多个用逗号隔开`;
}

/** Which proxy a process goes through under `setting`, and where that comes from. */
function resolve(
  setting: ProxySetting,
  options: MockOptions,
): { url: string; source: ProxySource } | null {
  if (options.proxyEnvironment) return { url: options.proxyEnvironment, source: 'environment' };
  if (setting.mode === 'manual' && setting.url !== '') return { url: setting.url, source: 'saved' };
  if (setting.mode === 'auto' && options.proxyFound) return { url: options.proxyFound, source: 'local' };
  return null;
}

function warningOf(setting: ProxySetting, options: MockOptions, found: boolean): string {
  if (setting.mode !== 'off' && options.proxyEnvironment) {
    return `环境变量已指定代理 ${maskProxyCredentials(options.proxyEnvironment)}，它会优先于这里的设置`;
  }
  if (setting.mode === 'manual' && setting.url === '') return '还没有填写代理地址';
  if (setting.mode === 'auto' && !found) {
    return '没有找到可用的代理，请确认代理软件已经开启，或改用手动设置';
  }
  return '';
}

export function createMockProxy(
  options: MockOptions,
  answer: Answer,
): { bridge: MockProxy; controls: Pick<MockControls, 'proxy'> } {
  let setting: ProxySetting = { mode: 'off', url: '', bypass: ['.local'], ...options.proxy };

  const status = (): ProxyStatus => {
    const reached = resolve(setting, options);
    const warning = warningOf(setting, options, reached !== null);
    return {
      mode: setting.mode,
      url: setting.url,
      bypass: [...setting.bypass],
      effective:
        reached === null
          ? null
          : { url: maskProxyCredentials(reached.url), source: reached.source, reachable: true },
      ...(warning === '' ? {} : { warning }),
    };
  };

  return {
    controls: { proxy: () => ({ ...setting, bypass: [...setting.bypass] }) },
    bridge: {
      proxyStatus: () => answer(status()),
      proxySet: (mode, url) => {
        if (mode !== 'manual') {
          setting = { ...setting, mode };
          return answer(status());
        }
        const parsed = parseProxyInput(url);
        if (!parsed.ok) return Promise.reject(new Error(parsed.error));
        if (parsed.value === '') return Promise.reject(new Error(MISSING_ADDRESS));
        setting = { ...setting, mode, url: parsed.value };
        return answer(status());
      },
      proxyBypass: (hosts) => {
        const problem = hostProblem(hosts);
        if (problem !== null) return Promise.reject(new Error(problem));
        setting = { ...setting, bypass: [...hosts] };
        return answer(status());
      },
    },
  };
}
