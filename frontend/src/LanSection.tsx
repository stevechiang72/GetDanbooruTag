import { useEffect, useState } from "react";
import { request } from "./api";
import { QrCode } from "./QrCode";

type Device = { id: number; name: string; created_at: number; last_seen: number | null };
type Lan = { enabled: boolean; listening: boolean; urls: string[]; devices: Device[] };
type Pairing = { code: string; until: number };

/** 設定裡的「區域網路連線」（ADR 0024）：開關、網址、配對碼與已配對的裝置。伺服器不支援時不顯示。 */
export function LanSection({ attempt }: { attempt: (action: () => Promise<void>) => Promise<void> }) {
  const [lan, setLan] = useState<Lan | null>(null);
  const [pairing, setPairing] = useState<Pairing | null>(null);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    request<Lan>("/api/lan").then(setLan).catch(() => setLan(null));
  }, []);
  useEffect(() => {
    if (!pairing) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [pairing]);

  if (!lan) return null;
  const remaining = pairing ? Math.max(0, Math.ceil((pairing.until - now) / 1000)) : 0;
  const needsRestart = lan.enabled !== lan.listening;

  function toggle(enabled: boolean) {
    return attempt(async () => {
      setLan(await request<Lan>("/api/lan", { method: "PUT", body: JSON.stringify({ enabled }) }));
      setPairing(null);
    });
  }

  function startPairing() {
    return attempt(async () => {
      const result = await request<{ code: string; expires_in: number }>("/api/lan/pairing", { method: "POST" });
      setNow(Date.now());
      setPairing({ code: result.code, until: Date.now() + result.expires_in * 1000 });
    });
  }

  function remove(device: Device) {
    return attempt(async () => {
      setLan(await request<Lan>(`/api/lan/devices/${device.id}`, { method: "DELETE" }));
    });
  }

  return (
    <div className="credential lan-setting">
      <h3>區域網路連線</h3>
      <p>
        讓同一個網路上的手機或其他電腦用瀏覽器使用這個介面。每台裝置第一次要輸入配對碼；設定、API Key、備份與資料庫更新只能在這台電腦操作。
        連線沒有加密，請只在信任的網路使用。
      </p>
      <label className="checkbox">
        <input type="checkbox" checked={lan.enabled} onChange={event => void toggle(event.target.checked)} />
        開啟區域網路連線
      </label>
      {needsRestart && (
        <p className="lan-restart">
          {lan.enabled
            ? "已設定開啟，關閉程式後重新執行 start.cmd 才會生效；Windows 防火牆詢問時，請只允許「私人網路」。"
            : "已設定關閉，重新執行 start.cmd 後才會停止接受其他裝置。在那之前其他裝置仍須配對才能使用。"}
        </p>
      )}
      {lan.enabled && lan.listening && (
        <>
          <p>
            在其他裝置的瀏覽器輸入：
            {lan.urls.length ? lan.urls.map(url => <code key={url} className="lan-url">{url}</code>) : "（找不到這台電腦的區域網路位址）"}
          </p>
          <button type="button" onClick={() => void startPairing()}>
            新增裝置
          </button>
          {pairing && remaining > 0 && (
            <>
              <p className="lan-code" aria-live="polite">
                配對碼 <strong>{pairing.code}</strong>（{Math.floor(remaining / 60)}:{String(remaining % 60).padStart(2, "0")} 內有效，只能用一次）
              </p>
              {lan.urls[0] && (
                <div className="lan-qr">
                  <QrCode text={`${lan.urls[0]}/#pair=${pairing.code}`} label="用手機掃描就會自動配對" />
                  <p>用手機相機掃描，就會開啟並自動配對（網址：{lan.urls[0]}）。</p>
                </div>
              )}
            </>
          )}
        </>
      )}
      {lan.devices.length > 0 && (
        <ul className="lan-devices">
          {lan.devices.map(device => (
            <li key={device.id}>
              <span>
                {device.name}
                <small>
                  （{new Date(device.created_at * 1000).toLocaleDateString()} 配對，
                  {device.last_seen ? `最後使用 ${new Date(device.last_seen * 1000).toLocaleString()}` : "還沒使用過"}）
                </small>
              </span>
              <button type="button" className="ghost" onClick={() => void remove(device)}>
                移除
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
