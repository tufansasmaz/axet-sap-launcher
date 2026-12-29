/**
 * SourceComparePanel — iki bağlı sistemdeki bir nesnenin kaynağını karşılaştırır.
 *
 * Salt okunur: yalnız adt_get_source çağrısı yapılır.
 * Her sistem kendi ADT sunucusundan, kendi jetonuyla okunur (main process'te).
 * Fark hesabı (myers.ts) renderer'da yapılır — kaynaklar main'den gelir ama
 * renderer'a jeton asla gitmez.
 * PII: tablo içeriği DEĞİL, yalnız kaynak/yapı.
 */

import { useState } from "react";
import { GitCompare } from "lucide-react";
import { useT } from "../i18n";
import { PANEL_TITLE, btn } from "../ui/buttons";
import { usePersistentCollapse } from "../ui/SectionToggle";
import { compareSource } from "../lib/myers";
import type { CompareSourceParams } from "../../app-electron/shared/sapReadTypes";
import type { ActiveSapContext } from "../../app-electron/shared/types";
import { ChevronRight, ChevronDown } from "lucide-react";

type ObjTypeId = "class" | "program" | "function" | "cds" | "table";

interface ObjTypeOption {
  id: ObjTypeId;
  labelKey: string;
  adtType: string;
}

const OBJ_TYPES: ObjTypeOption[] = [
  { id: "class",    labelKey: "sourceCompare.objectTypeClass",    adtType: "class" },
  { id: "program",  labelKey: "sourceCompare.objectTypeProgram",  adtType: "program" },
  { id: "function", labelKey: "sourceCompare.objectTypeFunction", adtType: "function" },
  { id: "cds",      labelKey: "sourceCompare.objectTypeCds",      adtType: "cds" },
  { id: "table",    labelKey: "sourceCompare.objectTypeTable",    adtType: "table" },
];

const CLASS_INCLUDES = [
  { value: "",                label: "sourceCompare.includeAll" },
  { value: "main",            label: "sourceCompare.includeMain" },
  { value: "definitions",     label: "sourceCompare.includeDefinitions" },
  { value: "implementations", label: "sourceCompare.includeImplementations" },
  { value: "testclasses",     label: "sourceCompare.includeTestclasses" },
] as const;

const MAX_DISPLAY_LINES = 3_000;

interface DiffViewProps {
  left: string;
  right: string;
  leftLabel: string;
  rightLabel: string;
}

