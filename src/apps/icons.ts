// Uygulama ve faz simgeleri — saf veri, sunum mantığı yok.
// Kullanıcıya dönük bileşenler (AppsSidebar, AppsScreen, AppRunView) buradan
// alır; katalog (catalog.ts) veri dosyası olarak kalıyor.
import {
  Activity,
  ArrowRightLeft,
  BarChart2,
  BookMarked,
  BookOpen,
  Bug,
  ClipboardCheck,
  ClipboardList,
  Code2,
  Compass,
  Database,
  FileText,
  Handshake,
  Library,
  Microscope,
  Monitor,
  NotebookPen,
  PenTool,
  Rocket,
  Settings,
  ShieldCheck,
  StickyNote,
  Wrench,
  type LucideIcon
} from "lucide-react";
import type { AppPhase } from "./catalog";
import type { TranslationKey } from "../i18n/tr";

export const APP_ICONS: Record<string, LucideIcon> = {
  "discovery-summary": NotebookPen,
  "clean-core-analysis": ShieldCheck,
  "fit-gap": BarChart2,
  "bbp": BookOpen,
  "library-match": Library,
  "meeting-notes": StickyNote,
  "fiori-prototype": Monitor,
  "clean-core-equivalent": ArrowRightLeft,
  "fs": FileText,
  "ts": Settings,
  "spec-review": ClipboardCheck,
  "rap": Database,
  "screen-mockup": PenTool,
  "tech-doc": BookMarked,
  "test-cases": ClipboardList,
  "dump-analysis": Bug,
  "rca": Microscope
};

export const PHASE_ICONS: Record<AppPhase, LucideIcon> = {
  presales: Handshake,
  prepare: Wrench,
  explore: Compass,
  realize: Code2,
  deploy: Rocket,
  run: Activity
};

/** Sol paneldeki kullanıcı dili faz adı (Türkçe sürümde anlamlı). */
export const PHASE_DISPLAY_KEY: Record<AppPhase, TranslationKey> = {
  presales: "apps.phase.presales.name",
  prepare: "apps.phase.prepare.name",
  explore: "apps.phase.explore.name",
  realize: "apps.phase.realize.name",
  deploy: "apps.phase.deploy.name",
  run: "apps.phase.run.name"
};
