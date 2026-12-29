// ChatSessionPane montaj optimizasyonu davranış testleri (görev 2 — 2026-12-29).
//
// AxetCodeHome'daki `mountedSessionIds` useMemo'sunun AYNI algoritmasını test
// ediyor: bu algoritma ekranda görünmeyen oturumlar için gereksiz DOM ağacı
// oluşturulmasını önlüyor.
//
// Bileşen (AxetCodeHome) yüzlerce bağımlılıkla karmaşık; jsdom'da render etmek
// test gürültüsü yaratır. Algoritmanın saf işlev sürümünü test etmek:
//   • Daha hızlı (DOM yok, event loop yok).
//   • Daha açık: her test tam olarak BİR davranışı doğruluyor.
//
// Mantık: src/components/AxetCodeHome.tsx — mountedSessionIds useMemo
import { describe, expect, it } from "vitest";

// AxetCodeHome'daki useMemo ile BIRE BİR aynı algoritma.
// Üretim kodu değiştiğinde bu fonksiyon da güncellenmelidir.
function computeMountedIds(
  activeId: string | null,
  sessions: { id: string; pending: boolean }[],
): Set<string> {
  const ids = new Set<string>();
  if (activeId !== null) ids.add(activeId);
  let streamCount = 0;
  for (const s of sessions) {
    if (s.pending && streamCount < 3) {
      ids.add(s.id);
      streamCount++;
    }
  }
  return ids;
}

function mkSessions(defs: { id: string; pending?: boolean }[]) {
  return defs.map((d) => ({ id: d.id, pending: d.pending ?? false }));
}

describe("chatHomeMounting — mountedSessionIds algoritması", () => {
  it("aktif oturum her zaman mount ediliyor", () => {
    const ids = computeMountedIds("s1", mkSessions([
      { id: "s1" },
      { id: "s2" },
      { id: "s3" },
    ]));
    expect(ids.has("s1")).toBe(true);
  });

  it("aktif olmayan ve beklemede olmayan oturumlar mount edilmiyor", () => {
    const ids = computeMountedIds("s1", mkSessions([
      { id: "s1" },
      { id: "s2" },
      { id: "s3" },
    ]));
    expect(ids.has("s2")).toBe(false);
    expect(ids.has("s3")).toBe(false);
  });

  it("beklemede (pending) oturumlar mount ediliyor", () => {
    const ids = computeMountedIds("s1", mkSessions([
      { id: "s1" },
      { id: "s2", pending: true },
      { id: "s3" },
    ]));
    expect(ids.has("s2")).toBe(true);
    expect(ids.has("s3")).toBe(false);
  });

  it("en fazla 3 beklemede oturum mount ediliyor", () => {
    const ids = computeMountedIds("s1", mkSessions([
      { id: "s1" },
      { id: "s2", pending: true },
      { id: "s3", pending: true },
      { id: "s4", pending: true },
      { id: "s5", pending: true }, // 4. pending — kapsam dışı
    ]));
    expect([...ids].filter((id) => id !== "s1")).toHaveLength(3);
    expect(ids.has("s5")).toBe(false);
  });

  it("aktif oturum pending listesine de giriyorsa iki kez sayılmıyor", () => {
    const ids = computeMountedIds("s2", mkSessions([
      { id: "s1", pending: true },
      { id: "s2", pending: true },
      { id: "s3", pending: true },
      { id: "s4", pending: true },
    ]));
    // s2 hem aktif hem pending: Set'e bir kez giriyor.
    // 4 pending var, s2 zaten eklendi, 2+3 pending = s1+s3+s4 = 3 pending slot → toplam 4 benzersiz
    expect(ids.has("s2")).toBe(true);
    expect(ids.size).toBeLessThanOrEqual(4);
  });

  it("activeId null ise yalnız beklemede oturumlar mount ediliyor", () => {
    // null = yeni sohbet ekranı açık; var olan oturumların hiçbiri aktif değil
    const ids = computeMountedIds(null, mkSessions([
      { id: "s1" },
      { id: "s2", pending: true },
      { id: "s3" },
    ]));
    expect(ids.has("s1")).toBe(false);
    expect(ids.has("s2")).toBe(true);
    expect(ids.has("s3")).toBe(false);
  });

  it("hiç oturum yokken boş küme döner", () => {
    const ids = computeMountedIds(null, []);
    expect(ids.size).toBe(0);
  });

  it("aktif oturum bile olmayan N oturum: hepsi unmount", () => {
    // 10 oturumun hepsi bitmişse (pending=false), hiçbiri mount edilmemeli
    const sessions = Array.from({ length: 10 }, (_, i) => ({ id: `s${i}`, pending: false }));
    const ids = computeMountedIds(null, sessions);
    expect(ids.size).toBe(0);
  });

  it("büyük listede yalnız aktif + max 3 pending mount ediliyor", () => {
    // 20 oturum — 5'i pending, 1'i aktif
    const sessions = Array.from({ length: 20 }, (_, i) => ({
      id: `s${i}`,
      pending: i >= 15, // s15..s19 pending
    }));
    const ids = computeMountedIds("s7", sessions);
    // aktif s7 + max 3 pending (s15, s16, s17)
    expect(ids.has("s7")).toBe(true);
    expect(ids.has("s15")).toBe(true);
    expect(ids.has("s16")).toBe(true);
    expect(ids.has("s17")).toBe(true);
    expect(ids.has("s18")).toBe(false);
    expect(ids.has("s19")).toBe(false);
    expect(ids.size).toBe(4);
  });
});
