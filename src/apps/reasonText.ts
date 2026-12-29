import { useCallback } from "react";
import { useT } from "../i18n";
import type { Reason } from "./access";

/** Kapı nedenini çevrilmiş cümleye çevirir (alan etiketi de çevriliyor). */
export function useReasonText(): (reason: Reason) => string {
  const t = useT();
  return useCallback(
    (reason: Reason) => t(reason.key, { ...(reason.params ?? {}), ...(reason.field ? { field: t(reason.field) } : {}) }),
    [t]
  );
}
