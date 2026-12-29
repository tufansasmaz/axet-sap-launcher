import { useEffect, useState } from "react";
import { CreditCard, Minus, Plus } from "lucide-react";
import type {
  ProjectCard,
  ProjectCardLinkedSystem,
  SapLandscape,
  SystemTier
} from "../../app-electron/shared/types";
import { flattenLandscape } from "../lib/landscape";
import { useT } from "../i18n";
import { Button } from "../ui/Button";
import { Field, Input, Select as NativeSelect, Textarea } from "../ui/Field";
import { Modal, ModalCancelButton } from "../ui/Modal";
import { Select, type SelectOption } from "../ui/Select";

// Proje kartı düzenleme penceresi.
//
// Neden ChatProject değil Card ayrı: kart proje-bazında bir SAP/paket bağlamı
// taşıyor; projenin adı veya talimatı değil. İki dialog'un her biri YALNIZ
// kendi konusunu düzenliyor.
//
// Gizlilik: customerName yerel kalır, test dosyalarına gerçek isim yazılmaz.
// packageName ve transport alanları ASLA tahmin edilmez; boşsa blokta
// [BİLİNMİYOR] çıkar ve ajan kullanıcıya sorar (bkz. projectCardPrompt.ts).

const TIERS: { value: SystemTier; label: string }[] = [
  { value: "DEV", label: "DEV" },
  { value: "QA", label: "QA" },
  { value: "PRD", label: "PRD" }
];

function emptyCard(): ProjectCard {
  return {
    customerName: "",
    linkedSystems: [],
    packageName: "",
    transport: "",
    notes: "",
    docLanguage: ""
  };
}

interface Props {
  /** null ise kutu çizilmiyor. */
  projectId: string | null;
  projectName: string;
  initialCard: ProjectCard | undefined;
  onClose: () => void;
  onSave: (card: ProjectCard) => void;
}

