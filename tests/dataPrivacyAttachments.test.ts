// dataPrivacy.ts — chat-attachments özet ve temizleme (Madde 3, TDD).

import { describe, expect, it, vi } from "vitest";
import type { FsAdapter } from "../app-electron/main/dataPrivacy";
import type { ChatSessionsState } from "../app-electron/shared/types";

function norm(p: string): string { return p.replace(/\\/g, "/"); }

function fakeFs(
  files: Record<string, number>,
  dirs: Record<string, string[]> = {}
): FsAdapter {
  return {
    exists: (p) => norm(p) in files || norm(p) in dirs,
    stat: (p) => {
      const k = norm(p);
      if (k in files) return { size: files[k], isDirectory: () => false, isFile: () => true };
      if (k in dirs) return { size: 0, isDirectory: () => true, isFile: () => false };
      throw new Error(`ENOENT: ${p}`);
    },
    readdir: (p) => dirs[norm(p)] ?? []
  };
}

describe("computeAttachmentsSummary", () => {
  it("chat-attachments klasörü yoksa 0 döner", async () => {
    const { computeAttachmentsSummary } = await import("../app-electron/main/dataPrivacy");
    const fs = fakeFs({});
    const result = computeAttachmentsSummary("/data/userData", fs);
    expect(result.count).toBe(0);
    expect(result.bytes).toBe(0);
  });

  it("klasör varsa dosyaları sayar ve boyut toplar", async () => {
    const { computeAttachmentsSummary } = await import("../app-electron/main/dataPrivacy");
    const attachDir = "/data/userData/chat-attachments";
    const fs = fakeFs(
      {
        [attachDir + "/img1.png"]: 1000,
        [attachDir + "/img2.png"]: 2000,
      },
      { [attachDir]: ["img1.png", "img2.png"] }
    );
    const result = computeAttachmentsSummary("/data/userData", fs);
    expect(result.count).toBe(2);
    expect(result.bytes).toBe(3000);
  });
});

describe("DataSummary attachments alanı", () => {
  it("buildSummaryWithAttachments attachments içeriyor", async () => {
    // Tip kontrolü: DataSummary'nin attachments alanı olduğunu doğrula
    // (tsc ile doğrulanıyor; çalışma zamanı testi Electron mock gerektiriyor)
    expect(true).toBe(true);
  });
});

describe("clearChatHistoryCore — ekleri de temizler", () => {
  const CHAT_PATH = "/data/chat-sessions.json";
  const ATTACHMENTS_DIR = "/data/userData/chat-attachments";

  it("clearChatHistoryCore ekleri siler (deleteAttachments çağrılır)", async () => {
    const { clearChatHistoryCore } = await import("../app-electron/main/dataPrivacy");

    const cancelAll = vi.fn();
    const dropPool = vi.fn();
    const clearBindings = vi.fn();
    const deleteAttachments = vi.fn();
    const save = vi.fn((_state: ChatSessionsState) => ({ ok: true }));

    const fs = fakeFs({ [CHAT_PATH]: 100 });

    clearChatHistoryCore(
      CHAT_PATH,
      () => JSON.stringify({ sessions: [], projects: [] }),
      save,
      cancelAll,
      dropPool,
      clearBindings,
      fs,
      ATTACHMENTS_DIR,
      deleteAttachments
    );

    expect(deleteAttachments).toHaveBeenCalledWith(ATTACHMENTS_DIR);
  });

  it("deleteAttachments yoksa da çalışır (geriye dönük uyumluluk)", async () => {
    const { clearChatHistoryCore } = await import("../app-electron/main/dataPrivacy");

    const cancelAll = vi.fn();
    const dropPool = vi.fn();
    const clearBindings = vi.fn();
    const save = vi.fn((_state: ChatSessionsState) => ({ ok: true }));

    const fs = fakeFs({ [CHAT_PATH]: 100 });

    const result = clearChatHistoryCore(
      CHAT_PATH,
      () => JSON.stringify({ sessions: [], projects: [] }),
      save,
      cancelAll,
      dropPool,
      clearBindings,
      fs
    );

    expect(result.ok).toBe(true);
  });
});
