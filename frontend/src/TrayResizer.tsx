import { useRef } from "react";
import { TRAY_MAX, TRAY_MIN } from "./trayWidth";

type Props = {
  /** 目前寬度（px）；null 是版面預設寬度。 */
  width: number | null;
  /** 拖曳或按鍵時的新寬度（還沒限制範圍）；done 為 true 時是放開滑鼠，可以存起來。 */
  onResize: (width: number, done: boolean) => void;
  /** 雙擊：回到預設寬度。 */
  onReset: () => void;
};

const KEY_STEP = 24;

/** 右側欄左邊緣的拖曳把手：拖曳或用 ←／→ 調寬度，雙擊還原。 */
export function TrayResizer({ width, onResize, onReset }: Props) {
  const dragging = useRef(false);
  // 右側欄貼著視窗右邊，所以寬度就是指標到視窗右緣的距離。
  const widthAt = (clientX: number) => document.documentElement.clientWidth - clientX;
  const current = () => width ?? document.querySelector(".taglist")?.getBoundingClientRect().width ?? TRAY_MIN;
  return (
    <div
      className="tray-resizer"
      role="separator"
      aria-orientation="vertical"
      aria-label="右側欄寬度"
      aria-valuemin={TRAY_MIN}
      aria-valuemax={TRAY_MAX}
      aria-valuenow={Math.round(current())}
      tabIndex={0}
      title="拖曳調整右側欄寬度；雙擊還原"
      onPointerDown={event => {
        if (event.button !== 0) return;
        event.preventDefault();
        dragging.current = true;
        event.currentTarget.setPointerCapture(event.pointerId);
      }}
      onPointerMove={event => {
        if (dragging.current) onResize(widthAt(event.clientX), false);
      }}
      onPointerUp={event => {
        if (!dragging.current) return;
        dragging.current = false;
        onResize(widthAt(event.clientX), true);
      }}
      onLostPointerCapture={() => {
        dragging.current = false;
      }}
      onDoubleClick={onReset}
      onKeyDown={event => {
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
        event.preventDefault();
        onResize(current() + (event.key === "ArrowLeft" ? KEY_STEP : -KEY_STEP), true);
      }}
    />
  );
}
