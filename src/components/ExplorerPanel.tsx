/**
 * ExplorerPanel — salt okunur ABAP/SAP nesne gezgini.
 *
 * Özellikler:
 *   - Paket ağacı: adt_list_package
 *   - Nesne arama: adt_search
 *   - Seçilen nesne için üç alt sekme:
 *       Kaynak (adt_get_source, sözdizimi vurgulu)
 *       Nerede Kullanılıyor (adt_where_used)
 *       Sürüm Geçmişi (adt_revisions)
 *   - "Sohbette açıkla" düğmesi → chat composer'a taslak (göndermez)
 *
 * Güvenlik: kullanıcı girdisi SQL'e girmez; nesne/paket adı safeObjectName
 * ile doğrulanır (sapReadTools.ts).
 */

// @vitest-environment jsdom

import { useState } from "react";
import { Search, Package, FileCode, ChevronRight } from "lucide-react";
import { useT } from "../i18n";
import { PANEL_TITLE, btn } from "../ui/buttons";
import { Tabs } from "../ui/Tabs";
import { highlightCode } from "../lib/highlightLite";
import { dispatchSystemDraft } from "../lib/systemDraft";
import type {
  AdtPackageResult,
  AdtSearchResult,
  AdtSingleSourceResult,
  AdtWhereUsedResult,
  AdtRevisionsResult,
  AdtPackageObject,
  AdtSearchItem,
} from "../../app-electron/shared/sapReadTypes";

// Desteklenen nesne tipleri — adt_get_source ile kaynak alınabiliyor.
const SOURCE_TYPES = new Set(["CLAS", "PROG", "FUGR", "TABL", "DDLS", "INTF"]);

interface SelectedObject {
  name: string;
  type: string;
}

type DetailTab = "source" | "whereUsed" | "revisions";

const inputCls =
  "flex-1 rounded border border-line/60 bg-slate-800 px-2 py-1 text-xs text-slate-200 " +
  "focus:outline-none focus:ring-1 focus:ring-sky-500/60 disabled:opacity-50";

const labelCls = "text-[10px] text-slate-500";

interface Props {
  projectDir: string | null;
}