export default function ProjectCardDialog({
  projectId,
  projectName,
  initialCard,
  onClose,
  onSave
}: Props) {
  const t = useT();
  const [card, setCard] = useState<ProjectCard>(emptyCard());
  const [landscape, setLandscape] = useState<SapLandscape | null>(null);

  // Kutu her açılışında kartın güncel haliyle dolduruluyor.
  useEffect(() => {
    if (!projectId) return;
    setCard(initialCard ? { ...initialCard } : emptyCard());
  }, [projectId, initialCard]);

  // Sistem listesi dialog açılınca bir kez yükleniyor.
  useEffect(() => {
    if (!projectId) return;
    void window.api
      .getLandscape()
      .then((ls) => setLandscape(ls))
      .catch(() => setLandscape(null));
  }, [projectId]);

  if (!projectId) return null;

  // Mevcut kartla karşılaştırma için basit dirty kontrolü.
  const dirty =
    JSON.stringify(card) !== JSON.stringify(initialCard ?? emptyCard());

  const flatSystems = flattenLandscape(landscape?.customers ?? []);

  // Sistemin uuid'si listedeyse ekleme düğmesi devre dışı.
  const linkedUuids = new Set(card.linkedSystems.map((s) => s.uuid));

  const systemOptions: SelectOption[] = flatSystems
    .filter((f) => !linkedUuids.has(f.service.uuid))
    .map((f) => ({
      value: f.service.uuid,
      label: f.service.systemId,
      description: f.path.join(" > ")
    }));

  const [pendingUuid, setPendingUuid] = useState("");

  function addSystem() {
    if (!pendingUuid) return;
    const found = flatSystems.find((f) => f.service.uuid === pendingUuid);
    if (!found) return;
    const linked: ProjectCardLinkedSystem = {
      uuid: found.service.uuid,
      sid: found.service.systemId,
      role: "DEV"
    };
    setCard((c) => ({ ...c, linkedSystems: [...c.linkedSystems, linked] }));
    setPendingUuid("");
  }

  function removeSystem(uuid: string) {
    setCard((c) => ({
      ...c,
      linkedSystems: c.linkedSystems.filter((s) => s.uuid !== uuid)
    }));
  }

  function setRole(uuid: string, role: SystemTier) {
    setCard((c) => ({
      ...c,
      linkedSystems: c.linkedSystems.map((s) =>
        s.uuid === uuid ? { ...s, role } : s
      )
    }));
  }

  const save = () => {
    onSave(card);
    onClose();
  };

  return (
    <Modal
      open
      onClose={onClose}
      dirty={dirty}
      title={`${t("projectCard.title")} — ${projectName}`}
      icon={<CreditCard size={18} />}
      size="lg"
      footer={
        <>
          <ModalCancelButton />
          <Button variant="primary" onClick={save}>
            {t("common.save")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <p className="text-xs leading-relaxed text-slate-500">
          {t("projectCard.hint")}
        </p>

        {/* Müşteri adı */}
        <Field label={t("projectCard.customerNameLabel")}>
          <Input
            value={card.customerName}
            onChange={(e) =>
              setCard((c) => ({ ...c, customerName: e.target.value }))
            }
            placeholder={t("projectCard.customerNamePlaceholder")}
            autoFocus
          />
        </Field>

        {/* Bağlı SAP sistemleri */}
        <div className="flex flex-col gap-2">
          <span className="text-xs font-medium text-slate-300">
            {t("projectCard.linkedSystemsLabel")}
          </span>

          {card.linkedSystems.length > 0 && (
            <ul className="flex flex-col gap-1.5">
              {card.linkedSystems.map((sys) => (
                <li
                  key={sys.uuid}
                  className="flex items-center gap-2 rounded-md border border-line bg-card px-3 py-1.5"
                >
                  <span className="min-w-0 flex-1 truncate text-sm text-slate-200">
                    {sys.sid}
                  </span>
                  <label className="shrink-0 text-xs text-slate-400">
                    {t("projectCard.roleLabel")}
                  </label>
                  <NativeSelect
                    className="h-7 w-20 rounded px-1 text-xs"
                    value={sys.role}
                    onChange={(e) =>
                      setRole(sys.uuid, e.target.value as SystemTier)
                    }
                    aria-label={`${sys.sid} ${t("projectCard.roleLabel")}`}
                  >
                    {TIERS.map((tier) => (
                      <option key={tier.value} value={tier.value}>
                        {tier.label}
                      </option>
                    ))}
                  </NativeSelect>
                  <button
                    type="button"
                    onClick={() => removeSystem(sys.uuid)}
                    title={t("projectCard.removeSystem")}
                    className="shrink-0 rounded p-0.5 text-slate-500 hover:bg-hover hover:text-slate-200"
                  >
                    <Minus size={13} />
                  </button>
                </li>
              ))}
            </ul>
          )}

          {systemOptions.length > 0 ? (
            <div className="flex items-center gap-2">
              <div className="min-w-0 flex-1">
                <Select
                  value={pendingUuid}
                  options={systemOptions}
                  onChange={setPendingUuid}
                  label={t("projectCard.linkedSystemsLabel")}
                  placeholder={t("projectCard.systemSelectPlaceholder")}
                />
              </div>
              <Button
                variant="ghost"
                size="sm"
                onClick={addSystem}
                disabled={!pendingUuid}
              >
                <Plus size={13} />
                {t("projectCard.addSystem")}
              </Button>
            </div>
          ) : flatSystems.length === 0 ? (
            <p className="text-xs text-slate-500">
              {t("projectCard.noSystemsHint")}
            </p>
          ) : null}
        </div>

        {/* Varsayılan paket */}
        <Field label={t("projectCard.packageNameLabel")}>
          <Input
            value={card.packageName}
            onChange={(e) =>
              setCard((c) => ({ ...c, packageName: e.target.value }))
            }
            placeholder={t("projectCard.packageNamePlaceholder")}
          />
        </Field>

        {/* Varsayılan transport */}
        <Field label={t("projectCard.transportLabel")}>
          <Input
            value={card.transport}
            onChange={(e) =>
              setCard((c) => ({ ...c, transport: e.target.value }))
            }
            placeholder={t("projectCard.transportPlaceholder")}
          />
        </Field>

        {/* Proje notları / kurallar */}
        <Field label={t("projectCard.notesLabel")}>
          <Textarea
            value={card.notes}
            onChange={(e) =>
              setCard((c) => ({ ...c, notes: e.target.value }))
            }
            placeholder={t("projectCard.notesPlaceholder")}
            className="min-h-[80px] resize-y"
          />
        </Field>

        {/* Belge dili */}
        <Field label={t("projectCard.docLanguageLabel")}>
          <NativeSelect
            value={card.docLanguage}
            onChange={(e) =>
              setCard((c) => ({
                ...c,
                docLanguage: e.target.value as ProjectCard["docLanguage"]
              }))
            }
            aria-label={t("projectCard.docLanguageLabel")}
          >
            <option value="">{t("projectCard.docLanguageAuto")}</option>
            <option value="tr">{t("projectCard.docLanguageTr")}</option>
            <option value="en">{t("projectCard.docLanguageEn")}</option>
          </NativeSelect>
        </Field>
      </div>
    </Modal>
  );
}
