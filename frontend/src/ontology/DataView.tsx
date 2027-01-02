import { useEffect, useId, useMemo, useState } from "react";
import type { Language, OntologyNode, OntologyProp, OntologySchema, RealTrips } from "../api/api.types.ts";
import { ApiError } from "../api/client.ts";
import { useOntologyNode, useOntologyNodes } from "../api/ontology.ts";
import { Failure } from "../components/Failure.tsx";
import { formatDay, locale } from "../format/dates.ts";
import { formatMoney } from "../format/money.ts";
import { errorKey } from "../i18n/errorKey.ts";
import { type MessageKey, type Translate, useLanguage, useT } from "../i18n/LanguageProvider.tsx";
import { CARD, FIELD, HELP, INPUT, LABEL, SKELETON } from "../styles/recipes.ts";
import { expand, startWith } from "./explore.ts";
import type { GraphItem, GraphLink } from "./layout.ts";
import { NodeDetails, SPLIT } from "./NodeDetails.tsx";
import { OntologyGraph } from "./OntologyGraph.tsx";

const START_TYPE = "Destination";
const DEBOUNCE_MS = 300;
const MAX_QUERY = 100;
const NOT_FOUND = 404;
// Values the import stores as codes, by "property.value"; any other text is shown as it is
const VALUE_KEY: Record<string, MessageKey> = {
  "category.transport": "category.transport",
  "category.accommodation": "category.accommodation",
  "category.food": "category.food",
  "category.shopping": "category.shopping",
  "category.service": "category.service",
  "category.sightseeing": "category.sightseeing",
  "kind.actual": "ontology.value.actual",
  "kind.planned": "ontology.value.planned",
  "group.solo": "ontology.value.solo",
  "group.couple": "ontology.value.couple",
  "group.family": "ontology.value.family",
  "group.friends": "ontology.value.friends",
};

interface Props {
  schema: OntologySchema;
  // A node that was on screen is no longer stored: its id changed with a new import
  onGone(): void;
}