function DiffView({ left, right, leftLabel, rightLabel }: DiffViewProps) {
  const t = useT();
  const leftLines = left.split("\n");
  const rightLines = right.split("\n");

  // Görüntüleme için kırp
  const leftTrunc = leftLines.slice(0, MAX_DISPLAY_LINES);
  const rightTrunc = rightLines.slice(0, MAX_DISPLAY_LINES);
  const wasTruncated = leftLines.length > MAX_DISPLAY_LINES || rightLines.length > MAX_DISPLAY_LINES;

  const { sideBySide, same, changedLines, tooLarge } = compareSource(
    leftTrunc.join("\n"),
    rightTrunc.join("\n")
  );

  return (
    <div>
      {/* Özet */}
      <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
        {same ? (
          <span className="rounded bg-emerald-900/40 px-2 py-0.5 text-emerald-300">
            {t("sourceCompare.same")}
          </span>
        ) : (
          <span className="rounded bg-amber-900/40 px-2 py-0.5 text-amber-300">
            {t("sourceCompare.different", { n: String(changedLines) })}
          </span>
        )}
        {tooLarge && (
          <span className="text-amber-400">
            {t("sourceCompare.tooLarge", {
              n: String(leftLines.length + rightLines.length),
              max: String(MAX_DISPLAY_LINES * 2),
            })}
          </span>
        )}
        {wasTruncated && !tooLarge && (
          <span className="text-slate-400">
            {t("sourceCompare.linesShown", { n: String(leftTrunc.length + rightTrunc.length) })}
          </span>
        )}
      </div>

      {/* Yan yana diff tablosu */}
      {!same && (
        <div className="overflow-auto rounded border border-line/40">
          <table className="min-w-full border-collapse text-[11px] font-mono">
            <thead>
              <tr className="border-b border-line/40 bg-slate-800">
                <th className="px-2 py-1 text-left font-medium text-slate-300" colSpan={2}>
                  {leftLabel}
                </th>
                <th className="border-l border-line/40 px-2 py-1 text-left font-medium text-slate-300" colSpan={2}>
                  {rightLabel}
                </th>
              </tr>
            </thead>
            <tbody>
              {sideBySide.map((pair, idx) => {
                const isEqual = pair.type === "equal";
                const leftBg = isEqual
                  ? ""
                  : pair.type === "left-only"
                  ? "bg-red-950/40"
                  : "bg-amber-950/30";
                const rightBg = isEqual
                  ? ""
                  : pair.type === "right-only"
                  ? "bg-green-950/40"
                  : "bg-amber-950/30";

                return (
                  <tr
                    key={idx}
                    className={`border-b border-line/20 ${isEqual ? "" : ""}`}
                  >
                    {/* Sol satır numarası */}
                    <td className={`w-8 select-none px-1 text-right text-slate-500 ${leftBg}`}>
                      {pair.leftNo ?? ""}
                    </td>
                    {/* Sol içerik */}
                    <td className={`whitespace-pre px-2 ${leftBg} ${!isEqual && pair.leftLine !== null ? "text-slate-100" : "text-slate-400"}`}>
                      {pair.leftLine ?? ""}
                    </td>
                    {/* Sağ satır numarası */}
                    <td className={`w-8 select-none border-l border-line/40 px-1 text-right text-slate-500 ${rightBg}`}>
                      {pair.rightNo ?? ""}
                    </td>
                    {/* Sağ içerik */}
                    <td className={`whitespace-pre px-2 ${rightBg} ${!isEqual && pair.rightLine !== null ? "text-slate-100" : "text-slate-400"}`}>
                      {pair.rightLine ?? ""}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

interface Props {
  /** Bağlı sistemler listesi; en az ikisi olmalı. */
  systems: ActiveSapContext[];
}

export default function SourceComparePanel({ systems }: Props) {
  const t = useT();
  const [collapsed, toggleCollapsed] = usePersistentCollapse("sourceComparePanel.collapsed");

  const [leftUuid, setLeftUuid] = useState("");
  const [rightUuid, setRightUuid] = useState("");
  const [objType, setObjType] = useState<ObjTypeId>("class");
  const [objName, setObjName] = useState("");
  const [include, setInclude] = useState("");
  const [functionGroup, setFunctionGroup] = useState("");

  const [loading, setLoading] = useState(false);
  const [leftSource, setLeftSource] = useState<string | null>(null);
  const [rightSource, setRightSource] = useState<string | null>(null);
  const [leftLabel, setLeftLabel] = useState("");
  const [rightLabel, setRightLabel] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [missingLeft, setMissingLeft] = useState(false);
  const [missingRight, setMissingRight] = useState(false);

  const canCompare =
    systems.length >= 2 &&
    leftUuid &&
    rightUuid &&
    leftUuid !== rightUuid &&
    objName.trim().length > 0;

  const leftSys = systems.find((s) => s.uuid === leftUuid);
  const rightSys = systems.find((s) => s.uuid === rightUuid);

  const handleCompare = async () => {
    if (!leftSys || !rightSys) return;
    setLoading(true);
    setErrorMsg(null);
    setLeftSource(null);
    setRightSource(null);
    setMissingLeft(false);
    setMissingRight(false);

    const params: CompareSourceParams = {
      leftProjectDir: leftSys.projectDir,
      rightProjectDir: rightSys.projectDir,
      leftUuid: leftSys.uuid,
      rightUuid: rightSys.uuid,
      name: objName.trim().toUpperCase(),
      objectType: OBJ_TYPES.find((o) => o.id === objType)?.adtType ?? objType,
      include: include || undefined,
      functionGroup: functionGroup.trim() || undefined,
    };

    try {
      const result = await window.api.sapReadCompareSource(params);
      setLeftLabel(`${leftSys.systemId} (${leftSys.client})`);
      setRightLabel(`${rightSys.systemId} (${rightSys.client})`);

      if (!result.left.ok) {
        if (result.left.missing) setMissingLeft(true);
        else setErrorMsg(t("sourceCompare.error", { message: result.left.error ?? "" }));
      } else {
        setLeftSource(result.left.source ?? "");
      }

      if (!result.right.ok) {
        if (result.right.missing) setMissingRight(true);
        else if (!errorMsg)
          setErrorMsg(t("sourceCompare.error", { message: result.right.error ?? "" }));
      } else {
        setRightSource(result.right.source ?? "");
      }
    } catch (err) {
      setErrorMsg(
        t("sourceCompare.error", {
          message: err instanceof Error ? err.message : String(err),
        })
      );
    } finally {
      setLoading(false);
    }
  };

  if (systems.length < 2) {
    return null; // Yeterli sistem bağlı değilse paneli gizle
  }

  const inputCls =
    "w-full rounded border border-line/60 bg-slate-800 px-2 py-1 text-xs text-slate-200 focus:outline-none focus:ring-1 focus:ring-sky-500/60 disabled:opacity-50";
  const selectCls = inputCls;
  const labelCls = "mb-0.5 block text-[10px] text-slate-500";

  return (
    <div>
      <button
        type="button"
        className="flex items-center gap-1.5 py-0.5 text-left"
        onClick={toggleCollapsed}
        aria-expanded={!collapsed}
      >
        {collapsed ? (
          <ChevronRight size={12} className="shrink-0 text-slate-400" />
        ) : (
          <ChevronDown size={12} className="shrink-0 text-slate-400" />
        )}
        <GitCompare size={12} className="shrink-0 text-slate-400" />
        <h3 className={PANEL_TITLE}>{t("sourceCompare.heading")}</h3>
      </button>

      {!collapsed && (
        <div className="mt-2 space-y-3">
          {/* Sistem seçiciler */}
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className={labelCls}>{t("sourceCompare.leftSystem")}</label>
              <select
                className={selectCls}
                value={leftUuid}
                onChange={(e) => setLeftUuid(e.target.value)}
              >
                <option value="">—</option>
                {systems.map((s) => (
                  <option key={s.uuid} value={s.uuid}>
                    {s.systemId} · {s.client}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className={labelCls}>{t("sourceCompare.rightSystem")}</label>
              <select
                className={selectCls}
                value={rightUuid}
                onChange={(e) => setRightUuid(e.target.value)}
              >
                <option value="">—</option>
                {systems.map((s) => (
                  <option key={s.uuid} value={s.uuid}>
                    {s.systemId} · {s.client}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Nesne tipi + adı */}
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className={labelCls}>{t("sourceCompare.objectType")}</label>
              <select
                className={selectCls}
                value={objType}
                onChange={(e) => {
                  setObjType(e.target.value as ObjTypeId);
                  setInclude("");
                  setFunctionGroup("");
                }}
              >
                {OBJ_TYPES.map((o) => (
                  <option key={o.id} value={o.id}>
                    {t(o.labelKey as Parameters<ReturnType<typeof useT>>[0])}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className={labelCls}>{t("sourceCompare.objectName")}</label>
              <input
                type="text"
                className={inputCls}
                value={objName}
                onChange={(e) => setObjName(e.target.value)}
                placeholder="Z_MY_CLASS"
                onKeyDown={(e) => {
                  if (e.key === "Enter" && canCompare) void handleCompare();
                }}
              />
            </div>
          </div>

          {/* Sınıf include seçici */}
          {objType === "class" && (
            <div>
              <label className={labelCls}>{t("sourceCompare.include")}</label>
              <select
                className={selectCls}
                value={include}
                onChange={(e) => setInclude(e.target.value)}
              >
                {CLASS_INCLUDES.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {t(opt.label as Parameters<ReturnType<typeof useT>>[0])}
                  </option>
                ))}
              </select>
            </div>
          )}

          {/* Fonksiyon modülü için grup adı */}
          {objType === "function" && (
            <div>
              <label className={labelCls}>{t("sourceCompare.functionGroup")}</label>
              <input
                type="text"
                className={inputCls}
                value={functionGroup}
                onChange={(e) => setFunctionGroup(e.target.value)}
                placeholder="Z_MY_FUGR"
              />
            </div>
          )}

          {/* Karşılaştır düğmesi */}
          <button
            type="button"
            className={btn("primary", "sm")}
            disabled={!canCompare || loading}
            onClick={() => void handleCompare()}
          >
            {loading ? t("sourceCompare.comparing") : t("sourceCompare.compare")}
          </button>

          {/* Sonuç */}
          {errorMsg && (
            <p className="text-xs text-red-400">{errorMsg}</p>
          )}
          {missingLeft && !missingRight && (
            <p className="text-xs text-amber-400">{t("sourceCompare.missingLeft")}</p>
          )}
          {!missingLeft && missingRight && (
            <p className="text-xs text-amber-400">{t("sourceCompare.missingRight")}</p>
          )}
          {missingLeft && missingRight && (
            <p className="text-xs text-amber-400">{t("sourceCompare.missingBoth")}</p>
          )}
          {leftSource !== null && rightSource !== null && (
            <DiffView
              left={leftSource}
              right={rightSource}
              leftLabel={leftLabel}
              rightLabel={rightLabel}
            />
          )}
        </div>
      )}
    </div>
  );
}
