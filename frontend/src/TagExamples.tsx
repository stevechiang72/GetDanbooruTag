import { useEffect, useRef, useState } from "react";

/** 停留多久才開始抓：滑鼠只是經過時不必去 Danbooru 抓圖。 */
const PREFETCH = 200;
/** 停留多久才顯示；在這之前已經先在背景抓，所以顯示時常常已經有圖。 */
const DELAY = 450;
const GAP = 8;

type Shown = { tag: string; rect: DOMRect; count: number | null; failed: boolean };

const counts = new Map<string, number>();

/** 找出游標或焦點所在的 Tag（中間的 Tag 與右側已選的 Tag 都有 data-tag）。 */
function tagAt(target: EventTarget | null): HTMLElement | null {
  return target instanceof Element ? target.closest<HTMLElement>("[data-tag]") : null;
}

/**
 * 滑鼠停在 Tag 上（或用鍵盤移到它上面）一會兒，就在旁邊顯示幾張 Danbooru 上全年齡、評分高的範例縮圖（ADR 0022）。
 * 圖片由本機服務代為取得，頁面不直接連到其他網站。
 */
export function TagExamples({ enabled }: { enabled: boolean }) {
  const [shown, setShown] = useState<Shown | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const current = useRef<HTMLElement | null>(null);
  const abort = useRef<AbortController | null>(null);

  useEffect(() => {
    if (!enabled) return;
    const hide = () => {
      window.clearTimeout(timer.current);
      abort.current?.abort();
      current.current = null;
      setShown(null);
    };
    const show = (element: HTMLElement) => {
      if (element === current.current) return;
      hide();
      current.current = element;
      const tag = element.dataset.tag ?? "";
      let failed = false;
      const load = async () => {
        if (counts.has(tag)) return;
        const controller = new AbortController();
        abort.current = controller;
        try {
          const response = await fetch(`/api/tag-examples?tag=${encodeURIComponent(tag)}`, { signal: controller.signal });
          if (!response.ok) throw new Error(String(response.status));
          const { count } = (await response.json()) as { count: number };
          counts.set(tag, count);
          if (current.current === element) setShown(value => value && { ...value, count });
        } catch {
          if (controller.signal.aborted) return;
          failed = true;
          if (current.current === element) setShown(value => value && { ...value, failed: true });
        }
      };
      timer.current = window.setTimeout(() => {
        void load();
        // 還沒顯示時抓完，就只記下結果，等顯示時直接用。
        timer.current = window.setTimeout(() => {
          setShown({ tag, rect: element.getBoundingClientRect(), count: counts.get(tag) ?? null, failed });
        }, DELAY - PREFETCH);
      }, PREFETCH);
    };
    const over = (event: PointerEvent) => {
      if (event.pointerType !== "mouse") return;
      const element = tagAt(event.target);
      if (element) show(element);
    };
    const out = (event: PointerEvent) => {
      if (current.current && !current.current.contains(event.relatedTarget as Node | null)) hide();
    };
    const focus = (event: FocusEvent) => {
      const element = tagAt(event.target);
      if (element && (event.target as Element).matches(":focus-visible")) show(element);
    };
    const blur = (event: FocusEvent) => {
      if (current.current && !current.current.contains(event.relatedTarget as Node | null)) hide();
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") hide();
    };
    document.addEventListener("pointerover", over);
    document.addEventListener("pointerout", out);
    document.addEventListener("focusin", focus);
    document.addEventListener("focusout", blur);
    // 點下去（加入、移除）或捲動時 Tag 會移動，先收起來。
    document.addEventListener("pointerdown", hide, true);
    document.addEventListener("keydown", escape);
    window.addEventListener("scroll", hide, true);
    return () => {
      hide();
      document.removeEventListener("pointerover", over);
      document.removeEventListener("pointerout", out);
      document.removeEventListener("focusin", focus);
      document.removeEventListener("focusout", blur);
      document.removeEventListener("pointerdown", hide, true);
      document.removeEventListener("keydown", escape);
      window.removeEventListener("scroll", hide, true);
    };
  }, [enabled]);

  if (!enabled || !shown) return null;
  const { tag, rect, count, failed } = shown;
  // Tag 下方放得下就放下方，否則放上方；左右不超出視窗。
  const width = 3 * 128 + 2 * 6 + 2 * 10;
  const height = 128 + 2 * 10 + 22;
  const below = rect.bottom + GAP + height <= window.innerHeight;
  const style: React.CSSProperties = {
    left: Math.max(GAP, Math.min(rect.left, window.innerWidth - width - GAP)),
    top: below ? rect.bottom + GAP : Math.max(GAP, rect.top - GAP - height),
  };
  return (
    <div className="tag-examples" style={style} role="tooltip" aria-label={`${tag} 的範例圖`}>
      <div className="tag-examples-pictures">
        {failed ? (
          <p>暫時無法連線 Danbooru，看不到範例圖。</p>
        ) : count === null ? (
          <p>載入範例圖…</p>
        ) : count === 0 ? (
          <p>Danbooru 上沒有這個 Tag 的全年齡範例圖。</p>
        ) : (
          Array.from({ length: count }, (_, index) => (
            <img key={index} src={`/api/tag-examples/image?tag=${encodeURIComponent(tag)}&index=${index}`} alt="" decoding="async" />
          ))
        )}
      </div>
      <small>{tag} · Danbooru 上全年齡、評分高的圖</small>
    </div>
  );
}
