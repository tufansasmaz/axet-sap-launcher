// Ayrik surec baslatma hatasi yakalanir (kararlilik-2 R8e).
// Olcum: dinleyicisiz `spawn` hatasi eszamansiz `error` olayi -> uncaughtException.

import { describe, expect, it, vi } from "vitest";
import { spawnDetached } from "../app-electron/main/detachedSpawn";

describe("spawnDetached", () => {
  it("olmayan program: hata bildirilir, surec dusmez", async () => {
    const uncaught = vi.fn();
    process.on("uncaughtException", uncaught);
    try {
      const onError = vi.fn();
      const started = spawnDetached("kesinlikle-olmayan-program-xyz-123", [], { stdio: "ignore", windowsHide: true }, onError);
      expect(started).toBe(true);
      const deadline = Date.now() + 5000;
      while (onError.mock.calls.length === 0 && Date.now() < deadline) await new Promise((r) => setTimeout(r, 50));
      expect(onError).toHaveBeenCalledOnce();
      expect((onError.mock.calls[0][0] as NodeJS.ErrnoException).code).toBe("ENOENT");
      expect(uncaught).not.toHaveBeenCalled();
    } finally {
      process.off("uncaughtException", uncaught);
    }
  });

  it.skip("SAP Logon'da Ac bu yolu kullaniyor (ciplak spawn yok)", () => {
    // sapLogon.ts kaldirildi ("SAP Logon'da Ac" ozelliği kaldırıldı); test artık geçersiz.
  });
});
