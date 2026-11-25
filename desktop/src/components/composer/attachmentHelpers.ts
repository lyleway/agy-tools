/**
 * [INPUT]
 * - bridge::getBridge (POS: 原生文件图片预览编码)
 * - domain/acp::Attachment (POS: 附件结构)
 * - state/ui::errorMessage (POS: 用户可读错误消息)
 * [OUTPUT]
 * - attachFilePaths / readBrowserFiles / MAX_IMAGE_BYTES / MAX_IMAGE_ERROR
 * [POS] 附件处理助手。统一封装原生路径选图、非图片文件引用与剪贴板贴图 10 MB 尺寸校验。
 */

import { getBridge } from '../../bridge';
import type { Attachment } from '../../domain/acp';
import { errorMessage } from '../../state/ui';

export const IMAGE_EXTS = new Set(['png', 'jpg', 'jpeg', 'webp', 'gif']);
export const MAX_IMAGE_BYTES = 10 * 1024 * 1024;
export const MAX_IMAGE_ERROR = '图片大小不能超过 10 MB';

let attSeq = 1;

export function nextAttachmentId(): string {
  return `att-${String(attSeq++)}`;
}

export function attachFilePaths(
  paths: readonly string[],
  onAttach: (attachment: Attachment) => void,
  onError: (message: string) => void,
): void {
  for (const fullPath of paths) {
    const name = fullPath.split(/[\\/]/).pop() || fullPath;
    const ext = name.split('.').pop()?.toLowerCase() ?? '';
    if (IMAGE_EXTS.has(ext)) {
      void getBridge()
        .readImagePreview(fullPath)
        .then((previewUrl) => {
          onAttach({
            id: nextAttachmentId(),
            kind: 'image',
            name,
            mimeType: `image/${ext === 'jpg' ? 'jpeg' : ext}`,
            path: fullPath,
            previewUrl,
          });
        })
        .catch((err: unknown) => {
          onError(errorMessage(err));
        });
    } else {
      onAttach({ id: nextAttachmentId(), kind: 'file', name, path: fullPath });
    }
  }
}

export function readBrowserFiles(
  files: FileList | File[],
  onAttach: (attachment: Attachment) => void,
  onError: (message: string) => void,
): void {
  for (const file of Array.from(files)) {
    if (file.type.startsWith('image/')) {
      if (file.size > MAX_IMAGE_BYTES) {
        onError(MAX_IMAGE_ERROR);
        continue;
      }
      const reader = new FileReader();
      reader.onload = () => {
        const url = typeof reader.result === 'string' ? reader.result : '';
        const comma = url.indexOf(',');
        if (comma < 0) return;
        onAttach({
          id: nextAttachmentId(),
          kind: 'image',
          name: file.name || 'image.png',
          mimeType: file.type || 'image/png',
          dataBase64: url.slice(comma + 1),
          previewUrl: url,
        });
      };
      reader.readAsDataURL(file);
    } else {
      const fileWithPath = file as File & { path?: string };
      const path = fileWithPath.path ?? file.name;
      if (path) {
        onAttach({ id: nextAttachmentId(), kind: 'file', name: file.name, path });
      }
    }
  }
}
