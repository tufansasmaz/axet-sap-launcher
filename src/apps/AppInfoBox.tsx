// Uygulama bilgi kutusu — açılış ekranında formun yanında gösterilir.
//
// Beş bölüm: ne işe yarar, ne zaman kullanılır, ne gerekir (zorunlu alanlar),
// ne üretir (çıktı türleri), SAP'ye dokunur mu.
// Her şey AppDef + infoWhen çeviri anahtarından türetilir; ek veri yok.

import { useT } from "../i18n";
import type { TranslationKey } from "../i18n/tr";
import type { AppDef, OutputKind, SystemNeed } from "./catalog";

/** Çıktı türünü okunabilir etikete çevirir. */
const OUTPUT_KEY: Record<OutputKind, TranslationKey> = {
  docx: "apps.info.output.docx",
  md: "apps.info.output.md",
  html: "apps.info.output.html",
  xlsx: "apps.info.output.xlsx",
  source: "apps.info.output.source"
};

/** SAP erişim durumunu etikete çevirir. */
function sapKey(system: SystemNeed, writesSap: boolean): TranslationKey {
  if (writesSap) return "apps.info.sap.writes";
  if (system === "none") return "apps.info.sap.none";
  if (system === "optional") return "apps.info.sap.optional";
  return "apps.info.sap.reads";
}

interface RowProps {
  label: string;
  children: React.ReactNode;
}

function Row({ label, children }: RowProps) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-2xs font-semibold uppercase tracking-wide text-slate-500">{label}</span>
      <div className="text-xs text-slate-300">{children}</div>
    </div>
  );
}

interface AppInfoBoxProps {
  app: AppDef;
}

/** Uygulamanın ne yaptığını, ne zaman kullanılacağını ve girdileri/çıktıları özetler. */
export function AppInfoBox({ app }: AppInfoBoxProps) {
  const t = useT();

  const requiredFields = app.fields.filter((f) => f.required);
  const anyRequired = app.requireAny;
  const anyRequiredFields = anyRequired ? app.fields.filter((f) => anyRequired.includes(f.id)) : [];

  return (
    <aside
      aria-label={t("apps.info.label.what")}
      className="flex flex-col gap-4 rounded-xl border border-line bg-card/50 p-4"
    >
      <Row label={t("apps.info.label.what")}>
        {t(app.description)}
      </Row>

      <Row label={t("apps.info.label.when")}>
        {t(app.infoWhen)}
      </Row>

      {(requiredFields.length > 0 || anyRequiredFields.length > 0) && (
        <Row label={t("apps.info.label.needs")}>
          <ul className="flex flex-col gap-0.5">
            {requiredFields.map((f) => (
              <li key={f.id} className="flex items-start gap-1.5">
                <span className="mt-px text-[var(--accent-500)]" aria-hidden>•</span>
                <span>{t(f.label)}</span>
              </li>
            ))}
            {anyRequiredFields.length > 0 && (
              <li className="flex items-start gap-1.5 text-slate-400">
                <span className="mt-px" aria-hidden>◦</span>
                <span>{anyRequiredFields.map((f) => t(f.label)).join(" / ")}</span>
              </li>
            )}
          </ul>
        </Row>
      )}

      <Row label={t("apps.info.label.produces")}>
        <div className="flex flex-col gap-0.5">
          <div className="flex flex-wrap gap-1">
            {app.outputs.map((o) => (
              <span
                key={o}
                className="inline-flex items-center rounded-sm border border-line bg-control/60 px-1.5 py-0.5 text-2xs text-slate-300"
              >
                {t(OUTPUT_KEY[o])}
              </span>
            ))}
          </div>
          <span className="text-2xs text-slate-500">{t("apps.info.output.savedTo")}</span>
        </div>
      </Row>

      {app.system !== "none" && (
        <Row label={t("apps.info.label.sap")}>
          <span
            className={
              app.writesSap
                ? "text-[var(--status-warning-text)]"
                : "text-slate-300"
            }
          >
            {t(sapKey(app.system, app.writesSap))}
          </span>
        </Row>
      )}
    </aside>
  );
}
