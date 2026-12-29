/**
 * sapReadTools.ts birim testleri — sahte HTTP sunucusu ile.
 * Gerçek SAP çağrısı YAPILMAZ.
 */

import { describe, it, expect, beforeEach, afterEach } from "vitest";
import { createServer, type Server, type IncomingMessage, type ServerResponse } from "node:http";
import {
  callAdtTool,
  listTransportsForSystem,
  getTransportObjects,
  getObjectSource,
  isSafeTransportNumber,
} from "../app-electron/main/sapReadTools";

// -------------------------------------------------------------------------
// Yardımcı: Sahte ADT HTTP sunucusu
// -------------------------------------------------------------------------

interface FakeRoute {
  toolName: string;
  response: Record<string, unknown>;
  statusCode?: number;
}

function startFakeAdtServer(
  routes: FakeRoute[],
  token: string
): Promise<{ server: Server; port: number }> {
  return new Promise((resolve) => {
    const server = createServer((req: IncomingMessage, res: ServerResponse) => {
      // Yetkilendirme kontrolü
      const auth = req.headers["authorization"] ?? "";
      if (auth !== `Bearer ${token}`) {
        res.writeHead(401);
        res.end(JSON.stringify({ error: "unauthorized" }));
        return;
      }

      // Body oku
      const chunks: Buffer[] = [];
      req.on("data", (c: Buffer) => chunks.push(c));
      req.on("end", () => {
        const url = req.url ?? "";
        // /tool/<toolName> → toolName'i çıkar
        const match = url.match(/^\/tool\/([^?]+)$/);
        if (!match) {
          res.writeHead(404);
          res.end(JSON.stringify({ error: "not found" }));
          return;
        }
        const toolName = match[1];
        const route = routes.find((r) => r.toolName === toolName);
        if (!route) {
          res.writeHead(404);
          res.end(JSON.stringify({ ok: false, error: `tool ${toolName} not found` }));
          return;
        }
        res.writeHead(route.statusCode ?? 200, { "Content-Type": "application/json" });
        res.end(JSON.stringify(route.response));
      });
    });

    server.listen(0, "127.0.0.1", () => {
      const addr = server.address();
      const port = typeof addr === "object" && addr ? addr.port : 0;
      resolve({ server, port });
    });
  });
}

// -------------------------------------------------------------------------
// isSafeTransportNumber
// -------------------------------------------------------------------------
describe("isSafeTransportNumber", () => {
  it("geçerli format: DEVK123456", () => {
    expect(isSafeTransportNumber("DEVK123456")).toBe(true);
  });
  it("geçerli format: TRSK900001", () => {
    // SAP SID 3 karakterdir: TRS + K + 6 rakam = 10 karakter
    expect(isSafeTransportNumber("TRSK900001")).toBe(true);
  });
  it("küçük harf geçersiz", () => {
    expect(isSafeTransportNumber("devk123456")).toBe(false);
  });
  it("çok kısa", () => {
    expect(isSafeTransportNumber("DEV1234")).toBe(false);
  });
  it("SQL enjeksiyon denemesi geçersiz", () => {
    expect(isSafeTransportNumber("DEV' OR '1'='1")).toBe(false);
  });
  it("boş geçersiz", () => {
    expect(isSafeTransportNumber("")).toBe(false);
  });
});

// -------------------------------------------------------------------------
// callAdtTool
// -------------------------------------------------------------------------
describe("callAdtTool", () => {
  let server: Server;
  let port: number;
  const TOKEN = "test-token-abc";

  beforeEach(async () => {
    ({ server, port } = await startFakeAdtServer(
      [{ toolName: "adt_ping", response: { ok: true, pong: true } }],
      TOKEN
    ));
  });

  afterEach(() => {
    server.close();
  });

  it("doğru token ile çağrı başarılı", async () => {
    const res = await callAdtTool(port, TOKEN, "adt_ping", {});
    expect(res.ok).toBe(true);
    expect(res.pong).toBe(true);
  });

  it("yanlış token ile 401 alınca hata fırlatır", async () => {
    await expect(
      callAdtTool(port, "wrong-token", "adt_ping", {})
    ).resolves.toMatchObject({ error: "unauthorized" });
  });

  it("bulunamayan araç 404 döner", async () => {
    const res = await callAdtTool(port, TOKEN, "nonexistent_tool", {});
    expect(res.ok).toBe(false);
  });

  it("sunucu kapalı iken ECONNREFUSED fırlatır", async () => {
    server.close();
    await expect(
      callAdtTool(9, TOKEN, "adt_ping", {}, 500)
    ).rejects.toThrow();
  });
});

