/**
 * [INPUT]
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/acp::Attachment (POS: 附件类型)
 * [OUTPUT]
 * - AttachmentBar: 预览并移除待发送的图片与文件附件
 * [POS] 附件预览条。在输入框上方展示粘贴的截图缩略图或拖入的代码文件。
 */

import type { Attachment } from '../../domain/acp';
import { Icon } from '../ui/Icon';

interface AttachmentBarProps {
  attachments: Attachment[];
  onRemove: (id: string) => void;
}

export function AttachmentBar({ attachments, onRemove }: AttachmentBarProps) {
  if (attachments.length === 0) return null;

  return (
    <div className="composer-attachments" aria-label="待发送附件">
      {attachments.map((att) =>
        att.kind === 'image' ? (
          <div key={att.id} className="attachment-thumb">
            <img src={att.previewUrl} alt={att.name} className="attachment-thumb__img" />
            <button
              type="button"
              className="attachment-remove"
              aria-label={`移除图片 ${att.name}`}
              onClick={() => { onRemove(att.id); }}
            >
              <Icon name="x" size={11} />
            </button>
          </div>
        ) : (
          <div key={att.id} className="attachment-file">
            <Icon name="file" size={12} />
            <span className="attachment-file__name" title={att.path}>
              {att.name}
            </span>
            <button
              type="button"
              className="attachment-remove"
              aria-label={`移除文件 ${att.name}`}
              onClick={() => { onRemove(att.id); }}
            >
              <Icon name="x" size={11} />
            </button>
          </div>
        ),
      )}
    </div>
  );
}
