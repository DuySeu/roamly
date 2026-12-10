import { CalendarDays, CircleCheck, Circle, CloudSun, MapPin, TriangleExclamationPoint, Users } from "lucide-react";
import type { ReactNode } from "react";
import type { Plan, Trip } from "../api/api.types.ts";
import { formatDateRange, formatDay, tripDays } from "../format/dates.ts";
import { formatMoney } from "../format/money.ts";
import { tripWeather } from "../format/tripWeather.ts";
import { useLanguage, useT } from "../i18n/LanguageProvider.tsx";
import { categoryIcon } from "./categoryIcon.ts";
import type { PlanTab } from "./planTab.ts";
import { PlanTabs } from "./PlanTabs.tsx";
import { Price } from "./Price.tsx";
import { BADGE, BANNER, CARD, SURFACE, TITLE } from "../styles/recipes.ts";
import { TransportOptions } from "./TransportOptions.tsx";

const SECTION = "flex flex-col gap-4";
const LIST = `${SURFACE} px-5 divide-y divide-border`;
const ROW = "flex min-h-14 flex-wrap items-start gap-x-3 gap-y-1 py-3 sm:flex-nowrap [&>svg]:mt-0.5 [&>svg]:shrink-0";
const BODY = "flex min-w-0 flex-1 flex-col gap-0.5 wrap-anywhere";
const ITEM_TITLE = "flex flex-wrap items-center gap-2 font-medium";
const PRICE_COL = "flex flex-col max-sm:basis-full max-sm:items-start sm:items-end sm:text-right [&>span]:max-sm:items-start";
const MUTED_SMALL = "text-sm text-muted-foreground";

const EMPTY = "text-muted-foreground";
const OVERVIEW_PART = "flex flex-col gap-3";
const WEATHER_CHIP = "inline-flex min-h-7 shrink-0 items-center gap-1 rounded-full bg-muted px-3 text-sm whitespace-nowrap text-foreground tabular-nums";

interface Props {
  trip: Trip & { plan: Plan };
  tab: PlanTab;
  onTabChange(tab: PlanTab): void;
  actions?: ReactNode;
}

