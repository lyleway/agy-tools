/**
 * [INPUT] 无项目内依赖
 * [OUTPUT]
 * - useDismiss: 点到浮层外面、按 Esc 或窗口失去焦点时收起浮层
 * [POS] 浮层收起。浮层存在期间监听，浮层消失即撤销监听。
 */

import { useEffect, type RefObject } from 'react';

/** Calls `onClose` when the user presses outside `popover`, presses Escape, or leaves the window. */
export function useDismiss(popover: RefObject<HTMLElement | null>, onClose: () => void): void {
  useEffect(() => {
    const onPointerDown = (event: MouseEvent) => {
      if (popover.current && !popover.current.contains(event.target as Node)) {
        onClose();
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener('mousedown', onPointerDown);
    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('blur', onClose);
    return () => {
      window.removeEventListener('mousedown', onPointerDown);
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('blur', onClose);
    };
  }, [popover, onClose]);
}
