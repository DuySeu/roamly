import { useT } from "../i18n/LanguageProvider.tsx";
import { PLAN_TABS, type PlanTab } from "./planTab.ts";
import { Tabs } from "./Tabs.tsx";

interface Props {
  active: PlanTab;
  hasWarnings: boolean;
  onChange(tab: PlanTab): void;
}

// The plan's section tabs; Overview carries a dot while the plan has warnings
export function PlanTabs({ active, hasWarnings, onChange }: Props) {
  const t = useT();
  const warning = (
    <>
      <span className="size-2 rounded-full bg-warning" aria-hidden="true" />
      <span className="sr-only">{t("plan.tabs.hasWarnings")}</span>
    </>
  );

  return (
    <Tabs
      idPrefix="plan"
      label={t("plan.tabs.label")}
      items={PLAN_TABS.map((id) => ({ id, label: t(`plan.tabs.${id}`), extra: id === "overview" && hasWarnings ? warning : undefined }))}
      active={active}
      onChange={onChange}
    />
  );
}