// -------------------------------------------------------------------------
// listTransportsForSystem
// -------------------------------------------------------------------------
describe("listTransportsForSystem", () => {
  let server: Server;
  let port: number;
  const TOKEN = "token-123";

  afterEach(() => {
    server?.close();
  });

  it("transport listesini döner ve SQL zenginleştirmesi çalışır", async () => {
    ({ server, port } = await startFakeAdtServer(
      [
        {
          toolName: "adt_list_transports",
          response: {
            ok: true,
            transports: [
              { number: "DEVK123456", description: "Test transport", status: "D" },
            ],
          },
        },
        {
          toolName: "adt_sql",
          response: {
            ok: true,
            columns: ["trkorr", "as4user", "tarssystem"],
            rows: [["DEVK123456", "TESTUSER", "QAS"]],
            total_rows: 1,
          },
        },
      ],
      TOKEN
    ));

    const result = await listTransportsForSystem(port, TOKEN);
    expect(result.ok).toBe(true);
    expect(result.transports).toHaveLength(1);
    expect(result.transports![0].number).toBe("DEVK123456");
    expect(result.transports![0].owner).toBe("TESTUSER");
    expect(result.transports![0].target).toBe("QAS");
  });

  it("boş transport listesi döner", async () => {
    ({ server, port } = await startFakeAdtServer(
      [{ toolName: "adt_list_transports", response: { ok: true, transports: [] } }],
      TOKEN
    ));

    const result = await listTransportsForSystem(port, TOKEN);
    expect(result.ok).toBe(true);
    expect(result.transports).toHaveLength(0);
  });

  it("sunucu kapalı iken serverDown:true döner", async () => {
    // Port 1'e bağlanmaya çalış — kesinlikle ECONNREFUSED
    const result = await listTransportsForSystem(1, TOKEN);
    expect(result.ok).toBe(false);
    expect(result.serverDown).toBe(true);
  });

  it("SQL zenginleştirmesi başarısız olsa bile transport listesi döner", async () => {
    ({ server, port } = await startFakeAdtServer(
      [
        {
          toolName: "adt_list_transports",
          response: {
            ok: true,
            transports: [{ number: "DEVK123456", description: "Test", status: "D" }],
          },
        },
        {
          toolName: "adt_sql",
          response: { ok: false, error: "SQL not allowed" },
        },
      ],
      TOKEN
    ));

    const result = await listTransportsForSystem(port, TOKEN);
    expect(result.ok).toBe(true);
    expect(result.transports).toHaveLength(1);
    // SQL başarısız oldu, owner yok ama liste doluyor
    expect(result.transports![0].owner).toBeUndefined();
  });
});

// -------------------------------------------------------------------------
// getTransportObjects
// -------------------------------------------------------------------------
describe("getTransportObjects", () => {
  let server: Server;
  let port: number;
  const TOKEN = "token-obj";

  afterEach(() => {
    server?.close();
  });

  it("transport nesnelerini getirir", async () => {
    ({ server, port } = await startFakeAdtServer(
      [
        {
          toolName: "adt_sql",
          response: {
            ok: true,
            columns: ["as4user", "tarssystem"],
            rows: [["DEVUSER", "QAS"]],
            total_rows: 1,
          },
        },
      ],
      TOKEN
    ));

    // Sahte sunucu tüm SQL çağrılarına aynı cevabı veriyor
    const result = await getTransportObjects(port, TOKEN, "DEVK123456");
    expect(result.ok).toBe(true);
    expect(result.transport).toBe("DEVK123456");
  });

  it("geçersiz transport numarasında hata döner", async () => {
    ({ server, port } = await startFakeAdtServer([], TOKEN));
    const result = await getTransportObjects(port, TOKEN, "INVALID");
    expect(result.ok).toBe(false);
    expect(result.error).toContain("transport numarası");
  });

  it("sunucu kapalı iken serverDown:true döner", async () => {
    const result = await getTransportObjects(1, TOKEN, "DEVK123456");
    expect(result.ok).toBe(false);
    expect(result.serverDown).toBe(true);
  });
});

// -------------------------------------------------------------------------
// getObjectSource
// -------------------------------------------------------------------------
describe("getObjectSource", () => {
  let server: Server;
  let port: number;
  const TOKEN = "token-src";
  const UUID = "uuid-sys-1";

  afterEach(() => {
    server?.close();
  });

  it("kaynak metnini getirir", async () => {
    ({ server, port } = await startFakeAdtServer(
      [
        {
          toolName: "adt_get_source",
          response: {
            ok: true,
            name: "ZCL_TEST",
            type: "class",
            source: "CLASS zcl_test DEFINITION.\nENDCLASS.",
          },
        },
      ],
      TOKEN
    ));

    const result = await getObjectSource(port, TOKEN, UUID, "ZCL_TEST", "class");
    expect(result.ok).toBe(true);
    expect(result.systemUuid).toBe(UUID);
    // Kaynak sunucudan geldiği gibi (küçük harf) tutulur
    expect(result.source).toContain("zcl_test");
    // Token sonuçta YOKTUR
    expect(JSON.stringify(result)).not.toContain(TOKEN);
  });

  it("nesne yoksa missing:true döner", async () => {
    ({ server, port } = await startFakeAdtServer(
      [
        {
          toolName: "adt_get_source",
          response: { ok: false, error: "404 not found" },
        },
      ],
      TOKEN
    ));

    const result = await getObjectSource(port, TOKEN, UUID, "ZCL_NONEXISTENT", "class");
    expect(result.ok).toBe(false);
    expect(result.missing).toBe(true);
  });

  it("sunucu kapalı iken serverDown:true döner", async () => {
    const result = await getObjectSource(1, TOKEN, UUID, "ZCL_TEST", "class");
    expect(result.ok).toBe(false);
    expect(result.serverDown).toBe(true);
  });
});