// The plan: a header that always shows, the section tabs, then the open tab's panel
export function PlanView({ trip, tab, onTabChange, actions }: Props) {
  const t = useT();
  const { lang } = useLanguage();
  const { plan } = trip;
  const { currencies } = plan;

  // No budget given: the AI's plan total is its suggested budget
  const isBudgetSuggested = trip.budget_amount === null;
  const budgetTotal = isBudgetSuggested
    ? Number(trip.total_cost_vnd ?? 0)
    : Number(trip.budget_amount) * (trip.budget_scope === "per_person" ? trip.travelers : 1);
  const overBy = Number(trip.total_cost_vnd ?? 0) - budgetTotal;
  const weather = tripWeather(plan.days);
  const stays = plan.accommodation.filter((stay) => stay.chosen);

  return (
    <article className="flex min-w-0 flex-col gap-6">
      <header className="flex flex-col gap-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <h1 className={TITLE.page}>{plan.title}</h1>
          {actions}
        </div>
        <ul className="flex flex-wrap gap-x-5 gap-y-2 text-sm [&_li]:inline-flex [&_li]:items-center [&_li]:gap-2 [&_svg]:text-muted-foreground">
          <li>
            <MapPin size={16} strokeWidth={1.75} aria-hidden="true" />
            {trip.destination.name}
          </li>
          <li className="tabular-nums">
            <CalendarDays size={16} strokeWidth={1.75} aria-hidden="true" />
            {formatDateRange(trip.start_date, trip.end_date, lang)}
          </li>
          <li>
            <Users size={16} strokeWidth={1.75} aria-hidden="true" />
            {t("common.travelers", { count: trip.travelers })}
          </li>
        </ul>
        <dl className="mt-2 flex flex-wrap gap-6 [&_dd]:text-xl [&_dd]:font-semibold [&_dt]:text-sm [&_dt]:text-muted-foreground">
          <div>
            <dt>{t("plan.total")}</dt>
            <dd className="tabular-nums">{trip.total_cost_vnd === null ? "-" : formatMoney(trip.total_cost_vnd, "VND", lang)}</dd>
          </div>
          <div>
            <dt>{t(isBudgetSuggested ? "plan.budgetSuggested" : "plan.budget")}</dt>
            <dd className="tabular-nums">{formatMoney(budgetTotal, "VND", lang)}</dd>
          </div>
        </dl>
      </header>

      <PlanTabs active={tab} hasWarnings={plan.warnings.length > 0} onChange={onTabChange} />

      <section role="tabpanel" id={`plan-panel-${tab}`} aria-labelledby={`plan-tab-${tab}`} tabIndex={0} className={SECTION}>
        {tab === "overview" && (
          <div className="flex flex-col gap-6">
            <p className="max-w-[65ch]">{plan.summary}</p>
            {plan.warnings.length > 0 && (
              <ul className="flex flex-col gap-3">
                {plan.warnings.map((warning) => (
                  <li key={warning.code} className={BANNER.warning}>
                    <TriangleExclamationPoint size={20} strokeWidth={1.75} aria-hidden="true" />
                    <span className="tabular-nums">
                      {warning.code === "over_budget" && overBy > 0
                        ? t("plan.overBudget", { amount: formatMoney(overBy, "VND", lang) })
                        : warning.message}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {weather && (
              <section className={OVERVIEW_PART} aria-labelledby="overview-weather">
                <h3 id="overview-weather" className={TITLE.card}>
                  {t("plan.overview.weather")}
                </h3>
                <p className="flex flex-wrap items-center gap-2 tabular-nums">
                  {weather.minC}-{weather.maxC} °C · {weather.precipMm} mm
                  {weather.isTypical && (
                    <span className={BADGE.warning} title={t("plan.typicalHint")}>
                      {t("badge.typical")}
                      <span className="sr-only">, {t("plan.typicalHint")}</span>
                    </span>
                  )}
                </p>
                <ul className="flex gap-2 overflow-x-auto sm:flex-wrap">
                  {plan.days.map(
                    (day, index) =>
                      day.weather && (
                        <li key={day.date} className={WEATHER_CHIP}>
                          <CloudSun size={16} strokeWidth={1.75} aria-hidden="true" />
                          {t("plan.dayLabel", { number: index + 1 })} · {day.weather.temp_min_c}-{day.weather.temp_max_c} °C · {day.weather.precip_mm} mm
                        </li>
                      ),
                  )}
                </ul>
              </section>
            )}
            <section className={OVERVIEW_PART} aria-labelledby="overview-tips">
              <h3 id="overview-tips" className={TITLE.card}>
                {t("plan.overview.tips")}
              </h3>
              {plan.tips.length === 0 ? (
                <p className={EMPTY}>{t("plan.overview.tipsEmpty")}</p>
              ) : (
                <ul className="flex max-w-[65ch] list-disc flex-col gap-2 pl-5">
                  {plan.tips.map((tip, index) => (
                    // Tips are plain strings with no id and may repeat
                    <li key={`${index}-${tip}`}>{tip}</li>
                  ))}
                </ul>
              )}
            </section>
            {trip.travel_styles.length > 0 && (
              <section className={OVERVIEW_PART} aria-labelledby="overview-styles">
                <h3 id="overview-styles" className={TITLE.card}>
                  {t("plan.overview.styles")}
                </h3>
                <ul className="flex flex-wrap gap-2">
                  {trip.travel_styles.map((style) => (
                    <li key={style} className={BADGE.muted}>
                      {t(`style.${style}`)}
                    </li>
                  ))}
                </ul>
              </section>
            )}
            {currencies.local && currencies.local_to_home_rate !== null && (
              <p className={`${MUTED_SMALL} tabular-nums`}>
                {t("plan.rate", {
                  currency: currencies.local,
                  rate: new Intl.NumberFormat(lang === "vi" ? "vi-VN" : "en-US").format(currencies.local_to_home_rate),
                  date: currencies.rate_date ?? "",
                })}
              </p>
            )}
          </div>
        )}

        {tab === "itinerary" && (
          <ol className="flex flex-col gap-4">
            {plan.days.map((day, index) => (
              <li key={day.date} className={`${CARD} pb-2`}>
                <div className="flex flex-wrap items-start justify-between gap-3 pb-4">
                  <div>
                    <p className={MUTED_SMALL}>{t("plan.dayLabel", { number: index + 1 })}</p>
                    <h3 className={`${TITLE.section} tabular-nums`}>{formatDay(day.date, lang)}</h3>
                    {day.theme && <p className="mt-1 text-muted-foreground">{day.theme}</p>}
                  </div>
                  {day.weather && (
                    <p className="flex flex-wrap items-center gap-2">
                      <span className="inline-flex min-h-7 items-center gap-1 rounded-full bg-muted px-3 text-sm text-foreground tabular-nums">
                        <CloudSun size={16} strokeWidth={1.75} aria-hidden="true" />
                        {day.weather.temp_min_c}-{day.weather.temp_max_c} °C · {day.weather.precip_mm} mm
                      </span>
                      {day.weather.basis === "typical" && (
                        <span className={BADGE.warning} title={t("plan.typicalHint")}>
                          {t("badge.typical")}
                          <span className="sr-only">, {t("plan.typicalHint")}</span>
                        </span>
                      )}
                    </p>
                  )}
                </div>
                <ul className="divide-y divide-border border-t border-border">
                  {day.items
                    .toSorted((a, b) => (a.start_time ?? "").localeCompare(b.start_time ?? ""))
                    .map((item) => {
                      const Icon = categoryIcon(item.category, item.transport_mode);
                      const WayIcon = categoryIcon("transport", item.transport_mode);
                      return (
                        <li key={item.id} className="grid min-h-14 grid-cols-[20px_minmax(0,1fr)] items-start gap-x-3 gap-y-1 py-3 sm:grid-cols-[112px_20px_minmax(0,1fr)_auto] sm:gap-y-0">
                          <span className="col-span-full font-mono text-sm whitespace-nowrap text-muted-foreground sm:col-span-1 sm:pt-0.5">
                            {item.start_time ?? ""}
                            {item.end_time ? ` - ${item.end_time}` : ""}
                          </span>
                          <Icon size={20} strokeWidth={1.75} className="mt-0.5 text-muted-foreground" aria-label={t(`category.${item.category}`)} />
                          <div className={BODY}>
                            <p className={ITEM_TITLE}>
                              {item.title}
                              {item.status !== "planned" && (
                                <span className={item.status === "paid" ? BADGE.accent : BADGE.secondary}>
                                  {t(`itemStatus.${item.status}`)}
                                </span>
                              )}
                            </p>
                            {item.location && <p className={MUTED_SMALL}>{item.location}</p>}
                            {item.getting_there && (
                              <p className={`${MUTED_SMALL} flex items-center gap-1`}>
                                {item.transport_mode && <WayIcon size={16} strokeWidth={1.75} aria-hidden="true" className="shrink-0" />}
                                {item.getting_there}
                              </p>
                            )}
                            {item.note && <p className="text-sm">{item.note}</p>}
                          </div>
                          <div className="col-start-2 flex flex-col items-start sm:col-start-auto sm:items-end sm:text-right [&>span]:max-sm:items-start">
                            <Price
                              amount={String(item.price_per_person)}
                              currency={item.price_currency}
                              basis={item.price_basis}
                              sourceUrl={null}
                              currencies={currencies}
                              estimateStyle="symbol"
                            />
                          </div>
                        </li>
                      );
                    })}
                </ul>
              </li>
            ))}
          </ol>
        )}

        {tab === "transport" && (
          <div className="flex flex-col gap-6">
            {plan.transport_options.length === 0 ? (
              <p className={EMPTY}>{t("plan.transportEmpty")}</p>
            ) : (
              <TransportOptions options={plan.transport_options} currencies={currencies} />
            )}
            <section className="flex flex-col gap-3" aria-labelledby="plan-stay">
              <h3 id="plan-stay" className={TITLE.card}>
                {t("plan.stay")}
              </h3>
              {stays.length === 0 ? (
                <p className={EMPTY}>{t("plan.stayEmpty")}</p>
              ) : (
                <ul className={LIST}>
                  {stays.map((stay) => (
                    <li key={stay.id} className={ROW}>
                      <div className={BODY}>
                        <p className={`${MUTED_SMALL} tabular-nums`}>
                          {formatDay(stay.check_in, lang)} → {formatDay(stay.check_out, lang)}
                        </p>
                        <p className={ITEM_TITLE}>{stay.name}</p>
                        <p className={`${MUTED_SMALL} tabular-nums`}>
                          {[stay.area, t("plan.nights", { nights: tripDays(stay.check_in, stay.check_out) - 1, rooms: stay.rooms })].filter(Boolean).join(" · ")}
                        </p>
                      </div>
                      <div className={PRICE_COL}>
                        <Price
                          amount={String(stay.price_per_night)}
                          currency={stay.price_currency}
                          basis={stay.price_basis}
                          sourceUrl={null}
                          currencies={currencies}
                          estimateStyle="symbol"
                        />
                        <span className={MUTED_SMALL}>{t("plan.perNight")}</span>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        )}

        {tab === "checklist" && plan.checklist.length === 0 && <p className={EMPTY}>{t("plan.checklistEmpty")}</p>}
        {tab === "checklist" && plan.checklist.length > 0 && (
          <ul className={LIST}>
            {plan.checklist.map((entry) => (
              <li key={entry.id} className={ROW}>
                {entry.done ? (
                  <CircleCheck size={20} strokeWidth={1.75} className="text-primary" aria-label={t("plan.done")} />
                ) : (
                  <Circle size={20} strokeWidth={1.75} className="text-muted-foreground" aria-label={t("plan.todo")} />
                )}
                <p className={BODY}>{entry.label}</p>
                {entry.price_per_person > 0 && (
                  <div className={`${PRICE_COL} max-sm:pl-8`}>
                    <Price
                      amount={String(entry.price_per_person)}
                      currency={entry.price_currency}
                      basis="estimate"
                      sourceUrl={null}
                      currencies={currencies}
                      estimateStyle="symbol"
                    />
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </article>
  );
}
