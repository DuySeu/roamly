import { ExternalLink } from "lucide-react";
import { useId } from "react";
import type { SuggestionCard as Card, RealTrips } from "../api/api.types.ts";
import { sourceLabel } from "../chat/citations.ts";
import { formatMonths, locale } from "../format/dates.ts";
import { formatMoney } from "../format/money.ts";
import { useLanguage, useT } from "../i18n/LanguageProvider.tsx";
import { BADGE, BUTTON, TITLE } from "../styles/recipes.ts";

const LINES = ["scenery", "relaxation", "experience", "downside"] as const;

interface Props {
  card: Card;
  // Its place in the list, from 1
  number: number;
  isBusy: boolean;
  onPlan(card: Card): void;
}

// One suggested destination in the comparison list: how well it fits, what it offers and its downside,
// then length, rough cost and best months, what real trips there cost, its sources, and a way to plan it
export function SuggestionCard({ card, number, isBusy, onPlan }: Props) {
  const t = useT();
  const titleId = useId();
  const { lang } = useLanguage();
  const sources = card.sources ?? [];
  const lines = LINES.filter((line) => card[line]);
  const country = new Intl.DisplayNames([locale(lang)], { type: "region" }).of(card.country_code) ?? card.country_code;
  const facts = [
    t("suggestion.days", { count: card.length_days }),
    t("suggestion.cost", { amount: formatMoney(card.est_cost_per_person_vnd, "VND", lang) }),
    card.best_months.length > 0 ? t("suggestion.bestMonths", { months: formatMonths(card.best_months, lang) }) : null,
  ].filter(Boolean);

  return (
    <article className="flex flex-col gap-2 wrap-anywhere" aria-labelledby={titleId}>
      <header className="flex flex-col items-start gap-1">
        <div className="flex flex-wrap items-baseline gap-x-2">
          <h3 id={titleId} className={TITLE.card}>
            <span aria-hidden="true">{number}. </span>
            {card.name}
          </h3>
          <p className="text-sm text-muted-foreground">{country}</p>
        </div>
        {card.fit && (
          <p className={`${card.fit.level === "good" ? BADGE.success : BADGE.warning} py-0.5 whitespace-normal!`}>{card.fit.label}</p>
        )}
      </header>
      {lines.length > 0 ? (
        <ul className="flex list-disc flex-col gap-1 pl-5">
          {lines.map((line) => (
            <li key={line}>
              <span className="font-medium">{t(`suggestion.${line}`)}:</span> {card[line]}
            </li>
          ))}
        </ul>
      ) : (
        <Reasons card={card} />
      )}
      {card.fit_if && <p className="text-sm text-muted-foreground">{t("suggestion.fitIf", { when: card.fit_if })}</p>}
      <p className="text-sm font-medium tabular-nums">{facts.join(" · ")}</p>
      {card.real_trips && <RealTripLine real={card.real_trips} />}
      {sources.length > 0 ? (
        <div className="flex flex-col gap-1 text-sm">
          <p className="text-muted-foreground">{t("suggestion.sources")}</p>
          <ul className="flex flex-col gap-1">
            {sources.map((source) => (
              <li key={source.url} className="flex">
                <a
                  className="inline-flex min-w-0 items-center gap-1 font-medium text-primary underline underline-offset-3 [&>svg]:shrink-0"
                  href={source.url}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  <span className="truncate">{sourceLabel(source)}</span>
                  <ExternalLink size={14} strokeWidth={1.75} aria-hidden="true" />
                </a>
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">{t("suggestion.noSources")}</p>
      )}
      <button type="button" className={`${BUTTON.primary} mt-1 self-start`} disabled={isBusy} onClick={() => onPlan(card)}>
        {t("suggestion.plan")}
      </button>
    </article>
  );
}

// How many real trips went there, what they cost per person and how long they were
function RealTripLine({ real }: { real: RealTrips }) {
  const t = useT();
  const { lang } = useLanguage();
  const cost =
    real.basis !== null && real.cost_per_person_vnd !== null
      ? t(`suggestion.realCost.${real.basis}`, { amount: formatMoney(real.cost_per_person_vnd, "VND", lang) })
      : null;
  const facts = [
    cost,
    t("suggestion.realDays", { days: real.min_days === real.max_days ? real.min_days : `${real.min_days}-${real.max_days}` }),
  ]
    .filter(Boolean)
    .join(", ");
  return (
    <p className="text-sm text-muted-foreground tabular-nums">
      {t("suggestion.realTrips", { count: real.trips, facts: cost && !real.includes_travel ? t("suggestion.realNoTravel", { facts }) : facts })}
    </p>
  );
}

// A card saved before the comparison lines: why it fits and its highlights
function Reasons({ card }: { card: Card }) {
  const highlights = card.highlights ?? [];
  return (
    <>
      <p>{card.why}</p>
      {highlights.length > 0 && (
        <ul className="flex flex-wrap gap-2">
          {highlights.map((highlight) => (
            <li key={highlight} className={`${BADGE.muted} whitespace-normal!`}>
              {highlight}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