// The stored nodes, from the destinations or from a search, opened one node at a time
export function DataView({ schema, onGone }: Props) {
  const t = useT();
  const inputId = useId();
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  const nodes = useOntologyNodes(query === "" ? START_TYPE : null, query);

  // Search only once typing pauses
  useEffect(() => {
    const timer = setTimeout(() => setQuery(text.trim()), DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [text]);

  return (
    <div className="flex flex-col gap-4">
      <div className={`${FIELD} sm:max-w-sm`}>
        <label htmlFor={inputId} className={LABEL}>
          {t("ontology.search")}
        </label>
        <input id={inputId} className={INPUT} autoComplete="off" maxLength={MAX_QUERY} value={text} onChange={(event) => setText(event.target.value)} />
      </div>
      {nodes.isPending ? (
        <div className={`${SKELETON} h-96`} aria-label={t("home.loading")} />
      ) : nodes.isError ? (
        <Failure message={t(errorKey(nodes.error))} onRetry={() => nodes.refetch()} />
      ) : nodes.data.length === 0 ? (
        <p className={HELP}>{t("ontology.noMatch", { query })}</p>
      ) : (
        <Explorer key={`${query}/${nodes.data.map((node) => node.id).join()}`} schema={schema} start={nodes.data} onGone={onGone} />
      )}
    </div>
  );
}

// The graph that grows from the start nodes as they are selected
function Explorer({ schema, start, onGone }: Props & { start: OntologyNode[] }) {
  const t = useT();
  const { lang } = useLanguage();
  const [explored, setExplored] = useState(() => startWith(start));
  const [selected, setSelected] = useState<number | null>(null);
  const [lastDetail, setLastDetail] = useState<unknown>(undefined);
  const detail = useOntologyNode(selected);

  // Add the neighbours as soon as they are loaded
  if (detail.data && detail.data !== lastDetail) {
    setLastDetail(detail.data);
    setExplored(expand(explored, detail.data));
  }

  const items = useMemo(() => {
    const typeName = new Map(schema.nodes.map((node) => [node.type, node]));
    return [...explored.nodes.values()].map((node): GraphItem => {
      const type = typeName.get(node.type);
      return { id: String(node.id), label: node.label, detail: type?.label[lang] ?? node.type, group: type?.group ?? "shared" };
    });
  }, [explored, schema, lang]);
  const links = useMemo(() => {
    const edgeName = new Map(schema.edges.map((edge) => [edge.type, edge.label[lang]]));
    return explored.edges.map((edge): GraphLink => ({ source: String(edge.source), target: String(edge.target), label: edgeName.get(edge.type) ?? edge.type }));
  }, [explored, schema, lang]);

  const isGone = detail.error instanceof ApiError && detail.error.status === NOT_FOUND;
  useEffect(() => {
    if (isGone) onGone();
  }, [isGone, onGone]);

  const node = selected === null ? undefined : explored.nodes.get(selected);
  const type = schema.nodes.find((entry) => entry.type === node?.type);
  const nameOf = (id: string) => explored.nodes.get(Number(id))?.label ?? id;
  const realTrips = detail.data?.real_trips;

  return (
    <div className={SPLIT}>
      <OntologyGraph items={items} links={links} selected={selected === null ? null : String(selected)} onSelect={(id) => setSelected(Number(id))} />
      {node === undefined ? (
        <p className={`${CARD} ${HELP}`}>{t("ontology.pickNode")}</p>
      ) : (
        <NodeDetails
          title={node.label}
          kind={type?.label[lang] ?? node.type}
          rows={[
            ...(realTrips ? realTripRows(realTrips, t, lang) : []),
            ...(type?.props ?? [])
              .filter((prop) => node.props[prop.name] !== undefined && node.props[prop.name] !== node.label)
              .map((prop) => ({ name: prop.name, label: prop.label[lang], value: propValue(prop, node.props[prop.name] ?? "", t, lang) })),
          ]}
          emptyText={t("ontology.noProps")}
          linksTitle={t("ontology.links")}
          links={links
            .filter((link) => link.source === String(selected) || link.target === String(selected))
            .map((link) => ({ id: `${link.source}-${link.label}-${link.target}`, text: `${nameOf(link.source)} → ${link.label} → ${nameOf(link.target)}` }))}
        >
          {detail.isError && !isGone && <Failure message={t(errorKey(detail.error))} onRetry={() => detail.refetch()} />}
          {detail.data?.truncated && <p className={HELP}>{t("ontology.truncated")}</p>}
        </NodeDetails>
      )}
    </div>
  );
}

// What the real trips to a destination show; the cost always says what it is based on
function realTripRows(facts: RealTrips, t: Translate, lang: Language) {
  const days = facts.min_days === facts.max_days ? String(facts.min_days) : `${facts.min_days}-${facts.max_days}`;
  const notes = [facts.basis === null ? null : t(`ontology.cost.${facts.basis}`), facts.includes_travel ? null : t("ontology.cost.noTravel")].filter(Boolean);
  return [
    { name: "real_trips", label: t("ontology.realTrips"), value: String(facts.trips) },
    { name: "real_days", label: t("ontology.realDays"), value: days },
    ...(facts.cost_per_person_vnd === null
      ? []
      : [{ name: "real_cost", label: t("ontology.costPerPerson"), value: `${formatMoney(facts.cost_per_person_vnd, "VND", lang)} (${notes.join(", ")})` }]),
  ];
}

// A property's value in words, by its type
function propValue(prop: OntologyProp, value: string | number, t: Translate, lang: Language): string {
  if (prop.type === "money") return formatMoney(value, "VND", lang);
  if (prop.type === "date") return `${formatDay(String(value), lang)}, ${String(value).slice(0, 4)}`;
  if (typeof value === "number") return new Intl.NumberFormat(locale(lang)).format(value);
  const key = VALUE_KEY[`${prop.name}.${value}`];
  return key ? t(key) : value;
}
