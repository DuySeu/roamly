import "@xyflow/react/dist/base.css";
import { Handle, type Node, type NodeProps, Position, ReactFlow } from "@xyflow/react";
import { useMemo } from "react";
import { useT } from "../i18n/LanguageProvider.tsx";
import { BUTTON, HELP, SURFACE } from "../styles/recipes.ts";
import { type GraphItem, type GraphLink, layoutGraph, NODE_HEIGHT, NODE_WIDTH } from "./layout.ts";

// The library wants an index signature on the data, which an interface does not have
type ItemNode = Node<Pick<GraphItem, "label" | "detail" | "group"> & { isSelected: boolean }, "item">;

const GROUP_CLASS: Record<GraphItem["group"], string> = {
  request: "bg-muted text-foreground",
  trip: "bg-secondary text-secondary-foreground",
  shared: "bg-accent text-accent-foreground",
};
// The library draws edges in its own greys unless told which tokens to use
const CANVAS =
  "h-96 overflow-hidden sm:h-[32rem] [--xy-background-color:transparent] [--xy-edge-stroke:var(--input)] [&_rect]:fill-card [&_text]:fill-muted-foreground [&_text]:text-xs";
const NODE_TYPES = { item: ItemBox };

interface Props {
  items: GraphItem[];
  links: GraphLink[];
  selected: string | null;
  onSelect(id: string): void;
}

// A read-only graph, and the same nodes as a list of buttons. Keyboards and screen readers use the
// list; the drawing is for the mouse and hidden from them
export function OntologyGraph({ items, links, selected, onSelect }: Props) {
  const t = useT();
  const places = useMemo(() => layoutGraph(items, links), [items, links]);

  const nodes = items.map(
    (item): ItemNode => ({
      id: item.id,
      type: "item",
      position: places.get(item.id) ?? { x: 0, y: 0 },
      width: NODE_WIDTH,
      height: NODE_HEIGHT,
      data: { label: item.label, detail: item.detail, group: item.group, isSelected: item.id === selected },
    }),
  );
  const edges = links.map((link) => ({ ...link, id: `${link.source}-${link.label}-${link.target}`, focusable: false }));

  return (
    <div className="flex min-w-0 flex-col gap-3">
      <div aria-hidden="true" className={`${SURFACE} ${CANVAS}`}>
        {/* A new set of nodes is a new drawing, fitted to the canvas again */}
        <ReactFlow
          key={items.map((item) => item.id).join()}
          nodes={nodes}
          edges={edges}
          nodeTypes={NODE_TYPES}
          onNodeClick={(_, node) => onSelect(node.id)}
          fitView
          minZoom={0.1}
          nodesDraggable={false}
          nodesConnectable={false}
          nodesFocusable={false}
          edgesFocusable={false}
          elementsSelectable={false}
          disableKeyboardA11y
          zoomOnScroll={false}
          preventScrolling={false}
          // The link of the attribution would be a tab stop inside hidden content
          proOptions={{ hideAttribution: true }}
        />
      </div>
      <p className={HELP} aria-hidden="true">
        {t("ontology.canvasHelp")}
      </p>
      <div role="group" aria-label={t("ontology.shownNodes")} className="flex max-h-60 flex-wrap gap-1 overflow-y-auto p-1">
        {items.map((item) => (
          <button
            key={item.id}
            type="button"
            aria-pressed={item.id === selected}
            className={`${BUTTON.ghost} max-w-full ${item.id === selected ? "bg-accent text-accent-foreground" : ""}`}
            onClick={() => onSelect(item.id)}
          >
            <span className="truncate">{item.label}</span>
            {item.detail && <> <span className="text-sm text-muted-foreground tabular-nums">{item.detail}</span></>}
          </button>
        ))}
      </div>
    </div>
  );
}

// One node of the drawing; edges end at its two invisible handles
function ItemBox({ data }: NodeProps<ItemNode>) {
  return (
    <div
      title={data.label}
      className={`flex size-full cursor-pointer flex-col justify-center rounded-sm border px-3 ${GROUP_CLASS[data.group]} ${data.isSelected ? "border-primary outline-2 outline-primary" : "border-border"}`}
    >
      <Handle type="target" position={Position.Left} className="opacity-0" isConnectable={false} />
      <span className="truncate text-sm font-medium">{data.label}</span>
      {data.detail && <span className="truncate text-xs tabular-nums">{data.detail}</span>}
      <Handle type="source" position={Position.Right} className="opacity-0" isConnectable={false} />
    </div>
  );
}
