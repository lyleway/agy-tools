/**
 * [INPUT]
 * - domain/usage::UsageReport (POS: 用量报告的数据)
 * - domain/usageNotes::coverageNotes (POS: 用量报告的文案)
 * [OUTPUT]
 * - UsageNotes: 数字没有统计的部分与数据来源
 * [POS] 用量说明。把数字漏掉的东西逐条说出来（认不出的记录、没有价格的模型……），最后一句交代数据只来自
 *       本机、不看对话内容、不联网。
 */

import type { UsageReport } from '../../domain/usage';
import { coverageNotes } from '../../domain/usageNotes';

export function UsageNotes({ report }: { report: UsageReport }) {
  const notes = coverageNotes(report);
  return (
    <div className="usage-notes">
      {notes.length > 0 && (
        <ul>
          {notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      )}
      <p>只读取 agy 和 agy管家 保存在这台 Mac 上的用量与账号记录，不看对话内容，也不联网。</p>
    </div>
  );
}
