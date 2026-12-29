// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LanguageProvider } from "../src/i18n";
import AxetCodeHome from "../src/components/AxetCodeHome";
import ChatSidebar from "../src/components/ChatSidebar";
import { ChatStoreProvider } from "../src/stores/chatStore";

// Görev 10 ve 11 YALNIZCA bu yardımcıyı değiştiriyor; aşağıdaki `it`
// gövdeleri taşımadan önce ve sonra aynı kalmalı (spec §5.4).
function renderChatHome() {
  return render(
    <LanguageProvider language="tr">
      <ChatStoreProvider pushToast={() => {}}>
        <ChatSidebar
          recentEntries={[]}
          connectivity={{}}
          tierOverrides={{}}
          activeSap={null}
          onOpenSapLauncher={() => {}}
          onQuickConnectSap={() => {}}
        />
        <AxetCodeHome
          active
          config={null}
          pushToast={() => {}}
          recentEntries={[]}
          sapChatRequest={null}
          workDirRequest={null}
          activeSap={null}
        />
      </ChatStoreProvider>
    </LanguageProvider>
  );
}

const saveChatSessions = vi.fn(() => Promise.resolve({ ok: true }));
let loadResolve: ((v: unknown) => void) | null = null;

beforeEach(() => {
  saveChatSessions.mockClear();
  loadResolve = null;
  const impl: Record<string, unknown> = {
    loadChatSessions: () => new Promise((r) => { loadResolve = r; }),
    saveChatSessions
  };
  // Tanımlanmayan her `window.api` işlevi hiç dönmeyen bir söz veriyor;
  // `on…` abonelikleri boş bir abonelik iptali.
  (window as unknown as { api: unknown }).api = new Proxy({}, {
    get: (_t, k: string) => {
      if (k in impl) return impl[k];
      if (k.startsWith("on")) return () => () => {};
      return () => new Promise(() => {});
    }
  });
  // jsdom'da ikisi de yok; sohbet paneli seçilen sohbeti açarken çağırıyor.
  Element.prototype.scrollIntoView = () => {};
  Element.prototype.scrollTo = () => {};
});
afterEach(cleanup);

const T0 = 1_700_000_000_000;
function session(id: string, title: string, over: Record<string, unknown> = {}) {
  return {
    id, title, model: null, draft: "", createdAt: T0, updatedAt: T0,
    messages: [{ id: `${id}-m`, role: "user", content: `${title} içeriği`, createdAt: T0 }],
    ...over
  };
}
const PROJECT = { id: "p1", name: "Proje A", instructions: "", createdAt: T0, updatedAt: T0 };

async function load(state: Record<string, unknown>) {
  await act(async () => {
    loadResolve?.({ ok: true, state });
  });
}
async function wait(ms: number) {
  await act(async () => {
    await new Promise((r) => setTimeout(r, ms));
  });
}
const rowOf = (title: string) => screen.getAllByTitle(title).find((el) => el.getAttribute("role") === "button")!;

