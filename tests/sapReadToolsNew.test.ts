/**
 * sapReadTools.ts — yeni işlevler için birim testleri.
 * Sahte HTTP sunucusu ile çalışır; gerçek SAP çağrısı YAPILMAZ.
 */

import { describe, it, expect, afterEach } from "vitest";
import { createServer, type Server } from "node:http";
import type { IncomingMessage, ServerResponse } from "node:http";
import {
  isSafeObjectName,
  isSafePackageName,
  isSafeSearchQuery,
  getRecentDumps,
  getRecentCancelledJobs,
  listPackage,
  searchObjects,
  getWhereUsed,
  getRevisions,
  getSingleObjectSource,
} from "../app-electron/main/sapReadTools";

// -------------------------------------------------------------------------
// Yardımcı: Sahte ADT HTTP sunucusu
// -------------------------------------------------------------------------

interface FakeRoute {
  toolName: string;
  response: Record<string, unknown>;
  statusCode?: number;
}

function startFakeServer(
  routes: FakeRoute[],
  token: string
): Promise<{ server: Server; port: number }> {
  return new Promise((resolve) => {
    const server = createServer((req: IncomingMessage, res: ServerResponse) => {
      const auth = req.headers["authorization"] ?? "";
      if (auth !== `Bearer ${token}`) {
        res.writeHead(401);
        res.end(JSON.stringify({ error: "unauthorized" }));
        return;
      }
      const chunks: Buffer[] = [];
      req.on("data", (c: Buffer) => chunks.push(c));
      req.on("end", () => {
        const url = req.url ?? "";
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
          res.end(JSON.stringify({ ok: false, error: `${toolName} not found` }));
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
// Doğrulama işlevleri
// -------------------------------------------------------------------------

describe("isSafeObjectName", () => {
  it("Z ile başlayan geçerli nesne adı", () => {
    expect(isSafeObjectName("ZCL_MY_CLASS")).toBe(true);
  });
  it("rakamla başlayan geçerli (basamak ilk karakter sınıfında var)", () => {
    // SAP nesne adları rakamla başlayabilir; regex [A-Z0-9_$/] içeriyor
    expect(isSafeObjectName("1CLASS")).toBe(true);
  });
  it("tırnak içeren SQL enjeksiyonu geçersiz", () => {
    expect(isSafeObjectName("ZCL' OR '1'='1")).toBe(false);
  });
  it("boşluk içeren geçersiz", () => {
    expect(isSafeObjectName("ZCL TEST")).toBe(false);
  });
  it("boş dize geçersiz", () => {
    expect(isSafeObjectName("")).toBe(false);
  });
  it("çok uzun (61 karakter) geçersiz", () => {
    expect(isSafeObjectName("Z" + "A".repeat(60))).toBe(false);
  });
  it("60 karakter geçerli", () => {
    expect(isSafeObjectName("Z" + "A".repeat(59))).toBe(true);
  });
});

describe("isSafePackageName", () => {
  it("Z ile başlayan paket geçerli", () => {
    expect(isSafePackageName("ZPACK")).toBe(true);
  });
  it("küçük harf geçerli (toUpperCase yapılıyor)", () => {
    // isSafePackageName toUpperCase() uygular, dolayısıyla küçük harf geçerli
    expect(isSafePackageName("zpack")).toBe(true);
  });
  it("boşluk içeren geçersiz", () => {
    expect(isSafePackageName("Z PACK")).toBe(false);
  });
  it("rakamla başlayan geçersiz (paket için [A-Z$] zorunlu)", () => {
    expect(isSafePackageName("1PACK")).toBe(false);
  });
  it("31 karakter geçersiz", () => {
    expect(isSafePackageName("Z" + "A".repeat(30))).toBe(false);
  });
  it("$ ile başlayan yerel paket geçerli", () => {
    expect(isSafePackageName("$TMP")).toBe(true);
  });
});

describe("isSafeSearchQuery", () => {
  it("joker ile arama geçerli", () => {
    expect(isSafeSearchQuery("ZCL_*")).toBe(true);
  });
  it("tırnak içeren geçersiz", () => {
    expect(isSafeSearchQuery("Z' DROP")).toBe(false);
  });
  it("boşluk içeren geçersiz", () => {
    expect(isSafeSearchQuery("ZCL TEST")).toBe(false);
  });
});

// -------------------------------------------------------------------------
// getRecentDumps
// -------------------------------------------------------------------------

describe("getRecentDumps", () => {
  let server: Server;
  let port: number;
  const TOKEN = "tok-dump";

  afterEach(() => server?.close());

  it("dump listesini döner; kullanıcı ve değer alanları atılır", async () => {
    ({ server, port } = await startFakeServer(
      [
        {
          toolName: "adt_dumps",
          response: {
            ok: true,
            dumps: [
              {
                title: "SYNTAX_ERROR",
                date: "2026-12-28",
                user: "TESTUSER",          // → atılmalı
                stack: "sensitive_data",   // → atılmalı
                uri: "/sap/bc/adt/runtime/dumps/1",
                categories: ["ABAP"],
              },
            ],
          },
        },
      ],
      TOKEN
    ));

    const result = await getRecentDumps(port, TOKEN);
    expect(result.ok).toBe(true);
    expect(result.dumps).toHaveLength(1);
    expect(result.dumps![0].title).toBe("SYNTAX_ERROR");
    expect(result.dumps![0].date).toBe("2026-12-28");
    expect(result.dumps![0].uri).toBe("/sap/bc/adt/runtime/dumps/1");
    // kullanıcı adı ve stack sonuçta yok
    const json = JSON.stringify(result);
    expect(json).not.toContain("TESTUSER");
    expect(json).not.toContain("sensitive_data");
  });

  it("sunucu kapalı iken serverDown:true döner", async () => {
    const result = await getRecentDumps(1, TOKEN);
    expect(result.ok).toBe(false);
    expect(result.serverDown).toBe(true);
  });

  it("adt_dumps hata döndürdüğünde ok:false döner", async () => {
    ({ server, port } = await startFakeServer(
      [{ toolName: "adt_dumps", response: { ok: false, error: "yetersiz yetki" } }],
      TOKEN
    ));
    const result = await getRecentDumps(port, TOKEN);
    expect(result.ok).toBe(false);
  });
});

// -------------------------------------------------------------------------
// getRecentCancelledJobs
// -------------------------------------------------------------------------

describe("getRecentCancelledJobs", () => {
  let server: Server;
  let port: number;
  const TOKEN = "tok-jobs";

  afterEach(() => server?.close());

  it("iptal edilen job listesini döner; kullanıcı adı yok", async () => {
    ({ server, port } = await startFakeServer(
      [
        {
          toolName: "adt_sql",
          response: {
            ok: true,
            columns: ["jobname", "strtdate", "strttime"],
            rows: [["ZTEST_JOB", "20261228", "120000"]],
            total_rows: 1,
          },
        },
      ],
      TOKEN
    ));

    const result = await getRecentCancelledJobs(port, TOKEN);
    expect(result.ok).toBe(true);
    expect(result.jobs).toHaveLength(1);
    expect(result.jobs![0].jobname).toBe("ZTEST_JOB");
    expect(result.jobs![0].startDate).toBe("20261228");
    expect(result.jobs![0].startTime).toBe("120000");
    // Kullanıcı adı yok
    expect(JSON.stringify(result)).not.toContain("sdluname");
  });

  it("sunucu kapalı iken serverDown:true döner", async () => {
    const result = await getRecentCancelledJobs(1, TOKEN);
    expect(result.ok).toBe(false);
    expect(result.serverDown).toBe(true);
  });
});

// -------------------------------------------------------------------------
// listPackage
// -------------------------------------------------------------------------

describe("listPackage", () => {
  let server: Server;
  let port: number;
  const TOKEN = "tok-pkg";

  afterEach(() => server?.close());

  it("paket nesne listesini döner", async () => {
    ({ server, port } = await startFakeServer(
      [
        {
          toolName: "adt_list_package",
          response: {
            ok: true,
            package: "ZPACK",
            count: 2,
            objects: [
              { name: "ZCL_TEST", type: "CLAS", description: "Test sınıfı" },
              { name: "ZPROG", type: "PROG", description: "Test programı" },
            ],
          },
        },
      ],
      TOKEN
    ));

    const result = await listPackage(port, TOKEN, "ZPACK");
    expect(result.ok).toBe(true);
    expect(result.objects).toHaveLength(2);
    expect(result.objects![0].name).toBe("ZCL_TEST");
    expect(result.objects![0].type).toBe("CLAS");
  });

  it("geçersiz paket adı ile hata döner, sunucuya gitmez", async () => {
    ({ server, port } = await startFakeServer([], TOKEN));
    const result = await listPackage(port, TOKEN, "paket adı geçersiz!");
    expect(result.ok).toBe(false);
    expect(result.error).toContain("paket adı");
  });

  it("sunucu kapalı iken serverDown:true döner", async () => {
    const result = await listPackage(1, TOKEN, "ZPACK");
    expect(result.ok).toBe(false);
    expect(result.serverDown).toBe(true);
  });
});

// -------------------------------------------------------------------------
// searchObjects
// -------------------------------------------------------------------------

describe("searchObjects", () => {
  let server: Server;
  let port: number;
  const TOKEN = "tok-search";

  afterEach(() => server?.close());

  it("arama sonuçlarını döner", async () => {
    ({ server, port } = await startFakeServer(
      [
        {
          toolName: "adt_search",
          response: {
            ok: true,
            count: 1,
            objects: [{ name: "ZCL_MY_CLASS", type: "CLAS", description: "My class" }],
          },
        },
      ],
      TOKEN
    ));

    const result = await searchObjects(port, TOKEN, "ZCL_*");
    expect(result.ok).toBe(true);
    expect(result.objects).toHaveLength(1);
    expect(result.objects![0].name).toBe("ZCL_MY_CLASS");
  });

  it("geçersiz sorgu ile hata döner, sunucuya gitmez", async () => {
    ({ server, port } = await startFakeServer([], TOKEN));
    const result = await searchObjects(port, TOKEN, "z' OR 1=1");
    expect(result.ok).toBe(false);
    expect(result.error).toContain("arama sorgusu");
  });

  it("sunucu kapalı iken serverDown:true döner", async () => {
    const result = await searchObjects(1, TOKEN, "ZCL_*");
    expect(result.ok).toBe(false);
    expect(result.serverDown).toBe(true);
  });
});

// -------------------------------------------------------------------------
// getWhereUsed
// -------------------------------------------------------------------------

describe("getWhereUsed", () => {
  let server: Server;
  let port: number;
  const TOKEN = "tok-wu";

  afterEach(() => server?.close());

  it("kullanım yerlerini döner", async () => {
    ({ server, port } = await startFakeServer(
      [
        {
          toolName: "adt_where_used",
          response: {
            ok: true,
            usages: [{ name: "ZPROG", type: "PROG", description: "Kullanan program" }],
          },
        },
      ],
      TOKEN
    ));

    const result = await getWhereUsed(port, TOKEN, "ZCL_TEST", "class");
    expect(result.ok).toBe(true);
    expect(result.usages).toHaveLength(1);
    expect(result.usages![0].name).toBe("ZPROG");
  });

  it("geçersiz nesne adı ile hata döner", async () => {
    ({ server, port } = await startFakeServer([], TOKEN));
    const result = await getWhereUsed(port, TOKEN, "GEÇERSIZ ADI!", "class");
    expect(result.ok).toBe(false);
  });
});

// -------------------------------------------------------------------------
// getRevisions
// -------------------------------------------------------------------------

describe("getRevisions", () => {
  let server: Server;
  let port: number;
  const TOKEN = "tok-rev";

  afterEach(() => server?.close());

  it("sürüm geçmişini döner", async () => {
    ({ server, port } = await startFakeServer(
      [
        {
          toolName: "adt_revisions",
          response: {
            ok: true,
            revisions: [
              {
                date: "2026-12-28T10:00:00Z",
                version: "v3",
                versionTitle: "İkinci düzeltme",
              },
            ],
          },
        },
      ],
      TOKEN
    ));

    const result = await getRevisions(port, TOKEN, "ZCL_TEST", "class");
    expect(result.ok).toBe(true);
    expect(result.revisions).toHaveLength(1);
    expect(result.revisions![0].date).toBe("2026-12-28T10:00:00Z");
    expect(result.revisions![0].version).toBe("v3");
  });

  it("sunucu kapalı iken serverDown:true döner", async () => {
    const result = await getRevisions(1, TOKEN, "ZCL_TEST", "class");
    expect(result.ok).toBe(false);
    expect(result.serverDown).toBe(true);
  });
});

// -------------------------------------------------------------------------
// getSingleObjectSource
// -------------------------------------------------------------------------

describe("getSingleObjectSource", () => {
  let server: Server;
  let port: number;
  const TOKEN = "tok-src2";

  afterEach(() => server?.close());

  it("kaynak metnini döner; token sonuçta yok", async () => {
    ({ server, port } = await startFakeServer(
      [
        {
          toolName: "adt_get_source",
          response: { ok: true, source: "CLASS zcl_test DEFINITION.\nENDCLASS." },
        },
      ],
      TOKEN
    ));

    const result = await getSingleObjectSource(port, TOKEN, "ZCL_TEST", "class");
    expect(result.ok).toBe(true);
    expect(result.source).toContain("zcl_test");
    expect(JSON.stringify(result)).not.toContain(TOKEN);
  });

  it("geçersiz nesne adı ile hata döner, sunucuya gitmez", async () => {
    ({ server, port } = await startFakeServer([], TOKEN));
    const result = await getSingleObjectSource(port, TOKEN, "GEÇERSIZ ADI!", "class");
    expect(result.ok).toBe(false);
    expect(result.error).toContain("nesne adı");
  });

  it("nesne yoksa missing:true döner", async () => {
    ({ server, port } = await startFakeServer(
      [
        {
          toolName: "adt_get_source",
          response: { ok: false, error: "404 not found" },
        },
      ],
      TOKEN
    ));
    const result = await getSingleObjectSource(port, TOKEN, "ZCL_NONEXISTENT", "class");
    expect(result.ok).toBe(false);
    expect(result.missing).toBe(true);
  });
});
