import type { Leg, Plan, TransportOption } from "../api/api.types.ts";
import { formatDay } from "../format/dates.ts";
import { useLanguage, useT } from "../i18n/LanguageProvider.tsx";
import { categoryIcon } from "./categoryIcon.ts";
import { Price } from "./Price.tsx";
import { TITLE } from "../styles/recipes.ts";

const LEGS: Leg[] = ["outbound", "return", "local"];
const MINUTES_PER_HOUR = 60;
const MINUTES_PER_DAY = 24 * MINUTES_PER_HOUR;

interface Props {
  options: TransportOption[];
  currencies: Plan["currencies"];
}

// What the trip travels by and when: the chosen option of each leg, with its day, times and price
export function TransportOptions({ options, currencies }: Props) {
  const t = useT();
  const { lang } = useLanguage();
  const chosen = options.filter((option) => option.chosen);

  return (
    <div className="flex flex-col gap-6">
      {LEGS.flatMap((leg) => chosen.filter((option) => option.leg === leg)).map((option) => {
        const Icon = categoryIcon("transport", option.mode);
        const minutes = option.duration_minutes;
        const times = option.depart ? timeRange(option.depart.slice(11, 16), minutes) : null;
        return (
          <section key={option.id} className="flex flex-col gap-3" aria-labelledby={`leg-${option.id}`}>
            <h3 id={`leg-${option.id}`} className={TITLE.card}>
              {t(`leg.${option.leg}`)}
              {option.depart && <span className="font-normal text-muted-foreground"> · {formatDay(option.depart.slice(0, 10), lang)}</span>}
            </h3>
            <div className="flex flex-wrap items-start gap-3 rounded-md border border-border bg-card p-4 shadow-surface sm:flex-nowrap">
              <Icon size={20} strokeWidth={1.75} aria-hidden="true" className="mt-0.5 shrink-0 text-muted-foreground" />
              <div className="min-w-0 flex-1">
                {times && <p className="font-mono text-sm text-muted-foreground tabular-nums">{times}</p>}
                <p className="font-medium">{option.summary}</p>
                <p className="text-sm text-muted-foreground tabular-nums">
                  {[
                    t(`mode.${option.mode}`),
                    minutes !== null
                      ? t("plan.duration", { hours: Math.floor(minutes / MINUTES_PER_HOUR), minutes: minutes % MINUTES_PER_HOUR })
                      : null,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
              </div>
              <div className="flex max-sm:basis-full max-sm:pl-8 [&>span]:max-sm:items-start">
                <Price
                  amount={String(option.price_per_person)}
                  currency={option.price_currency}
                  basis={option.price_basis}
                  sourceUrl={null}
                  currencies={currencies}
                  estimateStyle="symbol"
                />
              </div>
            </div>
          </section>
        );
      })}
    </div>
  );
}

// "06:30 → 13:00", with "+1" when the arrival falls on the next day; the start alone without a duration
function timeRange(start: string, minutes: number | null): string {
  if (minutes === null) return start;
  const total = Number(start.slice(0, 2)) * MINUTES_PER_HOUR + Number(start.slice(3)) + minutes;
  const end = total % MINUTES_PER_DAY;
  const days = Math.floor(total / MINUTES_PER_DAY);
  const clock = `${String(Math.floor(end / MINUTES_PER_HOUR)).padStart(2, "0")}:${String(end % MINUTES_PER_HOUR).padStart(2, "0")}`;
  return `${start} → ${clock}${days > 0 ? ` +${days}` : ""}`;
}
