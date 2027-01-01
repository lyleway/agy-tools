/**
 * [INPUT]
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/terminal::CompactionMode (POS: 终端命令与设置语义)
 * - state/terminal::useTerminal (POS: 终端设置)
 * [OUTPUT]
 * - CompactionSection: 上下文压缩设置区
 * [POS] 上下文压缩设置区。在终端设置里对比并选择会话的自动压缩阈值：70%（推荐）或跟随 agy 默认；
 *       说明两档在保留原文与额度上的取舍、为什么不到 80%/90%（agy 约 77 万以上压缩会缓存失效），
 *       以及新会话立即生效、运行中的会话在 agy 下一次启动（比如换号）时生效。
 */

import type { CompactionMode } from '../../domain/terminal';
import { useTerminal } from '../../state/terminal';
import { Icon } from '../ui/Icon';

interface Choice {
  mode: CompactionMode;
  name: string;
  badge?: string;
  figure: string;
  figureValue: string;
  desc: readonly [string, string];
}

const CHOICES: readonly Choice[] = [
  {
    mode: 'recommended',
    name: '70%',
    badge: '推荐',
    figure: '1M 模型约 ',
    figureValue: '73.4 万',
    desc: ['保留更多原文，长任务更少忘事。', '少重复读；缓存命中约按 5% 计费。'],
  },
  {
    mode: 'default',
    name: '跟随 agy 默认',
    figure: '1M 模型约 ',
    figureValue: '51.2 万',
    desc: ['更早腾出空间，额度更省。', '但更容易忘记前面的细节。'],
  },
];

export function CompactionSection({ compaction }: { compaction: CompactionMode }) {
  const working = useTerminal((state) => state.working);
  const setCompaction = useTerminal((state) => state.setCompaction);
  return (
    <section className="setting">
      <h3 className="setting__title">上下文压缩</h3>
      <p className="setting__text">
        对话变长时，agy 会把早期内容总结成摘要。阈值越高，保留的原文越多：
      </p>
      <div
        className="compaction-choices"
        role="radiogroup"
        aria-label="上下文自动压缩阈值"
      >
        {CHOICES.map((choice) => {
          const selected = compaction === choice.mode;
          return (
            <label
              key={choice.mode}
              className={`compaction-choice${selected ? ' is-selected' : ''}`}
            >
              <input
                type="radio"
                name="compaction-mode"
                value={choice.mode}
                checked={selected}
                disabled={working !== null}
                onChange={() => {
                  if (!selected) void setCompaction(choice.mode);
                }}
              />
              <span className="compaction-choice__body">
                <span className="compaction-choice__head">
                  <span className="compaction-choice__name">{choice.name}</span>
                  {choice.badge && <span className="compaction-choice__badge">{choice.badge}</span>}
                </span>
                <span className="compaction-choice__figure">
                  {choice.figure}
                  <strong>{choice.figureValue}</strong>
                </span>
                <span className="compaction-choice__desc">
                  {choice.desc.map((line) => (
                    <span key={line}>{line}</span>
                  ))}
                </span>
              </span>
            </label>
          );
        })}
      </div>
      <div className="compaction-note" role="note">
        <span className="compaction-note__icon" aria-hidden="true">
          <Icon name="alert" size={14} />
        </span>
        <p>
          <strong>为什么没有 80% / 90%？</strong>
          agy 在约 77 万以上压缩时会缓存失效、整段按原价重算（agy 已知问题，尚未修复）；70% 约 73.4 万，刚好避开。
        </p>
      </div>
      <p className="field__hint">
        新会话立即生效；运行中的会话在 agy 下次启动时生效，无需重启 Agy 管家。
      </p>
    </section>
  );
}
