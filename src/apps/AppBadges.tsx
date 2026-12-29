import { useT } from "../i18n";
import type { AppDef } from "./catalog";

const BADGE = "inline-flex h-5 items-center rounded px-1.5 text-2xs font-medium";

/** Kart rozetleri: SAP sistemi gerekir / SAP'ye yazar / Belge üretir. Renk yok — lime yalnız seçim. */
export function appBadges(app: AppDef): ("system" | "writes" | "docs")[] {
  const out: ("system" | "writes" | "docs")[] = [];
  if (app.system === "required") out.push("system");
  if (app.writesSap) out.push("writes");
  if (app.outputs.some((o) => o === "docx" || o === "xlsx")) out.push("docs");
  return out;
}

export default function AppBadges({ app }: { app: AppDef }) {
  const t = useT();
  const badges = appBadges(app);
  if (badges.length === 0) return null;
  return (
    <div className="flex flex-wrap gap-1">
      {badges.map((b) => (
        <span
          key={b}
          className={`${BADGE} ${
            b === "writes"
              ? "border border-line text-[var(--status-danger-text)]"
              : "border border-line text-slate-400"
          }`}
        >
          {t(`apps.badge.${b}`)}
        </span>
      ))}
    </div>
  );
}