describe("sohbet listesi (taşıma öncesi davranış)", () => {
  it("proje, SAP ve genel gruplarının başlıkları sayılarıyla görünüyor", async () => {
    renderChatHome();
    await load({
      activeId: null,
      projects: [PROJECT],
      sessions: [
        session("a", "Proje sohbeti", { projectId: "p1" }),
        session("b", "SAP sohbeti", { cwd: "C:\\sap\\S4D", sapLabel: "S4D · 100" }),
        session("c", "Genel bir", {}),
        session("d", "Genel iki", {})
      ]
    });
    expect(screen.getByRole("button", { name: /^Projeler\s*1$/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /^SAP sohbetleri\s*1$/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /^Sohbetler\s*2$/ })).toBeTruthy();
  });

  it("arama grupları açıp yalnızca eşleşeni gösteriyor", async () => {
    renderChatHome();
    await load({ activeId: null, projects: [], sessions: [session("c", "Fatura listesi"), session("d", "Stok raporu")] });
    fireEvent.change(screen.getByPlaceholderText("Sohbetlerde ara…"), { target: { value: "fatura" } });
    expect(rowOf("Fatura listesi")).toBeTruthy();
    expect(screen.queryByTitle("Stok raporu")).toBeNull();
  });

  it("yeniden adlandırma: Enter kaydediyor, Escape vazgeçiyor", async () => {
    renderChatHome();
    await load({ activeId: null, projects: [], sessions: [session("c", "Eski ad")] });
    fireEvent.click(screen.getByText("Sohbetler"));
    fireEvent.click(screen.getAllByTitle("Yeniden adlandır")[0]);
    const input = screen.getByDisplayValue("Eski ad");
    fireEvent.change(input, { target: { value: "Yeni ad" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(rowOf("Yeni ad")).toBeTruthy();

    fireEvent.click(screen.getAllByTitle("Yeniden adlandır")[0]);
    const again = screen.getByDisplayValue("Yeni ad");
    fireEvent.change(again, { target: { value: "Vazgeçilen" } });
    fireEvent.keyDown(again, { key: "Escape" });
    expect(rowOf("Yeni ad")).toBeTruthy();
    expect(screen.queryByTitle("Vazgeçilen")).toBeNull();
  });

  it("silme onay istiyor, onaylayınca satır gidiyor", async () => {
    renderChatHome();
    await load({ activeId: null, projects: [], sessions: [session("c", "Silinecek")] });
    fireEvent.click(screen.getByText("Sohbetler"));
    fireEvent.click(screen.getAllByTitle("Sohbeti sil")[0]);
    expect(rowOf("Silinecek")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Sil" }));
    expect(screen.queryByTitle("Silinecek")).toBeNull();
  });

  it("projeye taşıma sohbeti proje grubuna alıyor", async () => {
    renderChatHome();
    await load({ activeId: null, projects: [PROJECT], sessions: [session("c", "Taşınacak")] });
    fireEvent.click(screen.getByText("Sohbetler"));
    fireEvent.click(screen.getAllByTitle("Projeye taşı")[0]);
    const menuItems = screen.getAllByTitle("Proje A");
    fireEvent.click(menuItems[menuItems.length - 1]);
    // Genel grup boşaldığı için başlığı kalktı; sohbet kapalı proje grubunda.
    expect(screen.queryByRole("button", { name: /^Sohbetler\s*\d+$/ })).toBeNull();
    expect(screen.queryByTitle("Taşınacak")).toBeNull();
    fireEvent.click(rowOf("Proje A"));
    expect(rowOf("Taşınacak")).toBeTruthy();
  });

  it("seçili satır aria-current taşıyor; Yeni sohbet seçimi kaldırıyor", async () => {
    renderChatHome();
    // Diskteki `activeId` yüklemede bilerek yok sayılıyor (her açılış boş
    // sohbetle başlıyor); seçim tıklayarak kuruluyor.
    await load({ activeId: null, projects: [], sessions: [session("c", "Seçili"), session("d", "Diğer")] });
    fireEvent.click(screen.getByText("Sohbetler"));
    fireEvent.click(rowOf("Seçili"));
    expect(rowOf("Seçili").getAttribute("aria-current")).toBe("true");
    expect(rowOf("Diğer").getAttribute("aria-current")).toBeNull();
    fireEvent.click(screen.getByTitle("Yeni sohbet (Ctrl+N)"));
    expect(rowOf("Seçili").getAttribute("aria-current")).toBeNull();
  });

  it("yükleme bitmeden kayıt çağrılmıyor, bittikten sonra çağrılıyor", async () => {
    renderChatHome();
    fireEvent.click(screen.getByTitle("Yeni proje"));
    await wait(700);
    expect(saveChatSessions).not.toHaveBeenCalled();
    await load({ activeId: null, projects: [], sessions: [session("c", "Var olan")] });
    fireEvent.click(screen.getByTitle("Yeni proje"));
    await wait(700);
    expect(saveChatSessions).toHaveBeenCalled();
  });

  it("üst bileşen yeniden çizilince (yeni pushToast) değişiklik yoksa kayıt yeniden kurulmuyor", async () => {
    // App.tsx'teki pushToast her çizimde yeni bir işlev; kayıt effect'i ona
    // bağlıysa her App çizimi bir kayıt daha tetikliyordu.
    const tree = (toast: () => void) => (
      <LanguageProvider language="tr">
        <ChatStoreProvider pushToast={() => {}}>
          <AxetCodeHome
            active
            config={null}
            pushToast={toast}
            recentEntries={[]}
            sapChatRequest={null}
            workDirRequest={null}
            activeSap={null}
          />
        </ChatStoreProvider>
      </LanguageProvider>
    );
    const view = render(tree(() => {}));
    await load({ activeId: null, projects: [], sessions: [session("c", "Var olan")] });
    await wait(700);
    saveChatSessions.mockClear();
    view.rerender(tree(() => {}));
    view.rerender(tree(() => {}));
    await wait(700);
    expect(saveChatSessions).not.toHaveBeenCalled();
  });
});

describe("mesaj kuyruğu", () => {
  // Her çağrı ayrı bir söz; testi bitirmek testin elinde.
  function setupSend() {
    const calls: { prompt: string; resolve: (v: unknown) => void }[] = [];
    const api = (window as unknown as { api: Record<string, unknown> }).api;
    const send = vi.fn(
      (_r: string, _s: string, _c: string, _m: unknown, _h: unknown, prompt: string) =>
        new Promise((resolve) => calls.push({ prompt, resolve }))
    );
    (window as unknown as { api: unknown }).api = new Proxy(api, {
      get: (target, k: string) => (k === "sendChatMessage" ? send : (target as Record<string, unknown>)[k])
    });
    return { calls, send };
  }

  async function openChat() {
    renderChatHome();
    await load({ activeId: null, projects: [], sessions: [session("c", "Sohbetim")] });
    fireEvent.click(screen.getByText("Sohbetler"));
    fireEvent.click(rowOf("Sohbetim"));
    // Sohbet panelleri önce, gizli "yeni sohbet" paneli en sonda çiziliyor.
    const boxes = screen.getAllByPlaceholderText("axet.code'a bir şey sor…") as HTMLTextAreaElement[];
    return boxes[0];
  }

  function type(box: HTMLTextAreaElement, text: string) {
    fireEvent.change(box, { target: { value: text } });
    fireEvent.keyDown(box, { key: "Enter" });
  }

  it("cevap sürerken yazılan sıraya giriyor, tur bitince kendiliğinden gidiyor", async () => {
    const { calls, send } = setupSend();
    const box = await openChat();
    type(box, "birinci");
    await wait(0);
    expect(send).toHaveBeenCalledTimes(1);

    type(box, "ikinci");
    type(box, "üçüncü");
    expect(box.value).toBe("");
    expect(screen.getByTestId("chat-queued").textContent).toContain("ikinci");
    expect(send).toHaveBeenCalledTimes(1);

    await act(async () => calls[0].resolve({ ok: true, text: "cevap" }));
    await wait(0);
    expect(send).toHaveBeenCalledTimes(2);
    expect(calls[1].prompt).toContain("ikinci\n\nüçüncü");
    expect(screen.queryByTestId("chat-queued")).toBeNull();
  });

  it("sıraya mesaj konunca SAP onayı sonrası otomatik devam bırakılıyor (aynı istek kimliği)", async () => {
    const { send } = setupSend();
    const release = vi.fn(() => Promise.resolve(true));
    const api = (window as unknown as { api: Record<string, unknown> }).api;
    (window as unknown as { api: unknown }).api = new Proxy(api, {
      get: (target, k: string) => (k === "releaseChatApprovalWait" ? release : (target as Record<string, unknown>)[k])
    });
    const box = await openChat();
    type(box, "birinci");
    await wait(0);
    expect(release).not.toHaveBeenCalled();
    type(box, "ikinci");
    expect(release).toHaveBeenCalledTimes(1);
    expect(release).toHaveBeenCalledWith(send.mock.calls[0][0]);
  });

  it("tur durdurulursa sıradaki gönderilmiyor, kutuya geri dönüyor", async () => {
    const { calls, send } = setupSend();
    const box = await openChat();
    type(box, "birinci");
    await wait(0);
    type(box, "ikinci");

    await act(async () => calls[0].resolve({ ok: false, cancelled: true, text: "" }));
    await wait(0);
    expect(send).toHaveBeenCalledTimes(1);
    expect(box.value).toBe("ikinci");
    expect(screen.queryByTestId("chat-queued")).toBeNull();
  });

  it("tur hatayla biterse de sıradaki gönderilmiyor, kutuya geri dönüyor", async () => {
    const { calls, send } = setupSend();
    const box = await openChat();
    type(box, "birinci");
    await wait(0);
    type(box, "ikinci");

    await act(async () => calls[0].resolve({ ok: false, error: "bağlantı koptu", text: "" }));
    await wait(0);
    expect(send).toHaveBeenCalledTimes(1);
    expect(box.value).toBe("ikinci");
  });

  // kararlilik-2 R8d: "Mesaj sıraya ekleme var ama anında gönderme yok."
  // Güvenli yol, kullanıcının Durdur'u ile aynı: tur kesiliyor (axet-code süreci
  // öldürülüyor; yarım kalan araç çağrısı varsa sonraki tur yeni oturum açıyor),
  // sıradaki kutuya DÖNMÜYOR, hemen gidiyor.
  it("Şimdi gönder: tur kesilir, sıradaki kutuya dönmeden hemen gider", async () => {
    const { calls, send } = setupSend();
    const cancel = vi.fn(() => Promise.resolve());
    const api = (window as unknown as { api: Record<string, unknown> }).api;
    (window as unknown as { api: unknown }).api = new Proxy(api, {
      get: (target, k: string) => (k === "cancelChatMessage" ? cancel : (target as Record<string, unknown>)[k])
    });
    const box = await openChat();
    type(box, "birinci");
    await wait(0);
    type(box, "ikinci");

    fireEvent.click(screen.getByTitle("Şimdi gönder (mevcut turu durdurur)"));
    expect(cancel).toHaveBeenCalledWith(send.mock.calls[0][0]);

    await act(async () => calls[0].resolve({ ok: false, cancelled: true, text: "" }));
    await wait(0);
    expect(send).toHaveBeenCalledTimes(2);
    expect(calls[1].prompt).toContain("ikinci");
    expect(box.value).toBe("");
    expect(screen.queryByTestId("chat-queued")).toBeNull();
  });

  // kararlilik-2 R4: portal 429 ile biten tur, artan beklemeyle kendiliğinden
  // yeniden deneniyor (Tur 9 ajan kuralları), iptal edilebiliyor.
  const RATE = 'POST "https://portal/v1/messages": 429 Too Many Requests {"message":"Too many tokens, please wait before trying again."}';

  it("429 ile biten tur bekleme sonrası kendiliğinden yeniden gönderiliyor", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const { calls, send } = setupSend();
      const reset = vi.fn(() => Promise.resolve(true));
      const api = (window as unknown as { api: Record<string, unknown> }).api;
      (window as unknown as { api: unknown }).api = new Proxy(api, {
        get: (target, k: string) => (k === "resetChatHistory" ? reset : (target as Record<string, unknown>)[k])
      });
      const box = await openChat();
      type(box, "birinci");
      await wait(0);
      await act(async () => calls[0].resolve({ ok: false, error: RATE, text: "" }));
      await wait(0);
      expect(screen.getByTestId("chat-rate-retry").textContent).toContain("1/3. deneme");
      expect(screen.getByTestId("chat-rate-retry").textContent).toMatch(/parçalara bölmek/);
      await act(async () => {
        vi.advanceTimersByTime(13_000);
      });
      await wait(0);
      expect(send).toHaveBeenCalledTimes(2);
      expect(calls[1].prompt).toContain("birinci");
    } finally {
      vi.useRealTimers();
    }
  });

  it("429 otomatik denemesi iptal edilebiliyor", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const { calls, send } = setupSend();
      const box = await openChat();
      type(box, "birinci");
      await wait(0);
      await act(async () => calls[0].resolve({ ok: false, error: RATE, text: "" }));
      await wait(0);
      fireEvent.click(screen.getByTitle("Otomatik denemeyi iptal et"));
      expect(screen.queryByTestId("chat-rate-retry")).toBeNull();
      await act(async () => {
        vi.advanceTimersByTime(20_000);
      });
      await wait(0);
      expect(send).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });

  // kararlilik-2 R8c: belirti gelmeyen tur için kart; 30 dk'da kendiliğinden
  // durdurma ve cevabın "takıldı" notuyla kalması.
  function captureActivity() {
    let emit: ((requestId: string, activity: unknown) => void) | null = null;
    const cancel = vi.fn(() => Promise.resolve());
    const api = (window as unknown as { api: Record<string, unknown> }).api;
    (window as unknown as { api: unknown }).api = new Proxy(api, {
      get: (target, k: string) => {
        if (k === "onChatActivity")
          return (cb: (requestId: string, activity: unknown) => void) => {
            emit = cb;
            return () => {};
          };
        if (k === "cancelChatMessage") return cancel;
        return (target as Record<string, unknown>)[k];
      }
    });
    return { cancel, emit: (requestId: string, activity: unknown) => emit?.(requestId, activity) };
  }

  it("takılan turda kart çıkıyor; 30 dk'da tur kendiliğinden durduruluyor ve notla kalıyor", async () => {
    const { calls, send } = setupSend();
    const act2 = captureActivity();
    const box = await openChat();
    type(box, "birinci");
    await wait(0);
    const requestId = send.mock.calls[0][0] as string;

    await act(async () => act2.emit(requestId, { phase: "stalled", minutes: 5 }));
    expect(screen.getByTestId("chat-stall").textContent).toMatch(/5 dk'dır ilerleme göstermiyor/);
    expect(act2.cancel).not.toHaveBeenCalled();

    await act(async () => act2.emit(requestId, { phase: "stalled", minutes: 30 }));
    expect(act2.cancel).toHaveBeenCalledWith(requestId);

    await act(async () => calls[0].resolve({ ok: false, cancelled: true, text: "" }));
    await wait(0);
    expect(screen.getByText(/30 dk ilerleme göstermediği için durduruldu/)).toBeTruthy();
  });

  it("şeritten silinebiliyor ya da kutuya geri alınabiliyor", async () => {
    setupSend();
    const box = await openChat();
    type(box, "birinci");
    await wait(0);
    type(box, "ikinci");
    fireEvent.click(screen.getByTitle("Kutuya geri al"));
    expect(box.value).toBe("ikinci");
    expect(screen.queryByTestId("chat-queued")).toBeNull();

    type(box, "ikinci");
    fireEvent.click(screen.getByTitle("Sıradan çıkar"));
    expect(screen.queryByTestId("chat-queued")).toBeNull();
    expect(box.value).toBe("");
  });

  it("diske yazılırken sıradaki taslağa katılıyor", async () => {
    setupSend();
    const box = await openChat();
    type(box, "birinci");
    await wait(0);
    type(box, "ikinci");
    await wait(700);
    const saved = saveChatSessions.mock.calls.at(-1) as unknown as [{ sessions: { id: string; draft: string }[] }];
    expect(saved[0].sessions.find((s) => s.id === "c")?.draft).toBe("ikinci");
  });

  // Kenar çubuğundaki satır noktası: çalışıyor / bitti ama bakılmadı.
  describe("dikkat noktası", () => {
    async function openTwo() {
      renderChatHome();
      await load({ activeId: null, projects: [], sessions: [session("a", "Birinci"), session("b", "İkinci")] });
      fireEvent.click(screen.getByText("Sohbetler"));
      fireEvent.click(rowOf("Birinci"));
      // Gönderim etkin sohbete gidiyor; hangi panelin kutusu olduğu önemsiz.
      return (screen.getAllByPlaceholderText("axet.code'a bir şey sor…") as HTMLTextAreaElement[])[0];
    }
    const dot = (title: string) => rowOf(title).querySelector("[data-attention]")?.getAttribute("data-attention") ?? null;

    it("başka sohbetteyken biten tur 'bakılmadı' bırakıyor, açınca kalkıyor", async () => {
      const { calls } = setupSend();
      const box = await openTwo();
      type(box, "soru");
      await wait(0);
      expect(dot("Birinci")).toBe("working");

      fireEvent.click(rowOf("İkinci"));
      await act(async () => calls[0].resolve({ ok: true, text: "cevap" }));
      await wait(0);
      expect(dot("Birinci")).toBe("unseen");

      fireEvent.click(rowOf("Birinci"));
      await wait(0);
      expect(dot("Birinci")).toBeNull();
    });

    it("açık sohbette biten tur nokta bırakmıyor", async () => {
      const { calls } = setupSend();
      const box = await openTwo();
      type(box, "soru");
      await wait(0);
      await act(async () => calls[0].resolve({ ok: true, text: "cevap" }));
      await wait(0);
      expect(dot("Birinci")).toBeNull();
    });
  });
});

describe("ilk açılış tanıtımı", () => {
  it("yükleme bitmeden yok; hiç sohbet yoksa var, sohbet varsa yok", async () => {
    renderChatHome();
    expect(screen.queryByTestId("chat-onboarding")).toBeNull();
    await load({ activeId: null, projects: [], sessions: [] });
    expect(screen.getByTestId("chat-onboarding")).toBeTruthy();
    cleanup();

    renderChatHome();
    await load({ activeId: null, projects: [], sessions: [session("a", "Birinci")] });
    expect(screen.queryByTestId("chat-onboarding")).toBeNull();
  });
});

// --- Hata/veri-güvenliği düzeltmeleri (Rapor 2 bulguları) ---

// renderChatHome ile aynı yapıyı kullanıyor ama config/workDirRequest parametreli.
// ChatSidebar her zaman dahil: "Sohbetler" grubuna tıklamak ve rowOf() için gerekli.
function renderHome(config: Record<string, unknown> | null = null) {
  return render(
    <LanguageProvider language="tr">
      <ChatStoreProvider pushToast={() => {}}>
        <ChatSidebar
          recentEntries={[]}
          connectivity={{}}
          tierOverrides={{}}
          activeSap={null}
          onOpenSapLauncher={() => {}}
          onQuickConnectSap={() => {}}
        />
        <AxetCodeHome
          active
          config={config as never}
          pushToast={() => {}}
          recentEntries={[]}
          sapChatRequest={null}
          workDirRequest={null}
          activeSap={null}
        />
      </ChatStoreProvider>
    </LanguageProvider>
  );
}

describe("O1 — runPrompt IPC reddi sohbeti kilitlemez", () => {
  it("sendChatMessage reddedilince sohbet pending durumundan çıkıyor", async () => {
    let rejectSend: ((e: Error) => void) | null = null;
    const api = (window as unknown as { api: Record<string, unknown> }).api;
    (window as unknown as { api: unknown }).api = new Proxy(api, {
      get: (target, k: string) =>
        k === "sendChatMessage"
          ? vi.fn(() => new Promise<never>((_, r) => { rejectSend = r; }))
          : (target as Record<string, unknown>)[k],
    });

    renderHome();
    await load({ activeId: null, projects: [], sessions: [session("s1", "Test")] });
    fireEvent.click(screen.getByText("Sohbetler"));
    fireEvent.click(rowOf("Test"));
    const boxes = screen.getAllByPlaceholderText("axet.code'a bir şey sor…") as HTMLTextAreaElement[];
    const box = boxes[0];

    fireEvent.change(box, { target: { value: "soru" } });
    fireEvent.keyDown(box, { key: "Enter" });
    await wait(0);

    // Cevap bekleniyor: "Durdur" düğmesi görünür.
    expect(screen.getAllByTitle("Durdur").length).toBeGreaterThan(0);

    // IPC reddediyor.
    await act(async () => { rejectSend?.(new Error("IPC çöktü")); });
    await wait(0);

    // O1 düzeltmesi: "Durdur" kaybolmalı (pending: false).
    expect(screen.queryByTitle("Durdur")).toBeNull();
  });
});

describe("O2 — wasPending sessionsRef'ten okunuyor", () => {
  it("cevap üretilirken workDirRequest gelince closeChatSession çağrılmıyor", async () => {
    const closeChat = vi.fn(() => Promise.resolve());
    const api = (window as unknown as { api: Record<string, unknown> }).api;
    (window as unknown as { api: unknown }).api = new Proxy(api, {
      get: (target, k: string) => {
        if (k === "closeChatSession") return closeChat;
        // sendChatMessage asla çözülmüyor → sohbet pending kalıyor.
        if (k === "sendChatMessage") return vi.fn(() => new Promise(() => {}));
        return (target as Record<string, unknown>)[k];
      },
    });

    const { rerender } = renderHome();
    await load({ activeId: null, projects: [], sessions: [session("s1", "Test")] });
    fireEvent.click(screen.getByText("Sohbetler"));
    fireEvent.click(rowOf("Test"));
    const boxes = screen.getAllByPlaceholderText("axet.code'a bir şey sor…") as HTMLTextAreaElement[];
    fireEvent.change(boxes[0], { target: { value: "soru" } });
    fireEvent.keyDown(boxes[0], { key: "Enter" });
    await wait(0);
    // Sohbet şu an pending.
    expect(screen.getAllByTitle("Durdur").length).toBeGreaterThan(0);

    // workDirRequest geldi: sohbet pending olduğu için closeChatSession çağrılmamalı.
    rerender(
      <LanguageProvider language="tr">
        <ChatStoreProvider pushToast={() => {}}>
          <ChatSidebar
            recentEntries={[]}
            connectivity={{}}
            tierOverrides={{}}
            activeSap={null}
            onOpenSapLauncher={() => {}}
            onQuickConnectSap={() => {}}
          />
          <AxetCodeHome
            active
            config={null}
            pushToast={() => {}}
            recentEntries={[]}
            sapChatRequest={null}
            workDirRequest={{ dir: "C:/yeni", notice: "Klasör değişti", nonce: 1 }}
            activeSap={null}
          />
        </ChatStoreProvider>
      </LanguageProvider>
    );
    await wait(0);
    // O2 düzeltmesi: pending sohbet için closeChatSession çağrılmamalı.
    expect(closeChat).not.toHaveBeenCalled();
  });
});

describe("O3 — kurtarma config değişince iptal olmuyor", () => {
  it("axetWorkspaceDir değişmeden config yeniden çizilince kurtarma tamamlanıyor", async () => {
    let resolveRecover: ((v: { text: string; finished: boolean }) => void) | null = null;
    const baseApi = (window as unknown as { api: Record<string, unknown> }).api;
    (window as unknown as { api: unknown }).api = new Proxy(baseApi, {
      get: (target, k: string) => {
        if (k === "recoverChatAnswer")
          return vi.fn(() => new Promise<{ text: string; finished: boolean }>(r => { resolveRecover = r; }));
        return (target as Record<string, unknown>)[k];
      },
    });

    const cwdConfig = { axetWorkspaceDir: "C:/ws" };
    const { rerender } = renderHome(cwdConfig);

    // cwd YOK: oturum "Sohbetler" (general) grubuna düşüyor; kurtarma
    // config.axetWorkspaceDir'i kullanarak "C:/ws"'e gidiyor.
    const sess = {
      ...session("r1", "Kurtarılacak"),
      messages: [{ id: "m1", role: "user", content: "bir şey sor", createdAt: T0 }],
    };
    await load({ activeId: null, projects: [], sessions: [sess] });
    // recoverChatAnswer çağrıldı; henüz çözülmedi.

    // Sohbeti önceden seç — kurtarılan mesaj burada görünmeli.
    fireEvent.click(screen.getByText("Sohbetler"));
    fireEvent.click(rowOf("Kurtarılacak"));

    // config nesne kimliği değişiyor, axetWorkspaceDir aynı kalıyor.
    rerender(
      <LanguageProvider language="tr">
        <ChatStoreProvider pushToast={() => {}}>
          <ChatSidebar
            recentEntries={[]}
            connectivity={{}}
            tierOverrides={{}}
            activeSap={null}
            onOpenSapLauncher={() => {}}
            onQuickConnectSap={() => {}}
          />
          <AxetCodeHome
            active
            config={{ axetWorkspaceDir: "C:/ws" } as never}
            pushToast={() => {}}
            recentEntries={[]}
            sapChatRequest={null}
            workDirRequest={null}
            activeSap={null}
          />
        </ChatStoreProvider>
      </LanguageProvider>
    );
    await wait(0);

    // Kurtarma cevabı geliyor.
    await act(async () => { resolveRecover?.({ text: "kurtarıldı", finished: true }); });
    await wait(0);

    // O3 düzeltmesi: kurtarılan metin açık panelde görünmeli.
    expect(screen.queryByText("kurtarıldı")).not.toBeNull();
  });
});

describe("Y4 — kapanışta geçmiş anında kaydediliyor", () => {
  it("window:request-flush alınınca saveChatSessions hemen çağrılıyor ve chatSessionsFlushed iletiliyor", async () => {
    let flushCallback: (() => void) | null = null;
    const chatSessionsFlushed = vi.fn();
    const baseApi = (window as unknown as { api: Record<string, unknown> }).api;
    (window as unknown as { api: unknown }).api = new Proxy(baseApi, {
      get: (target, k: string) => {
        if (k === "onWindowRequestFlush")
          return (cb: () => void) => { flushCallback = cb; return () => {}; };
        if (k === "chatSessionsFlushed") return chatSessionsFlushed;
        return (target as Record<string, unknown>)[k];
      },
    });

    renderHome();
    await load({ activeId: null, projects: [], sessions: [session("s1", "Kaydet")] });
    // Debounce zamanlayıcısını sıfırla.
    saveChatSessions.mockClear();

    // Flush isteği geliyor.
    await act(async () => { flushCallback?.(); });
    await wait(0);

    // Y4 düzeltmesi: saveChatSessions debounce beklemeden çağrılmalı.
    expect(saveChatSessions).toHaveBeenCalledTimes(1);
    // Ve chatSessionsFlushed ana süreçe bildirilmeli.
    expect(chatSessionsFlushed).toHaveBeenCalledTimes(1);
  });
});
