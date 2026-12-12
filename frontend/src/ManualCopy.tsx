import { useEffect, useRef } from "react";

/** 瀏覽器不讓程式自動複製時（區域網路的 http 連線常見），把文字放在這裡讓使用者自己長按選取、複製。 */
export function ManualCopy({ text, onClose }: { text: string; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    dialog.current?.showModal();
    field.current?.select();
    return () => opener?.focus();
  }, []);

  return (
    <dialog className="modal manual-copy" ref={dialog} aria-label="手動複製" onClose={onClose}>
      <div className="modal-head">
        <h2>請手動複製</h2>
        <button type="button" onClick={onClose} aria-label="關閉">
          ×
        </button>
      </div>
      <p>這個瀏覽器不允許程式自動複製（用 http 連線到區域網路時常見）。文字已經選取：長按它，選「複製」。</p>
      <textarea ref={field} readOnly value={text} rows={6} onFocus={event => event.currentTarget.select()} />
    </dialog>
  );
}
