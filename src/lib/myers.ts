/**
 * Satır düzeyinde metin farkı — LCS tabanlı basit diff.
 *
 * İki satır dizisi alır, her satırın durumunu ("equal" | "delete" | "insert")
 * döndürür. Kaynak karşılaştırması (SourceComparePanel) için kullanılır.
 *
 * Karmaşıklık: O(m*n) zaman ve alan — büyük dosyalar için MAX_TOTAL_LINES sınırı
 * aşılınca tüm sol satırlar "delete", sağ satırlar "insert" olarak işaretlenir.
 */

export type DiffType = "equal" | "delete" | "insert";

export interface DiffLine {
  type: DiffType;
  line: string;
  /** 1 tabanlı, `type === "delete"` ise sol sistemdeki satır numarası */
  leftNo?: number;
  /** 1 tabanlı, `type === "insert"` ise sağ sistemdeki satır numarası */
  rightNo?: number;
}

/** LCS tablosu O(m*n) olduğu için üst sınır koyuyoruz */
const MAX_TOTAL_LINES = 4_000;

/**
 * İki satır dizisinin farkını hesaplar.
 * Her öğe bir satır içeriği ve onun durumunu taşır.
 */
export function diffLines(a: string[], b: string[]): DiffLine[] {
  const m = a.length;
  const n = b.length;

  // Çok büyük: LCS yerine doğrudan sil/ekle
  if (m + n > MAX_TOTAL_LINES) {
    const result: DiffLine[] = [];
    for (let i = 0; i < m; i++) result.push({ type: "delete", line: a[i], leftNo: i + 1 });
    for (let j = 0; j < n; j++) result.push({ type: "insert", line: b[j], rightNo: j + 1 });
    return result;
  }

  // LCS DP tablosu
  // dp[i][j] = a[0..i-1] ve b[0..j-1] için LCS uzunluğu
  const dp: Uint16Array[] = new Array(m + 1);
  for (let i = 0; i <= m; i++) {
    dp[i] = new Uint16Array(n + 1);
  }
  for (let i = 1; i <= m; i++) {
    for (let j = 1; j <= n; j++) {
      if (a[i - 1] === b[j - 1]) {
        dp[i][j] = dp[i - 1][j - 1] + 1;
      } else {
        dp[i][j] = dp[i - 1][j] > dp[i][j - 1] ? dp[i - 1][j] : dp[i][j - 1];
      }
    }
  }

  // Geri izleme ile diff oluşturma
  const result: DiffLine[] = [];
  let i = m;
  let j = n;
  let leftNo = m;
  let rightNo = n;

  while (i > 0 || j > 0) {
    if (i > 0 && j > 0 && a[i - 1] === b[j - 1]) {
      result.push({ type: "equal", line: a[i - 1], leftNo, rightNo });
      i--;
      j--;
      leftNo--;
      rightNo--;
    } else if (j > 0 && (i === 0 || dp[i][j - 1] >= dp[i - 1][j])) {
      result.push({ type: "insert", line: b[j - 1], rightNo });
      j--;
      rightNo--;
    } else {
      result.push({ type: "delete", line: a[i - 1], leftNo });
      i--;
      leftNo--;
    }
  }

  return result.reverse();
}

export interface SideBySidePair {
  leftLine: string | null;
  rightLine: string | null;
  leftNo: number | null;
  rightNo: number | null;
  type: "equal" | "changed" | "left-only" | "right-only";
}

/**
 * DiffLine dizisini yan yana görüntüleme için satır çiftlerine dönüştürür.
 * "equal" satırlar her iki tarafta da gösterilir.
 * "delete" sadece sol tarafta, "insert" sadece sağ tarafta gösterilir.
 */
export function buildSideBySide(diff: DiffLine[]): SideBySidePair[] {
  const pairs: SideBySidePair[] = [];
  let i = 0;

  while (i < diff.length) {
    const item = diff[i];
    if (item.type === "equal") {
      pairs.push({
        leftLine: item.line,
        rightLine: item.line,
        leftNo: item.leftNo ?? null,
        rightNo: item.rightNo ?? null,
        type: "equal",
      });
      i++;
    } else {
      // Ardışık "delete" ve "insert" bloklarını eşleştir
      const deletes: DiffLine[] = [];
      const inserts: DiffLine[] = [];
      while (i < diff.length && diff[i].type === "delete") {
        deletes.push(diff[i++]);
      }
      while (i < diff.length && diff[i].type === "insert") {
        inserts.push(diff[i++]);
      }
      const maxLen = Math.max(deletes.length, inserts.length);
      for (let k = 0; k < maxLen; k++) {
        const del = deletes[k];
        const ins = inserts[k];
        if (del && ins) {
          pairs.push({
            leftLine: del.line,
            rightLine: ins.line,
            leftNo: del.leftNo ?? null,
            rightNo: ins.rightNo ?? null,
            type: "changed",
          });
        } else if (del) {
          pairs.push({
            leftLine: del.line,
            rightLine: null,
            leftNo: del.leftNo ?? null,
            rightNo: null,
            type: "left-only",
          });
        } else if (ins) {
          pairs.push({
            leftLine: null,
            rightLine: ins.line,
            leftNo: null,
            rightNo: ins.rightNo ?? null,
            type: "right-only",
          });
        }
      }
    }
  }

  return pairs;
}

/** İki kaynak metni karşılaştırır; fark istatistiklerini de döndürür. */
export function compareSource(
  leftSource: string,
  rightSource: string
): {
  diff: DiffLine[];
  sideBySide: SideBySidePair[];
  same: boolean;
  changedLines: number;
  tooLarge: boolean;
} {
  const a = leftSource.split("\n");
  const b = rightSource.split("\n");
  const tooLarge = a.length + b.length > MAX_TOTAL_LINES;
  const diff = diffLines(a, b);
  const sideBySide = buildSideBySide(diff);
  const changed = diff.filter((d) => d.type !== "equal").length;
  return {
    diff,
    sideBySide,
    same: changed === 0,
    changedLines: changed,
    tooLarge,
  };
}
