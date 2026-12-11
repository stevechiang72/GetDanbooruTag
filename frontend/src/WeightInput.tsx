import { useEffect, useRef, useState } from "react";
import { parseWeight, stepWeight, WEIGHT_MAX, WEIGHT_MIN, WEIGHT_STEP } from "./weight";

type Props = {
  tag: string;
  weight: number | undefined;
  /** null 是還原為 1。 */
  onWeight: (weight: number | null) => void;
};

/**
 * 權重欄：直接輸入（Enter 或離開時套用，Esc 取消），↑/↓ 一次 0.1，滑鼠停在上面滾滾輪也可以調。
 * 滾輪要攔下頁面捲動，React 的 onWheel 是 passive，所以自己掛非 passive 的監聽。
 */
export function WeightInput({ tag, weight, onWeight }: Props) {
  const shown = String(weight ?? 1);
  const [draft, setDraft] = useState(shown);
  const editing = useRef(false);
  // Esc leaves the field too, and leaving it applies what was typed: this makes that one blur a no-op.
  const cancelled = useRef(false);
  const input = useRef<HTMLInputElement>(null);
  const latest = useRef({ weight, onWeight });
  latest.current = { weight, onWeight };

  useEffect(() => {
    if (!editing.current) setDraft(shown);
  }, [shown]);

  useEffect(() => {
    const element = input.current;
    if (!element) return;
    const wheel = (event: WheelEvent) => {
      if (event.deltaY === 0) return;
      event.preventDefault();
      const { weight: current, onWeight: change } = latest.current;
      const next = stepWeight(current, event.deltaY < 0 ? 1 : -1);
      setDraft(String(next ?? 1));
      if (next !== (current ?? null)) change(next);
    };
    element.addEventListener("wheel", wheel, { passive: false });
    return () => element.removeEventListener("wheel", wheel);
  }, []);

  function commit() {
    editing.current = false;
    if (cancelled.current) {
      cancelled.current = false;
      setDraft(shown);
      return;
    }
    const next = parseWeight(draft);
    if (next === undefined) {
      setDraft(shown);
      return;
    }
    setDraft(String(next ?? 1));
    if (next !== (weight ?? null)) onWeight(next);
  }

  return (
    <input
      ref={input}
      className="pick-weight"
      type="text"
      inputMode="decimal"
      size={3}
      value={draft}
      title={`權重 ${WEIGHT_MIN}～${WEIGHT_MAX}：直接輸入，↑/↓ 或滾輪一次 ${WEIGHT_STEP}；輸入 1 還原`}
      aria-label={`${tag} 的權重`}
      onFocus={event => {
        editing.current = true;
        event.currentTarget.select();
      }}
      onChange={event => setDraft(event.target.value)}
      onBlur={commit}
      onKeyDown={event => {
        if (event.key === "Enter") {
          event.currentTarget.blur();
        } else if (event.key === "Escape") {
          cancelled.current = true;
          event.currentTarget.blur();
        } else if (event.key === "ArrowUp" || event.key === "ArrowDown") {
          event.preventDefault();
          const next = stepWeight(weight, event.key === "ArrowUp" ? 1 : -1);
          setDraft(String(next ?? 1));
          if (next !== (weight ?? null)) onWeight(next);
        }
      }}
    />
  );
}
