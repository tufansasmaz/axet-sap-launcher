import { configDefaults, defineConfig } from "vitest/config";

// Vitest bugüne kadar yapılandırmasız çalışıyordu: testlerin tamamı ana süreç
// modülleriydi, düz TypeScript'ti, varsayılanlar yetiyordu.
//
// Bileşen testi iki şey ekliyor:
//
//   - JSX. Vitest kendi başına `tsconfig.web.json`'ı OKUMUYOR, o yüzden
//     `jsx: "react-jsx"` ayarı ona geçmiyordu ve esbuild klasik dönüşümü
//     seçip `React is not defined` diye patlıyordu. Uygulamanın kendisi
//     otomatik dönüşüm kullanıyor (hiçbir bileşen React'i import etmiyor),
//     test de aynısını kullanmak zorunda.
//   - jsdom. YALNIZCA bileşen testlerinde: dosya başındaki
//     `// @vitest-environment jsdom` satırıyla. Genel varsayılan node
//     kalıyor, çünkü ana süreç testlerinin her birine bir tarayıcı ortamı
//     kurmak onları yavaşlatır ve `node:fs` testlerine hiçbir şey katmaz.
export default defineConfig({
  esbuild: { jsx: "automatic" },
  resolve: {
    // lucide-react ESM dizin girişi 1.540 ikon modülünü tek tek yüklüyor;
    // CJS paketi onları bir arada tutuyor ve transform + collect süresini
    // önemli ölçüde düşürüyor (yalnızca test ortamında).
    alias: { "lucide-react": "lucide-react/dist/cjs/lucide-react.js" }
  },
  test: {
    // Yalnızca gerçek test dosyaları — probe'lar ve worktree artıkları karışmasın.
    include: ["tests/**/*.test.{ts,tsx}"],
    // Ajan worktree'leri (.claude/worktrees) depo içinde: testleri ana takıma karışmasın.
    exclude: [...configDefaults.exclude, ".claude/**"],
    // Bellek sınırı (12 çekirdek, ~16 GB, başka ajanlar paralel):
    // varsayılan olarak en çok 2–3 fork, en az 1.
    poolOptions: { forks: { maxForks: 2, minForks: 1 } }
  }
});
