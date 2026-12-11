import { useEffect, useRef, useState } from "react";
import { parseWeight, stepWeight, wheelSteps, WEIGHT_MAX, WEIGHT_MIN, WEIGHT_STEP, type Weight } from "./weight";

type Props = {
  tag: string;
  weight: number | undefined;
  onWeight: (weight: Weight) => void;
};

/** 停下來多久之後，觸控板沒湊滿一格的捲動量就不算了。 */
const WHEEL_IDLE = 250;

/**
 * 一個已選 Tag 的權重：−、權重欄、＋。權重欄可直接輸入（Enter 或離開時套用，Esc 取消），↑/↓ 一次 0.1；
 * 滑鼠停在這一組上滾滾輪也能調（觸控板的細碎捲動會累積到一格才算）。整個 Tag 上不攔滾輪，否則滑鼠在
 * Tag 上就沒辦法捲動右側欄。滾輪要攔下頁面捲動，而 React 的 onWheel 是 passive，所以自己掛監聽。
 * 沒有打到一半的內容時，權重欄裡的 Ctrl+Z／Ctrl+Y 照樣復原、重做清單（data-list-shortcuts，見 App.tsx）。
 */
export function WeightControl({ tag, weight, onWeight }: Props) {
  const shown = String(weight ?? 1);
  const [draft, setDraft] = useState(shown);
  // 使用者打了字、還沒套用；這時不拿伺服器的新值蓋掉它。
  const dirty = useRef(false);
  // Esc 也會離開欄位，而離開會套用打的字：Esc 先記下取消，讓那一次離開什麼都不做。
  const cancelled = useRef(false);
  const group = useRef<HTMLSpanElement>(null);
  const latestProps = useRef({ weight, onWeight });
  latestProps.current = { weight, onWeight };

  useEffect(() => {
    if (!dirty.current) setDraft(shown);
  }, [shown]);

  /** 換上新權重：欄位顯示它，和目前不同才送出。 */
  function apply(next: Weight) {
    dirty.current = false;
    setDraft(String(next ?? 1));
    const { weight: current, onWeight: change } = latestProps.current;
    if (next !== (current ?? null)) change(next);
  }
  const applyRef = useRef(apply);
  applyRef.current = apply;

  useEffect(() => {
    const element = group.current;
    if (!element) return;
    let pending = 0;
    let last = 0;
    const wheel = (event: WheelEvent) => {
      if (event.deltaY === 0) return;
      event.preventDefault();
      if (event.timeStamp - last > WHEEL_IDLE) pending = 0;
      last = event.timeStamp;
      const result = wheelSteps(pending, event.deltaY, event.deltaMode);
      pending = result.pending;
      if (result.steps) applyRef.current(stepWeight(latestProps.current.weight, result.steps));
    };
    element.addEventListener("wheel", wheel, { passive: false });
    return () => element.removeEventListener("wheel", wheel);
  }, []);

  function commit() {
    if (cancelled.current) {
      cancelled.current = false;
      dirty.current = false;
      setDraft(shown);
      return;
    }
    if (!dirty.current) return;
    const parsed = parseWeight(draft);
    if (parsed.valid) apply(parsed.weight);
    else {
      dirty.current = false;
      setDraft(shown);
    }
  }

  return (
    <span className="pick-weight-group" ref={group}>
      <button type="button" title="降低權重" aria-label={`降低 ${tag} 的權重`} onClick={() => apply(stepWeight(weight, -1))}>
        −
      </button>
      <input
        className="pick-weight"
        type="text"
        inputMode="decimal"
        size={3}
        value={draft}
        data-list-shortcuts={draft === shown ? "" : undefined}
        title={`權重 ${WEIGHT_MIN}～${WEIGHT_MAX}：直接輸入，↑/↓ 或滾輪一次 ${WEIGHT_STEP}；輸入 1 還原`}
        aria-label={`${tag} 的權重`}
        onFocus={event => event.currentTarget.select()}
        onChange={event => {
          dirty.current = true;
          setDraft(event.target.value);
        }}
        onBlur={commit}
        onKeyDown={event => {
          if (event.nativeEvent.isComposing) return;
          if (event.key === "Enter") {
            event.currentTarget.blur();
          } else if (event.key === "Escape") {
            cancelled.current = true;
            event.currentTarget.blur();
          } else if (event.key === "ArrowUp" || event.key === "ArrowDown") {
            event.preventDefault();
            apply(stepWeight(weight, event.key === "ArrowUp" ? 1 : -1));
          }
        }}
      />
      <button type="button" title="提高權重" aria-label={`提高 ${tag} 的權重`} onClick={() => apply(stepWeight(weight, 1))}>
        ＋
      </button>
    </span>
  );
}
