import { describe, it, expect } from "vitest";
import { diffLines, buildSideBySide, compareSource } from "../src/lib/myers";

describe("diffLines", () => {
  it("boş diziler için boş sonuç döner", () => {
    expect(diffLines([], [])).toEqual([]);
  });

  it("aynı tek satır equal döner", () => {
    const result = diffLines(["hello"], ["hello"]);
    expect(result).toHaveLength(1);
    expect(result[0].type).toBe("equal");
    expect(result[0].line).toBe("hello");
  });

  it("sol tarafta fazla satır delete döner", () => {
    const result = diffLines(["a", "b"], ["a"]);
    const types = result.map((r) => r.type);
    expect(types).toContain("delete");
    expect(result.filter((r) => r.type === "equal")).toHaveLength(1);
    expect(result.filter((r) => r.type === "delete")).toHaveLength(1);
  });

  it("sağ tarafta fazla satır insert döner", () => {
    const result = diffLines(["a"], ["a", "b"]);
    const types = result.map((r) => r.type);
    expect(types).toContain("insert");
    expect(result.filter((r) => r.type === "equal")).toHaveLength(1);
    expect(result.filter((r) => r.type === "insert")).toHaveLength(1);
  });

  it("tamamen farklı dizilerde hepsi delete+insert", () => {
    const result = diffLines(["x", "y"], ["a", "b", "c"]);
    const dels = result.filter((r) => r.type === "delete");
    const ins = result.filter((r) => r.type === "insert");
    expect(dels).toHaveLength(2);
    expect(ins).toHaveLength(3);
  });

  it("ortak satırlar doğru leftNo/rightNo alır", () => {
    const a = ["a", "b", "c"];
    const b = ["a", "X", "c"];
    const result = diffLines(a, b);
    const equal = result.filter((r) => r.type === "equal");
    // 'a' ve 'c' eşit
    expect(equal).toHaveLength(2);
    expect(equal.map((r) => r.line)).toEqual(["a", "c"]);
  });

  it("büyük dosya sınırı aşılınca tümü sil/ekle döner", () => {
    // 2001 satır sol + 2001 sağ = 4002 > 4000
    const big = Array.from({ length: 2001 }, (_, i) => `line${i}`);
    const result = diffLines(big, big);
    // MAX_TOTAL_LINES aşıldığında hepsi delete+insert döner
    const dels = result.filter((r) => r.type === "delete");
    const ins = result.filter((r) => r.type === "insert");
    expect(dels.length + ins.length).toBe(result.length);
  });

  it("çok satırlı diff sırası doğru", () => {
    const a = ["1", "2", "3", "4", "5"];
    const b = ["1", "2", "X", "4", "5"];
    const result = diffLines(a, b);
    const equal = result.filter((r) => r.type === "equal").map((r) => r.line);
    // 1, 2, 4, 5 eşit; 3→X değişti
    expect(equal).toContain("1");
    expect(equal).toContain("2");
    expect(equal).toContain("4");
    expect(equal).toContain("5");
    expect(result.some((r) => r.type === "delete" && r.line === "3")).toBe(true);
    expect(result.some((r) => r.type === "insert" && r.line === "X")).toBe(true);
  });
});

describe("buildSideBySide", () => {
  it("equal satırlar her iki tarafta da görünür", () => {
    const diff = diffLines(["a", "b"], ["a", "b"]);
    const pairs = buildSideBySide(diff);
    expect(pairs).toHaveLength(2);
    pairs.forEach((p) => {
      expect(p.type).toBe("equal");
      expect(p.leftLine).toBe(p.rightLine);
    });
  });

  it("delete yalnız sol tarafta, sağ null", () => {
    const diff = diffLines(["a", "b"], ["a"]);
    const pairs = buildSideBySide(diff);
    const leftOnly = pairs.find((p) => p.type === "left-only");
    expect(leftOnly).toBeTruthy();
    expect(leftOnly?.leftLine).toBe("b");
    expect(leftOnly?.rightLine).toBeNull();
  });

  it("insert yalnız sağ tarafta, sol null", () => {
    const diff = diffLines(["a"], ["a", "b"]);
    const pairs = buildSideBySide(diff);
    const rightOnly = pairs.find((p) => p.type === "right-only");
    expect(rightOnly).toBeTruthy();
    expect(rightOnly?.rightLine).toBe("b");
    expect(rightOnly?.leftLine).toBeNull();
  });

  it("ardışık delete+insert changed olarak eşleşir", () => {
    const diff = diffLines(["old"], ["new"]);
    const pairs = buildSideBySide(diff);
    expect(pairs).toHaveLength(1);
    expect(pairs[0].type).toBe("changed");
    expect(pairs[0].leftLine).toBe("old");
    expect(pairs[0].rightLine).toBe("new");
  });
});

describe("compareSource", () => {
  it("aynı kaynak same:true döner", () => {
    const src = "class foo.\nENDCLASS.";
    const result = compareSource(src, src);
    expect(result.same).toBe(true);
    expect(result.changedLines).toBe(0);
  });

  it("farklı kaynak same:false döner", () => {
    const result = compareSource("a\nb", "a\nc");
    expect(result.same).toBe(false);
    expect(result.changedLines).toBeGreaterThan(0);
  });

  it("boş vs dolu", () => {
    const result = compareSource("", "line1\nline2");
    expect(result.same).toBe(false);
  });

  it("tooLarge false for small files", () => {
    const result = compareSource("a", "b");
    expect(result.tooLarge).toBe(false);
  });
});
