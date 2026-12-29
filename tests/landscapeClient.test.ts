// Landscape XML'den client otomatik dolgu (Item 2).
// TDD: once basarisiz, implementasyon sonrasi gece.
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { getServiceCredentials } from "../app-electron/main/sapLandscape";

let tmpDir: string;
let xmlPath: string;

beforeEach(() => {
  tmpDir = mkdtempSync(path.join(os.tmpdir(), "axet-landscape-test-"));
  xmlPath = path.join(tmpDir, "SAPUILandscape.xml");
});

afterEach(() => {
  try {
    rmSync(tmpDir, { recursive: true, force: true });
  } catch {}
});

describe("Landscape client otomatik dolgu (Item 2)", () => {
  it("XML'deki client='800' getServiceCredentials'a yansir", async () => {
    writeFileSync(
      xmlPath,
      `<?xml version="1.0" encoding="UTF-8"?>
<Landscape>
  <Services>
    <Service uuid="svc-001" name="S4H Dev" systemid="S4H" type="SAPGUI"
             server="s4h.example.com:3200" client="800">
      <Memo>testuser
testpass</Memo>
    </Service>
  </Services>
  <Workspaces>
    <Workspace name="Acme">
      <Item uuid="item-001" serviceid="svc-001"/>
    </Workspace>
  </Workspaces>
</Landscape>`,
      "utf-8"
    );

    const creds = await getServiceCredentials("svc-001", xmlPath);
    expect(creds.client).toBe("800");
  });

  it("client yoksa null veya undefined doniyor", async () => {
    writeFileSync(
      xmlPath,
      `<?xml version="1.0" encoding="UTF-8"?>
<Landscape>
  <Services>
    <Service uuid="svc-002" name="S4D Dev" systemid="S4D" type="SAPGUI"
             server="s4d.example.com:3200">
      <Memo>user2</Memo>
    </Service>
  </Services>
</Landscape>`,
      "utf-8"
    );

    const creds = await getServiceCredentials("svc-002", xmlPath);
    expect(creds.client == null || creds.client === "").toBe(true);
  });

  it("resolveCredentialDefaults landscape client'i fallback olarak kullaniyor (kaynak metni denetimi)", async () => {
    const { readFileSync } = await import("node:fs");
    const src = readFileSync(
      path.join(__dirname, "..", "app-electron", "main", "ipc", "landscapeIpc.ts"),
      "utf-8"
    );
    // client: last?.client ?? memo.client ?? ""  veya benzeri bir patern
    expect(src).toMatch(/last\?\.client\s*\?\?\s*memo\.client/);
  });
});
