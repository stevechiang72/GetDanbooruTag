export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new Error("無法連線至本機服務，請確認程式仍在執行。");
  }
  if (response.status === 401) {
    // 這台裝置的配對被移除了：重新載入會回到配對畫面。
    location.reload();
    throw new Error("此裝置的配對已失效，請重新配對。");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(describeError(body.detail));
  }
  return response.json() as Promise<T>;
}

/** FastAPI 回傳字串（我們自己丟的錯誤）或欄位清單（輸入格式驗證失敗）。 */
export function describeError(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length) {
    const fields = detail
      .map(item => (Array.isArray(item?.loc) ? item.loc.filter((part: unknown) => part !== "body").join(".") : ""))
      .filter(Boolean);
    return fields.length ? `輸入格式不正確：${[...new Set(fields)].join("、")}` : "輸入格式不正確";
  }
  return "操作失敗";
}

export function readPref(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function writePref(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // 無法保存偏好時仍可使用目前的選擇。
  }
}

export function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

/**
 * Run tasks one at a time in call order. A task whose isCurrent() is false by the time its turn comes
 * is skipped (resolves to undefined), so work for results the user already left never delays newer work.
 */
export function createSerialQueue() {
  let tail: Promise<unknown> = Promise.resolve();
  return function enqueue<T>(task: () => Promise<T>, isCurrent: () => boolean = () => true): Promise<T | undefined> {
    const job = tail.then(() => (isCurrent() ? task() : undefined));
    tail = job.catch(() => undefined);
    return job;
  };
}

/** Start a new request slot: whatever the slot was still waiting for is cancelled. */
export function replaceAbort(slot: { current: AbortController | null }): AbortSignal {
  slot.current?.abort();
  slot.current = new AbortController();
  return slot.current.signal;
}
