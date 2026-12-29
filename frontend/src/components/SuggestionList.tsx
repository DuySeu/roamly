import { useId } from "react";
import type { SuggestionCard as Card, SuggestionRanking } from "../api/api.types.ts";
import { useT } from "../i18n/LanguageProvider.tsx";
import { TITLE } from "../styles/recipes.ts";
import { SuggestionCard } from "./SuggestionCard.tsx";

const CELL = "px-3 py-2 text-left align-top wrap-anywhere";

interface Props {
  cards: Card[];
  rankings: SuggestionRanking[];
  isBusy: boolean;
  onPlan(card: Card): void;
}

// The suggested destinations as a numbered comparison, then which of them suits each need best
export function SuggestionList({ cards, rankings, isBusy, onPlan }: Props) {
  const t = useT();
  const rankingId = useId();
  const names = new Set(cards.map((card) => card.name));
  // The table never names a place the list does not show
  const rows = rankings
    .map((row) => ({ ...row, places: row.places.filter((place) => names.has(place)) }))
    .filter((row) => row.places.length > 0);

  return (
    <div className="flex flex-col gap-6">
      <section className="flex flex-col gap-4">
        {cards.length > 1 && <h2 className={TITLE.section}>{t("suggestion.compare", { count: cards.length })}</h2>}
        <ol className="flex flex-col divide-y divide-border">
          {cards.map((card, index) => (
            <li key={`${card.name}-${card.country_code}`} className="py-5 first:pt-0 last:pb-0">
              <SuggestionCard card={card} number={index + 1} isBusy={isBusy} onPlan={onPlan} />
            </li>
          ))}
        </ol>
      </section>
      {rows.length > 0 && (
        <section className="flex flex-col gap-4">
          <h2 id={rankingId} className={TITLE.section}>
            {t("suggestion.ranking")}
          </h2>
          <table className="w-full table-fixed border-collapse" aria-labelledby={rankingId}>
            <thead>
              <tr className="border-b border-input text-sm text-muted-foreground">
                <th scope="col" className={`${CELL} font-medium`}>
                  {t("suggestion.criterion")}
                </th>
                <th scope="col" className={`${CELL} font-medium`}>
                  {t("suggestion.bestPlace")}
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {rows.map((row) => (
                <tr key={row.criterion}>
                  <th scope="row" className={`${CELL} font-normal`}>
                    {row.criterion}
                  </th>
                  <td className={`${CELL} font-medium`}>{row.places.join(" / ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </div>
  );
}
