import { type ReactNode, useId } from "react";
import { CARD, HELP, TITLE } from "../styles/recipes.ts";

// A graph with its details: side by side, or the details below on a phone
export const SPLIT = "grid items-start gap-4 sm:grid-cols-[minmax(0,1fr)_18rem]";

interface Props {
  title: string;
  kind?: string;
  rows: { name: string; label: string; value: string }[];
  emptyText: string;
  linksTitle: string;
  links: { id: string; text: string }[];
  children?: ReactNode;
}

// The card beside a graph: what is known about the selected node, and its links in words
export function NodeDetails({ title, kind, rows, emptyText, linksTitle, links, children }: Props) {
  const titleId = useId();
  return (
    <section aria-labelledby={titleId} className={`${CARD} flex min-w-0 flex-col gap-4`}>
      <div>
        <h3 id={titleId} className={`${TITLE.card} wrap-anywhere`}>
          {title}
        </h3>
        {kind && <p className={HELP}>{kind}</p>}
      </div>
      {children}
      {rows.length === 0 ? (
        <p className={HELP}>{emptyText}</p>
      ) : (
        <dl className="flex flex-col gap-2 text-sm">
          {rows.map((row) => (
            <div key={row.name}>
              <dt className="text-muted-foreground">{row.label}</dt>
              <dd className="whitespace-pre-line tabular-nums wrap-anywhere">{row.value}</dd>
            </div>
          ))}
        </dl>
      )}
      {links.length > 0 && (
        <div className="flex flex-col gap-1 text-sm">
          <h4 className="font-medium">{linksTitle}</h4>
          <ul className="max-h-60 overflow-y-auto">
            {links.map((link) => (
              <li key={link.id} className="text-muted-foreground wrap-anywhere">
                {link.text}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
