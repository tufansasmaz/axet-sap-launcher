// Uygulama şablon paneli — kaydet, doldur, düzenle, sil, dışa/içe aktar.
// AppRunView içinde form alanlarının üstünde/altında gösterilir.

import { useState } from "react";
import { BookOpen, ChevronDown, ChevronUp, Download, FileInput, Pencil, Plus, Trash2, X } from "lucide-react";
import { useT } from "../i18n";
import { Button } from "../ui/Button";
import { Input } from "../ui/Field";
import { useApps } from "./appsStore";
import type { FormValues } from "./access";
import type { AppTemplate } from "./appTemplates";

interface Props {
  appId: string;
  currentValues: FormValues;
  onFill: (values: FormValues) => void;
  disabled: boolean;
}

export default function AppTemplatePanel({ appId, currentValues, onFill, disabled }: Props) {
  const t = useT();
  const { templates, saveTemplate, renameTemplate, deleteTemplate, exportTemplates, importTemplates } = useApps();
  const appTemplates = templates.filter((tpl) => tpl.appId === appId);

  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveName, setSaveName] = useState("");
  const [saveError, setSaveError] = useState<string | null>(null);
  const [editId, setEditId] = useState<string | null>(null);
  const [editName, setEditName] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  function flash(msg: string) {
    setStatusMsg(msg);
    setTimeout(() => setStatusMsg(null), 3000);
  }

  function handleSave() {
    const name = saveName.trim();
    if (!name) { setSaveError(t("apps.template.empty")); return; }
    saveTemplate(appId, name, currentValues);
    setSaveName("");
    setSaving(false);
    setSaveError(null);
    flash(t("apps.template.saved"));
  }

  function handleRename(id: string) {
    const name = editName.trim();
    if (!name) return;
    renameTemplate(id, name);
    setEditId(null);
  }

  async function handleExport() {
    const r = await exportTemplates();
    if (!r.ok && !r.canceled) flash(t("apps.template.exportFailed", { error: r.error ?? "" }));
  }

  async function handleImport() {
    const r = await importTemplates();
    if (r.canceled) return;
    if (!r.ok) { flash(t("apps.template.importFailed", { error: r.error ?? "" })); return; }
    const msg = r.imported > 0
      ? t("apps.template.importSuccess", { count: r.imported }) + (r.skipped > 0 ? t("apps.template.importSkipped", { skipped: r.skipped }) : "")
      : t("apps.template.importSkipped", { skipped: r.skipped });
    flash(msg);
  }

  return (
    <div className="rounded-lg border border-line bg-card">
      {/* Başlık satırı */}
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs text-slate-400 hover:text-slate-200"
        aria-expanded={open}
      >
        <BookOpen size={13} aria-hidden />
        <span className="flex-1 font-medium">
          {t("apps.template.panel")}
          {appTemplates.length > 0 && (
            <span className="ml-1.5 rounded-full bg-control px-1.5 py-0.5 text-[10px] text-slate-400">
              {appTemplates.length}
            </span>
          )}
        </span>
        {open ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
      </button>

      {open && (
        <div className="border-t border-line-subtle px-3 pb-3 pt-2 space-y-2">
          {/* Şablondan doldur listesi */}
          {appTemplates.length === 0 ? (
            <p className="text-xs text-slate-500">{t("apps.template.noTemplates")}</p>
          ) : (
            <ul className="space-y-1">
              {appTemplates.map((tpl) => (
                <TemplateRow
                  key={tpl.id}
                  tpl={tpl}
                  editId={editId}
                  editName={editName}
                  confirmDeleteId={confirmDeleteId}
                  disabled={disabled}
                  onFill={onFill}
                  onEditStart={(id, name) => { setEditId(id); setEditName(name); }}
                  onEditSave={handleRename}
                  onEditCancel={() => setEditId(null)}
                  onEditNameChange={setEditName}
                  onDeleteStart={(id) => setConfirmDeleteId(id)}
                  onDeleteConfirm={(id) => { deleteTemplate(id); setConfirmDeleteId(null); }}
                  onDeleteCancel={() => setConfirmDeleteId(null)}
                  t={t}
                />
              ))}
            </ul>
          )}

          {/* Şablon kaydet satırı */}
          {saving ? (
            <div className="flex items-start gap-2">
              <div className="flex flex-1 flex-col gap-1">
                <Input
                  autoFocus
                  value={saveName}
                  onChange={(e) => { setSaveName(e.target.value); setSaveError(null); }}
                  placeholder={t("apps.template.namePlaceholder")}
                  onKeyDown={(e) => { if (e.key === "Enter") handleSave(); if (e.key === "Escape") { setSaving(false); setSaveError(null); } }}
                  className="h-7 text-xs"
                />
                {saveError && <p className="text-xs text-[var(--status-danger-text)]">{saveError}</p>}
              </div>
              <Button size="sm" onClick={handleSave}>{t("apps.template.saveConfirm")}</Button>
              <button
                type="button"
                onClick={() => { setSaving(false); setSaveError(null); }}
                className="shrink-0 text-slate-500 hover:text-slate-200 mt-1"
                aria-label={t("common.cancel")}
              >
                <X size={13} />
              </button>
            </div>
          ) : (
            <Button size="sm" disabled={disabled} onClick={() => setSaving(true)}>
              <Plus size={12} aria-hidden /> {t("apps.template.saveButton")}
            </Button>
          )}

          {/* Durum mesajı */}
          {statusMsg && (
            <p className="text-xs text-[var(--status-success-text)]">{statusMsg}</p>
          )}

          {/* Dışa / içe aktar */}
          <div className="flex flex-wrap gap-2 border-t border-line-subtle pt-2">
            <button
              type="button"
              onClick={() => void handleExport()}
              className="flex items-center gap-1 text-xs text-slate-500 hover:text-slate-200"
            >
              <Download size={11} aria-hidden /> {t("apps.template.export")}
            </button>
            <button
              type="button"
              onClick={() => void handleImport()}
              className="flex items-center gap-1 text-xs text-slate-500 hover:text-slate-200"
            >
              <FileInput size={11} aria-hidden /> {t("apps.template.import")}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

// ─── Şablon satırı ────────────────────────────────────────────────────────────

interface RowProps {
  tpl: AppTemplate;
  editId: string | null;
  editName: string;
  confirmDeleteId: string | null;
  disabled: boolean;
  onFill(v: FormValues): void;
  onEditStart(id: string, name: string): void;
  onEditSave(id: string): void;
  onEditCancel(): void;
  onEditNameChange(v: string): void;
  onDeleteStart(id: string): void;
  onDeleteConfirm(id: string): void;
  onDeleteCancel(): void;
  t: ReturnType<typeof useT>;
}

function TemplateRow({
  tpl, editId, editName, confirmDeleteId, disabled,
  onFill, onEditStart, onEditSave, onEditCancel, onEditNameChange,
  onDeleteStart, onDeleteConfirm, onDeleteCancel, t
}: RowProps) {
  if (editId === tpl.id) {
    return (
      <li className="flex items-center gap-1.5">
        <Input
          autoFocus
          value={editName}
          onChange={(e) => onEditNameChange(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter") onEditSave(tpl.id); if (e.key === "Escape") onEditCancel(); }}
          className="h-7 flex-1 text-xs"
          aria-label={t("apps.template.editTitle")}
        />
        <Button size="sm" onClick={() => onEditSave(tpl.id)}>{t("common.save")}</Button>
        <button type="button" onClick={onEditCancel} className="text-slate-500 hover:text-slate-200"><X size={12} /></button>
      </li>
    );
  }
  if (confirmDeleteId === tpl.id) {
    return (
      <li className="flex items-center gap-1.5 text-xs text-slate-400">
        <span className="flex-1 truncate">{t("apps.template.deleteConfirm", { name: tpl.name })}</span>
        <Button size="sm" variant="danger" onClick={() => onDeleteConfirm(tpl.id)}>{t("common.delete")}</Button>
        <button type="button" onClick={onDeleteCancel} className="text-slate-500 hover:text-slate-200"><X size={12} /></button>
      </li>
    );
  }
  return (
    <li className="flex items-center gap-1.5">
      <button
        type="button"
        disabled={disabled}
        onClick={() => onFill(tpl.values)}
        className="min-w-0 flex-1 truncate rounded px-2 py-1 text-left text-xs text-slate-300 hover:bg-hover/60 hover:text-slate-100 disabled:opacity-40"
        title={t("apps.template.apply")}
      >
        {tpl.name}
      </button>
      <button
        type="button"
        onClick={() => onEditStart(tpl.id, tpl.name)}
        className="shrink-0 text-slate-500 hover:text-slate-300"
        aria-label={t("apps.template.edit")}
        title={t("apps.template.edit")}
      >
        <Pencil size={11} />
      </button>
      <button
        type="button"
        onClick={() => onDeleteStart(tpl.id)}
        className="shrink-0 text-slate-500 hover:text-slate-300"
        aria-label={t("apps.template.delete")}
        title={t("apps.template.delete")}
      >
        <Trash2 size={11} />
      </button>
    </li>
  );
}
