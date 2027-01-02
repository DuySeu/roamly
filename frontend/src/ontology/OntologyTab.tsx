import { Waypoints } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useMemo, useState } from "react";
import type { OntologySchema } from "../api/api.types.ts";
import { useOntology } from "../api/ontology.ts";
import { EmptyState } from "../components/EmptyState.tsx";
import { Failure } from "../components/Failure.tsx";
import { locale } from "../format/dates.ts";
import { errorKey } from "../i18n/errorKey.ts";
import { useLanguage, useT } from "../i18n/LanguageProvider.tsx";
import { BUTTON, CARD, HELP, SKELETON } from "../styles/recipes.ts";
import { DataView } from "./DataView.tsx";
import type { GraphItem, GraphLink } from "./layout.ts";
import { NodeDetails, SPLIT } from "./NodeDetails.tsx";
import { OntologyGraph } from "./OntologyGraph.tsx";

const IMPORT_COMMAND = "PYTHONPATH=src python scripts/import_trips.py <folder>";
const VIEWS = ["schema", "data"] as const;

// The shared collection of real trips: how its types are linked, and the nodes themselves
export function OntologyTab() {
  const t = useT();
  const queryClient = useQueryClient();
  const [view, setView] = useState<(typeof VIEWS)[number]>("schema");
  const [resets, setResets] = useState(0);
  const schema = useOntology();

  // Ids change with every import, so nothing loaded before it can be opened any more
  const handleGone = useCallback(() => {
    setResets((count) => count + 1);
    void queryClient.resetQueries({ queryKey: ["ontology"] });
  }, [queryClient]);

  if (schema.isPending) return <div className={`${SKELETON} h-96`} aria-label={t("home.loading")} />;
  if (schema.isError) return <Failure message={t(errorKey(schema.error))} onRetry={() => schema.refetch()} />;
  if (schema.data.nodes.every((node) => !node.count)) {
    return <EmptyState icon={Waypoints} text={t("ontology.empty")} action={<code className="font-mono text-sm wrap-anywhere">{IMPORT_COMMAND}</code>} />;
  }
  return (
    <div className="flex flex-col gap-4">
      <div className="flex gap-1" role="group" aria-label={t("ontology.view")}>
        {VIEWS.map((id) => (
          <button
            key={id}
            type="button"
            aria-pressed={id === view}
            className={`${BUTTON.ghost} ${id === view ? "bg-accent text-accent-foreground" : ""}`}
            onClick={() => setView(id)}
          >
            {t(`ontology.view.${id}`)}
          </button>
        ))}
      </div>
      {resets > 0 && (
        <p role="status" className={HELP}>
          {t("ontology.reset")}
        </p>
      )}
      {view === "schema" ? <SchemaView schema={schema.data} /> : <DataView key={resets} schema={schema.data} onGone={handleGone} />}
    </div>
  );
}

// One node per type with its count, one line per edge
function SchemaView({ schema }: { schema: OntologySchema }) {
  const t = useT();
  const { lang } = useLanguage();
  const [selected, setSelected] = useState<string | null>(null);
  const items = useMemo(() => {
    const n = new Intl.NumberFormat(locale(lang));
    return schema.nodes.map((node): GraphItem => ({ id: node.type, label: node.label[lang], detail: node.count === null ? "" : n.format(node.count), group: node.group }));
  }, [schema, lang]);
  const links = useMemo(() => schema.edges.map((edge): GraphLink => ({ source: edge.source, target: edge.target, label: edge.label[lang] })), [schema, lang]);

  const type = schema.nodes.find((node) => node.type === selected);
  const nameOf = (id: string) => schema.nodes.find((node) => node.type === id)?.label[lang] ?? id;

  return (
    <div className={SPLIT}>
      <OntologyGraph items={items} links={links} selected={selected} onSelect={setSelected} />
      {type === undefined ? (
        <p className={`${CARD} ${HELP}`}>{t("ontology.pickType")}</p>
      ) : (
        <NodeDetails
          title={type.label[lang]}
          rows={type.props.map((prop) => ({ name: prop.name, label: prop.label[lang], value: t(`ontology.propType.${prop.type}`) }))}
          emptyText={t("ontology.noProps")}
          linksTitle={t("ontology.links")}
          links={schema.edges
            .filter((edge) => edge.source === type.type || edge.target === type.type)
            .map((edge) => ({ id: `${edge.source}-${edge.type}-${edge.target}`, text: `${nameOf(edge.source)} → ${edge.label[lang]} → ${nameOf(edge.target)}` }))}
        />
      )}
    </div>
  );
}
