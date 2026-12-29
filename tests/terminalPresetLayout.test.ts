// addToGrid ve applyPreset (spec §6.5): dengeli ızgara, hazır yerleşimler.
import { describe, expect, it } from "vitest";
import {
  addToGrid,
  applyPreset,
  assertLayout,
  fromLegacy,
  leafIds,
  type LayoutNode
} from "../app-electron/shared/terminalTree";

const leaf = (paneId: string): LayoutNode => ({ type: "pane", paneId });
const ids = (n: number) => Array.from({ length: n }, (_, i) => `p${i}`);

// ---------------------------------------------------------------------------
// addToGrid
// ---------------------------------------------------------------------------
describe("addToGrid — dengeli ızgara büyüme", () => {
  it("boş ağaca ekleme: tek yaprak", () => {
    const next = addToGrid(null, "a");
    expect(next).toEqual(leaf("a"));
    assertLayout(next, ["a"]);
  });

  it("1 → 2 bölme: row[a, b]", () => {
    const next = addToGrid(leaf("a"), "b");
    assertLayout(next, ["a", "b"]);
    expect(next).toEqual({ type: "split", dir: "row", children: [leaf("a"), leaf("b")], sizes: [0.5, 0.5] });
  });

  it("2 → 3 bölme: row[a, col[b, c]] — asıl kök neden düzeltmesi", () => {
    // Önceki davranış: row[a, row[b, c]] → P2=25% gibi küçülürdü.
    // Yeni davranış: fromLegacy([a, b, c]) → dengeli 3'lü ızgara.
    const start = addToGrid(null, "a");
    const two = addToGrid(start, "b");
    const three = addToGrid(two, "c");
    assertLayout(three, ["a", "b", "c"]);
    expect(three).toEqual(fromLegacy(["a", "b", "c"]));
  });

  it("3 → 4 bölme: dengeli 2×2 ızgara", () => {
    const three = fromLegacy(["a", "b", "c"]);
    const four = addToGrid(three, "d");
    assertLayout(four, ["a", "b", "c", "d"]);
    expect(four).toEqual(fromLegacy(["a", "b", "c", "d"]));
  });

  it("ardışık 5 ekleme: her adımda kurallara uyuyor", () => {
    let layout: LayoutNode | null = null;
    for (let i = 0; i < 5; i++) {
      layout = addToGrid(layout, `p${i}`);
      assertLayout(layout, ids(i + 1));
    }
  });

  it("zincir: fromLegacy ile özdeş sonuç", () => {
    for (let n = 1; n <= 9; n++) {
      const chained = ids(n).reduce<LayoutNode | null>((acc, id) => addToGrid(acc, id), null);
      const direct = fromLegacy(ids(n));
      expect(chained).toEqual(direct);
      assertLayout(chained, ids(n));
    }
  });
});

// ---------------------------------------------------------------------------
// applyPreset
// ---------------------------------------------------------------------------
describe("applyPreset — hazır yerleşim türleri", () => {
  it("0 bölme: null döner", () => {
    expect(applyPreset([], "grid")).toBeNull();
    expect(applyPreset([], "sideBySide")).toBeNull();
  });

  it("1 bölme: her preset tek yaprak döner", () => {
    for (const preset of ["grid", "sideBySide", "topBottom", "focus"] as const) {
      const result = applyPreset(["a"], preset);
      expect(result).toEqual(leaf("a"));
    }
  });

  it("grid: fromLegacy ile aynı", () => {
    for (let n = 2; n <= 6; n++) {
      const result = applyPreset(ids(n), "grid");
      expect(result).toEqual(fromLegacy(ids(n)));
      assertLayout(result, ids(n));
    }
  });

  it("sideBySide: tek row split, eşit paylar", () => {
    const result = applyPreset(["a", "b", "c"], "sideBySide");
    assertLayout(result, ["a", "b", "c"]);
    expect(result).toEqual({
      type: "split",
      dir: "row",
      children: [leaf("a"), leaf("b"), leaf("c")],
      sizes: [1 / 3, 1 / 3, 1 / 3]
    });
  });

  it("topBottom: tek column split, eşit paylar", () => {
    const result = applyPreset(["a", "b"], "topBottom");
    assertLayout(result, ["a", "b"]);
    expect(result).toEqual({
      type: "split",
      dir: "column",
      children: [leaf("a"), leaf("b")],
      sizes: [0.5, 0.5]
    });
  });

  it("focus 2 bölme: row[a(2/3), b(1/3)]", () => {
    const result = applyPreset(["a", "b"], "focus");
    assertLayout(result, ["a", "b"]);
    expect(result).toEqual({
      type: "split",
      dir: "row",
      children: [leaf("a"), leaf("b")],
      sizes: [2 / 3, 1 / 3]
    });
  });

  it("focus 3+ bölme: ilk büyük, geri kalanlar sütun", () => {
    const result = applyPreset(["a", "b", "c"], "focus");
    assertLayout(result, ["a", "b", "c"]);
    expect(result).toEqual({
      type: "split",
      dir: "row",
      children: [
        leaf("a"),
        { type: "split", dir: "column", children: [leaf("b"), leaf("c")], sizes: [0.5, 0.5] }
      ],
      sizes: [2 / 3, 1 / 3]
    });
  });

  it("focus 4 bölme: geri kalanlar sütun halinde", () => {
    const result = applyPreset(["a", "b", "c", "d"], "focus");
    assertLayout(result, ["a", "b", "c", "d"]);
    // Geri kalanlar: b, c, d → column[b, c, d]
    const rest = result?.type === "split" ? result.children[1] : null;
    expect(rest?.type === "split" && rest.dir).toBe("column");
    expect(rest?.type === "split" && leafIds(rest)).toEqual(["b", "c", "d"]);
  });

  it("tüm presetler assertLayout'u geçiyor (2–6 bölme)", () => {
    for (const preset of ["grid", "sideBySide", "topBottom", "focus"] as const) {
      for (let n = 2; n <= 6; n++) {
        const result = applyPreset(ids(n), preset);
        assertLayout(result, ids(n));
      }
    }
  });
});
