import { useEffect, useState } from "react";
import { App } from "./App";

type Session = { local: boolean; paired: boolean };

function deviceName(): string {
  const agent = navigator.userAgent;
  const os = /Android/.test(agent) ? "Android" : /iPhone|iPad/.test(agent) ? "iOS" : /Windows/.test(agent) ? "Windows" : /Mac/.test(agent) ? "Mac" : "裝置";
  const browser = /Edg\//.test(agent) ? "Edge" : /Firefox\//.test(agent) ? "Firefox" : /Chrome\//.test(agent) ? "Chrome" : /Safari\//.test(agent) ? "Safari" : "瀏覽器";
  return `${os} ${browser}`;
}

/** 其他裝置第一次連線要先輸入配對碼（ADR 0024）；這台電腦與不支援的版本直接進入主畫面。 */
export function LanGate() {
  const [session, setSession] = useState<Session | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // 掃 QR 碼進來的網址帶著配對碼（#pair=12345678）：填進去並自動送出，再把它從網址列拿掉。
  useEffect(() => {
    const match = /^#pair=(\d{8})$/.exec(location.hash);
    if (!match) return;
    history.replaceState(null, "", location.pathname + location.search);
    setCode(match[1]);
    void submit(match[1]);
  }, []);

  useEffect(() => {
    fetch("/api/lan/session")
      .then(response => (response.ok ? (response.json() as Promise<Session>) : { local: true, paired: true }))
      .catch(() => ({ local: true, paired: true }))
      // 掃 QR 碼自動配對可能比這個回答先完成，不要用「尚未配對」蓋掉它。
      .then(next => setSession(current => (current?.paired ? current : next)));
  }, []);

  async function submit(value: string) {
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/lan/pair", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: value.trim(), name: deviceName() }),
      });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(typeof body.detail === "string" ? body.detail : "配對失敗");
      }
      setSession({ local: false, paired: true });
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "配對失敗");
    } finally {
      setBusy(false);
    }
  }

  function pair(event: React.FormEvent) {
    event.preventDefault();
    void submit(code);
  }

  if (!session) return null;
  if (session.paired) return <App local={session.local} />;
  return (
    <main className="pair-screen">
      <form onSubmit={pair}>
        <h1>連線到 Danbooru Tag Explorer</h1>
        <p>在執行程式的電腦打開「設定 → 區域網路連線」，按「新增裝置」，輸入顯示的 8 位數配對碼。</p>
        <input
          value={code}
          onChange={event => setCode(event.target.value)}
          inputMode="numeric"
          autoComplete="off"
          autoFocus
          pattern="[0-9]{8}"
          maxLength={8}
          placeholder="8 位數配對碼"
          aria-label="配對碼"
          required
        />
        <button disabled={busy}>{busy ? "配對中…" : "配對"}</button>
        {error && <p role="alert" className="pair-error">{error}</p>}
      </form>
    </main>
  );
}
