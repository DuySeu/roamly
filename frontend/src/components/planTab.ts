export const PLAN_TABS = ["overview", "itinerary", "transport", "checklist"] as const;
export type PlanTab = (typeof PLAN_TABS)[number];

const DEFAULT_TAB: PlanTab = "itinerary";

// Read a tab id from the URL, falling back to the itinerary
export function parsePlanTab(value: string | null): PlanTab {
  return PLAN_TABS.find((tab) => tab === value) ?? DEFAULT_TAB;
}
