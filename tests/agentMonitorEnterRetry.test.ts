// Enter gönderim doğrulaması: motor hazır değilken yazma engeli ve
// Enter yutulmasına karşı yeniden deneme (PROMPT_ENTER_RETRY_MS).
import { describe, expect, it, vi } from "vitest";
import { PROMPT_ENTER_DELAY_MS, PROMPT_ENTER_RETRY_MS, createAgentMonitor } from "../app-electron/main/agentMonitor";
import type { AgentReader } from "../app-electron/main/agentGenericReader";
import type { AgentRegistration, AgentStatus } from "../app-electron/shared/agentTypes";

class FakeReader implements AgentReader {
  current: AgentStatus = { state: "idle", source: "exact", lastActivity: 1 };
  ready = true;
  lines: string[] = [];
  feedOutput() {}
  submitLine(line: string) { this.lines.push(line); }
  poll() {}
  status() { return this.current; }
  engineReady() { return this.ready; }
  dispose() {}
}

const reg = (over: Partial<AgentRegistration> = {}): AgentRegistration => ({
  paneId: "p1",
  ptyId: "t1",
  engine: "claude",
  cwd: "C:\\p",
  command: "claude",
  name: "Ali",
  roleKind: "preset",
  sap: false,
  added: true,
  ...over
});

function harness() {
  const clock = { ms: 1_000_000 };
  const timers: { at: number; fn: () => void }[] = [];
  const readers = new Map<string, FakeReader>();
  const deps = {
    now: () => clock.ms,
    createReader: (r: AgentRegistration) => {
      const reader = new FakeReader();
      readers.set(r.paneId, reader);
      return reader;
    },
    emit: vi.fn(),
    notify: vi.fn(),
    write: vi.fn((_pty: string, _data: string) => true),
    backlog: () => "",
    log: vi.fn(),
    schedule: (fn: () => void, ms: number) => {
      timers.push({ at: clock.ms + ms, fn });
    }
  };
  const monitor = createAgentMonitor(deps);
  const advance = (ms: number) => {
    const target = clock.ms + ms;
    for (;;) {
      const due = timers.filter((t) => t.at <= target).sort((a, b) => a.at - b.at)[0];
      if (!due) break;
      timers.splice(timers.indexOf(due), 1);
      clock.ms = Math.max(clock.ms, due.at);
      due.fn();
    }
    clock.ms = target;
  };
  return { clock, timers, readers, deps, monitor, advance, reader: (id = "p1") => readers.get(id)! };
}

describe("engineReady bekçisi", () => {
  it("motor hazır değilken sendPrompt 'notRunning' döner, metin yazılmaz", () => {
    const h = harness();
    h.monitor.register(reg());
    h.reader().ready = false; // TUI henüz başlamadı
    const result = h.monitor.sendPrompt("p1", "gorev yaz");
    expect(result).toBe("notRunning");
    // Metin PTY'ye yazılmamalı
    expect(h.deps.write).not.toHaveBeenCalled();
  });

  it("motor hazır olunca sendPrompt çalışır", () => {
    const h = harness();
    h.monitor.register(reg());
    h.reader().ready = true;
    const result = h.monitor.sendPrompt("p1", "gorev yaz");
    expect(result).toBe("ok");
    expect(h.deps.write).toHaveBeenCalledWith("t1", "gorev yaz");
  });

  it("hazır-değil → hazır: motor açılınca görev gönderilir", () => {
    const h = harness();
    h.monitor.register(reg());
    h.reader().ready = false;

    // İlk deneme: motor hazır değil
    expect(h.monitor.sendPrompt("p1", "gorev")).toBe("notRunning");
    expect(h.deps.write).not.toHaveBeenCalled();

    // Motor açılıyor
    h.reader().ready = true;

    // İkinci deneme: artık çalışır
    const r2 = h.monitor.sendPrompt("p1", "gorev");
    expect(r2).toBe("ok");
    expect(h.deps.write).toHaveBeenCalledWith("t1", "gorev");
  });
});

describe("Enter yeniden denemesi (PROMPT_ENTER_RETRY_MS)", () => {
  it("Enter'dan sonra motor 'çalışıyor'a geçerse yeniden deneme yok", () => {
    const h = harness();
    h.monitor.register(reg());
    h.reader().ready = true;

    h.monitor.sendPrompt("p1", "gorev");
    // İlk Enter
    h.advance(PROMPT_ENTER_DELAY_MS);
    // Motor "çalışıyor"a geçiyor (Enter ulaştı)
    h.reader().current = { state: "running", source: "exact", lastActivity: h.clock.ms };
    // Yeniden deneme zamanı
    h.advance(PROMPT_ENTER_RETRY_MS);

    // Toplam write çağrısı: "gorev" + "\r" = 2; üçüncü yok
    const writes = h.deps.write.mock.calls.map(([, d]) => d);
    expect(writes.filter((d) => d === "\r")).toHaveLength(1);
  });

  it("Enter'dan sonra motor hâlâ 'idle'ysa bir kez daha Enter gönderilir", () => {
    const h = harness();
    h.monitor.register(reg());
    h.reader().ready = true;
    h.reader().current = { state: "idle", source: "exact", lastActivity: 1 };

    h.monitor.sendPrompt("p1", "gorev");
    // İlk Enter: motor hâlâ idle
    h.advance(PROMPT_ENTER_DELAY_MS);
    // Yeniden deneme: motor hâlâ idle → ikinci Enter
    h.advance(PROMPT_ENTER_RETRY_MS);

    const writes = h.deps.write.mock.calls.map(([, d]) => d);
    // İki adet "\r" gönderilmiş olmalı
    expect(writes.filter((d) => d === "\r")).toHaveLength(2);
  });

  it("arada kullanıcı yazdıysa yeniden Enter gönderilmiyor", () => {
    const h = harness();
    h.monitor.register(reg());
    h.reader().ready = true;

    h.monitor.sendPrompt("p1", "gorev");
    h.advance(PROMPT_ENTER_DELAY_MS);
    // Kullanıcı yeni tuşa basıyor (lastInputAt güncelleniyor)
    h.monitor.onInput("t1", "x");
    // Yeniden deneme: kullanıcı yazdığından Enter gönderilmemeli
    h.advance(PROMPT_ENTER_RETRY_MS);

    const writes = h.deps.write.mock.calls.map(([, d]) => d);
    expect(writes.filter((d) => d === "\r")).toHaveLength(1); // yalnız ilk Enter
  });

  it("bölme kapandıysa yeniden Enter gönderilmiyor", () => {
    const h = harness();
    h.monitor.register(reg());
    h.reader().ready = true;

    h.monitor.sendPrompt("p1", "gorev");
    h.advance(PROMPT_ENTER_DELAY_MS);
    // Bölme kapanıyor
    h.monitor.unregister("p1");
    h.advance(PROMPT_ENTER_RETRY_MS);

    const writes = h.deps.write.mock.calls.map(([, d]) => d);
    expect(writes.filter((d) => d === "\r")).toHaveLength(1);
  });
});
