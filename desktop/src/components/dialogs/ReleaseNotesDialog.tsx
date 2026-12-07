/**
 * [INPUT]
 * - bridge::getBridge (POS: 后端桥入口)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Dialog::Dialog (POS: 对话框外壳)
 * - domain/releaseNotes::NoteSpan, parseReleaseNotes (POS: 发布说明解析)
 * - domain/updateCheck::ReleaseUpdate (POS: 更新检查的数据与节奏)
 * - state/ui::useUi (POS: 界面状态)
 * [OUTPUT]
 * - ReleaseNotesDialog: 更新内容对话框
 * [POS] 更新内容对话框。在应用内展示新版本的发布说明，原文可在 GitHub 查看。
 */

import { getBridge } from '../../bridge';
import { parseReleaseNotes } from '../../domain/releaseNotes';
import type { NoteSpan } from '../../domain/releaseNotes';
import type { ReleaseUpdate } from '../../domain/updateCheck';
import { useUi } from '../../state/ui';
import { Button } from '../ui/Button';
import { Dialog } from '../ui/Dialog';

function Spans({ spans }: { spans: NoteSpan[] }) {
  return spans.map((span, index) => {
    switch (span.kind) {
      case 'bold':
        return (
          <strong key={index}>
            <Spans spans={span.spans} />
          </strong>
        );
      case 'code':
        return <code key={index}>{span.text}</code>;
      case 'text':
        return span.text;
    }
  });
}

export function ReleaseNotesDialog({ update, inert }: { update: ReleaseUpdate; inert: boolean }) {
  const close = useUi((state) => state.close);
  return (
    <Dialog
      title={`v${update.version} 更新内容`}
      inert={inert}
      onClose={close}
      width={480}
      footer={
        <>
          <Button
            onClick={() => {
              void getBridge().openUrl(update.url);
            }}
          >
            在 GitHub 查看
          </Button>
          <Button variant="primary" data-autofocus onClick={close}>
            完成
          </Button>
        </>
      }
    >
      <div className="release-notes">
        {parseReleaseNotes(update.notes ?? '').map((block, index) => {
          switch (block.kind) {
            case 'heading':
              return (
                <h3 key={index}>
                  <Spans spans={block.spans} />
                </h3>
              );
            case 'paragraph':
              return (
                <p key={index}>
                  <Spans spans={block.spans} />
                </p>
              );
            case 'list':
              return (
                <ul key={index}>
                  {block.items.map((item, itemIndex) => (
                    <li key={itemIndex}>
                      <Spans spans={item} />
                    </li>
                  ))}
                </ul>
              );
          }
        })}
      </div>
    </Dialog>
  );
}