function ObjectDetailPanel({
  projectDir,
  selected,
}: {
  projectDir: string;
  selected: SelectedObject;
}) {
  const t = useT();
  const [activeTab, setActiveTab] = useState<DetailTab>("source");

  const [sourceResult, setSourceResult] = useState<AdtSingleSourceResult | null>(null);
  const [sourceLoading, setSourceLoading] = useState(false);
  const [whereUsedResult, setWhereUsedResult] = useState<AdtWhereUsedResult | null>(null);
  const [whereUsedLoading, setWhereUsedLoading] = useState(false);
  const [revisionsResult, setRevisionsResult] = useState<AdtRevisionsResult | null>(null);
  const [revisionsLoading, setRevisionsLoading] = useState(false);

  const loadSource = () => {
    if (!SOURCE_TYPES.has(selected.type.toUpperCase()) && sourceResult === null) {
      setSourceResult({ ok: false, error: t("explorerPanel.sourceEmpty") });
      return;
    }
    setSourceLoading(true);
    window.api
      .sapReadSingleSource({
        projectDir,
        name: selected.name,
        objectType: selected.type.toLowerCase(),
      })
      .then((r) => setSourceResult(r))
      .catch(() => setSourceResult({ ok: false, error: t("explorerPanel.sourceError") }))
      .finally(() => setSourceLoading(false));
  };

  const loadWhereUsed = () => {
    setWhereUsedLoading(true);
    window.api
      .sapReadWhereUsed({
        projectDir,
        name: selected.name,
        objectType: selected.type.toLowerCase(),
      })
      .then((r) => setWhereUsedResult(r))
      .catch(() =>
        setWhereUsedResult({ ok: false, error: t("explorerPanel.whereUsedError") })
      )
      .finally(() => setWhereUsedLoading(false));
  };

  const loadRevisions = () => {
    setRevisionsLoading(true);
    window.api
      .sapReadRevisions({
        projectDir,
        name: selected.name,
        objectType: selected.type.toLowerCase(),
      })
      .then((r) => setRevisionsResult(r))
      .catch(() =>
        setRevisionsResult({ ok: false, error: t("explorerPanel.revisionsError") })
      )
      .finally(() => setRevisionsLoading(false));
  };

  const handleTabChange = (tab: DetailTab) => {
    setActiveTab(tab);
    if (tab === "source" && sourceResult === null && !sourceLoading) loadSource();
    if (tab === "whereUsed" && whereUsedResult === null && !whereUsedLoading) loadWhereUsed();
    if (tab === "revisions" && revisionsResult === null && !revisionsLoading) loadRevisions();
    return true;
  };

  // İlk açılışta kaynak otomatik yüklenir
  if (sourceResult === null && !sourceLoading) {
    loadSource();
  }

  const detailTabs = [
    { value: "source" as const, label: t("explorerPanel.sourceTab") },
    { value: "whereUsed" as const, label: t("explorerPanel.whereUsedTab") },
    { value: "revisions" as const, label: t("explorerPanel.revisionsTab") },
  ];

  return (
    <div className="mt-3 rounded border border-line/40 bg-slate-900/50 p-3">
      {/* Başlık + "Sohbette açıkla" */}
      <div className="mb-2 flex items-center gap-2">
        <FileCode size={12} className="shrink-0 text-slate-400" />
        <span className="font-mono text-xs font-semibold text-slate-200">{selected.name}</span>
        <span className="rounded bg-slate-700 px-1 text-[10px] text-slate-400">
          {selected.type}
        </span>
        <div className="flex-1" />
        <button
          type="button"
          className={`${btn("ghost", "sm")} text-[10px]`}
          title={t("explorerPanel.openInChat")}
          onClick={() =>
            dispatchSystemDraft(
              `${t("explorerPanel.openInChatPrefix")}${selected.type} ${selected.name}`
            )
          }
        >
          {t("explorerPanel.openInChat")}
        </button>
      </div>

      <Tabs<DetailTab>
        label={t("explorerPanel.heading")}
        items={detailTabs}
        value={activeTab}
        onChange={handleTabChange}
        stretch
      >
        {activeTab === "source" && (
          <div>
            {sourceLoading ? (
              <p className="text-xs text-slate-400">{t("common.loading")}</p>
            ) : !sourceResult?.ok ? (
              <p className="text-xs text-red-400">
                {sourceResult?.missing
                  ? t("explorerPanel.sourceEmpty")
                  : (sourceResult?.error ?? t("explorerPanel.sourceError"))}
              </p>
            ) : !sourceResult.source ? (
              <p className="text-xs text-slate-500">{t("explorerPanel.sourceEmpty")}</p>
            ) : (
              <pre className="max-h-80 overflow-auto rounded bg-slate-950/60 p-2 text-[11px] font-mono leading-relaxed text-slate-200">
                {highlightCode(sourceResult.source, "abap")}
              </pre>
            )}
          </div>
        )}

        {activeTab === "whereUsed" && (
          <div>
            {whereUsedLoading ? (
              <p className="text-xs text-slate-400">{t("common.loading")}</p>
            ) : !whereUsedResult?.ok ? (
              <p className="text-xs text-red-400">
                {whereUsedResult?.error ?? t("explorerPanel.whereUsedError")}
              </p>
            ) : !whereUsedResult.usages || whereUsedResult.usages.length === 0 ? (
              <p className="text-xs text-slate-500">{t("explorerPanel.whereUsedEmpty")}</p>
            ) : (
              <ul className="divide-y divide-line/40 rounded border border-line/40">
                {whereUsedResult.usages.map((u, idx) => (
                  <li
                    key={`${u.name}-${u.type}-${idx}`}
                    className="flex items-center gap-2 px-2 py-1"
                  >
                    <span className="rounded bg-slate-700 px-1 text-[10px] text-slate-400">
                      {u.type}
                    </span>
                    <span className="font-mono text-xs text-slate-200">{u.name}</span>
                    {u.description && (
                      <span className="min-w-0 flex-1 truncate text-[10px] text-slate-500">
                        {u.description}
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {activeTab === "revisions" && (
          <div>
            {revisionsLoading ? (
              <p className="text-xs text-slate-400">{t("common.loading")}</p>
            ) : !revisionsResult?.ok ? (
              <p className="text-xs text-red-400">
                {revisionsResult?.error ?? t("explorerPanel.revisionsError")}
              </p>
            ) : !revisionsResult.revisions || revisionsResult.revisions.length === 0 ? (
              <p className="text-xs text-slate-500">{t("explorerPanel.revisionsEmpty")}</p>
            ) : (
              <ul className="divide-y divide-line/40 rounded border border-line/40">
                {revisionsResult.revisions.map((r, idx) => (
                  <li
                    key={`${r.date}-${r.version ?? ""}-${idx}`}
                    className="flex items-center gap-2 px-2 py-1"
                  >
                    <span className="shrink-0 font-mono text-[10px] text-sky-400">
                      {r.version ?? ""}
                    </span>
                    <span className="shrink-0 text-[10px] text-slate-500">{r.date}</span>
                    {r.versionTitle && (
                      <span className="min-w-0 flex-1 truncate text-xs text-slate-300">
                        {r.versionTitle}
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </Tabs>
    </div>
  );
}

function ObjectListItem({
  obj,
  selected,
  onSelect,
}: {
  obj: AdtPackageObject | AdtSearchItem;
  selected: SelectedObject | null;
  onSelect: (o: SelectedObject) => void;
}) {
  const isSelected = selected?.name === obj.name && selected?.type === obj.type;
  return (
    <li>
      <button
        type="button"
        className={`flex w-full items-center gap-2 rounded px-2 py-1 text-left text-xs transition ${
          isSelected
            ? "bg-lime-500/20 text-lime-300"
            : "text-slate-200 hover:bg-slate-700/40"
        }`}
        onClick={() => onSelect({ name: obj.name, type: obj.type })}
      >
        <ChevronRight size={10} className="shrink-0 text-slate-500" />
        <span className="rounded bg-slate-700/60 px-1 text-[10px] text-slate-400">
          {obj.type}
        </span>
        <span className="font-mono">{obj.name}</span>
        {obj.description && (
          <span className="min-w-0 flex-1 truncate text-[10px] text-slate-500">
            {obj.description}
          </span>
        )}
      </button>
    </li>
  );
}

export default function ExplorerPanel({ projectDir }: Props) {
  const t = useT();

  const [packageInput, setPackageInput] = useState("");
  const [searchInput, setSearchInput] = useState("");
  const [packageResult, setPackageResult] = useState<AdtPackageResult | null>(null);
  const [searchResult, setSearchResult] = useState<AdtSearchResult | null>(null);
  const [pkgLoading, setPkgLoading] = useState(false);
  const [searchLoading, setSearchLoading] = useState(false);
  const [selectedObject, setSelectedObject] = useState<SelectedObject | null>(null);

  if (!projectDir) {
    return (
      <p className="text-xs text-slate-500">{t("explorerPanel.notConnected")}</p>
    );
  }

  const handleOpenPackage = () => {
    if (!packageInput.trim()) return;
    setPkgLoading(true);
    setPackageResult(null);
    setSelectedObject(null);
    window.api
      .sapReadListPackage({ projectDir, packageName: packageInput.trim().toUpperCase() })
      .then((r) => setPackageResult(r))
      .catch(() => setPackageResult({ ok: false, error: t("explorerPanel.packageError") }))
      .finally(() => setPkgLoading(false));
  };

  const handleSearch = () => {
    if (!searchInput.trim()) return;
    setSearchLoading(true);
    setSearchResult(null);
    setSelectedObject(null);
    window.api
      .sapReadSearchObjects({ projectDir, query: searchInput.trim().toUpperCase() })
      .then((r) => setSearchResult(r))
      .catch(() => setSearchResult({ ok: false, error: t("explorerPanel.searchError") }))
      .finally(() => setSearchLoading(false));
  };

  const objects: Array<AdtPackageObject | AdtSearchItem> = [
    ...(packageResult?.objects ?? []),
    ...(searchResult?.objects ?? []),
  ];

  const serverDown = packageResult?.serverDown || searchResult?.serverDown;

  return (
    <div className="space-y-3">
      <h3 className={PANEL_TITLE}>{t("explorerPanel.heading")}</h3>

      {serverDown && (
        <p className="text-xs text-red-400">{t("explorerPanel.serverDown")}</p>
      )}

      {/* Paket aç */}
      <div>
        <p className={`${labelCls} mb-1`}>{t("explorerPanel.packagePlaceholder")}</p>
        <div className="flex gap-1">
          <input
            type="text"
            className={inputCls}
            value={packageInput}
            placeholder={t("explorerPanel.packagePlaceholder")}
            onChange={(e) => setPackageInput(e.target.value.toUpperCase())}
            onKeyDown={(e) => {
              if (e.key === "Enter") handleOpenPackage();
            }}
            disabled={pkgLoading}
            maxLength={30}
            aria-label={t("explorerPanel.packagePlaceholder")}
          />
          <button
            type="button"
            className={btn("neutral", "sm")}
            onClick={handleOpenPackage}
            disabled={pkgLoading || !packageInput.trim()}
          >
            <Package size={12} />
            {pkgLoading ? t("common.loading") : t("explorerPanel.openPackage")}
          </button>
        </div>
        {packageResult && !packageResult.ok && !packageResult.serverDown && (
          <p className="mt-1 text-[10px] text-red-400">
            {packageResult.error ?? t("explorerPanel.packageError")}
          </p>
        )}
      </div>

      {/* Arama */}
      <div>
        <p className={`${labelCls} mb-1`}>{t("explorerPanel.searchPlaceholder")}</p>
        <div className="flex gap-1">
          <input
            type="text"
            className={inputCls}
            value={searchInput}
            placeholder={t("explorerPanel.searchPlaceholder")}
            onChange={(e) => setSearchInput(e.target.value.toUpperCase())}
            onKeyDown={(e) => {
              if (e.key === "Enter") handleSearch();
            }}
            disabled={searchLoading}
            maxLength={50}
            aria-label={t("explorerPanel.searchPlaceholder")}
          />
          <button
            type="button"
            className={btn("neutral", "sm")}
            onClick={handleSearch}
            disabled={searchLoading || !searchInput.trim()}
          >
            <Search size={12} />
            {searchLoading ? t("common.loading") : t("explorerPanel.search")}
          </button>
        </div>
        {searchResult && !searchResult.ok && !searchResult.serverDown && (
          <p className="mt-1 text-[10px] text-red-400">
            {searchResult.error ?? t("explorerPanel.searchError")}
          </p>
        )}
      </div>

      {/* Nesne listesi */}
      {objects.length > 0 && (
        <ul className="max-h-48 overflow-y-auto rounded border border-line/40">
          {objects.map((obj, idx) => (
            <ObjectListItem
              key={`${obj.type}-${obj.name}-${idx}`}
              obj={obj}
              selected={selectedObject}
              onSelect={setSelectedObject}
            />
          ))}
        </ul>
      )}
      {packageResult?.ok && objects.length === 0 && (
        <p className="text-xs text-slate-500">{t("explorerPanel.packageEmpty")}</p>
      )}
      {searchResult?.ok && searchResult.objects?.length === 0 && (
        <p className="text-xs text-slate-500">{t("explorerPanel.searchEmpty")}</p>
      )}

      {/* Seçilen nesne detay paneli */}
      {selectedObject && (
        <ObjectDetailPanel projectDir={projectDir} selected={selectedObject} />
      )}
    </div>
  );
}
