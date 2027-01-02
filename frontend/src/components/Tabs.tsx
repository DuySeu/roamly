import type { KeyboardEvent, ReactNode } from "react";

const TAB = "inline-flex min-h-11 shrink-0 cursor-pointer items-center gap-2 border-b-2 px-4 font-medium whitespace-nowrap";

interface TabItem<T extends string> {
  id: T;
  label: string;
  extra?: ReactNode;
}

interface Props<T extends string> {
  idPrefix: string;
  label: string;
  items: TabItem<T>[];
  active: T;
  onChange(id: T): void;
}

// A tab bar; arrow keys, Home and End move between the tabs. The open panel needs the id
// `${idPrefix}-panel-${id}` and is labelled by `${idPrefix}-tab-${id}`
export function Tabs<T extends string>({ idPrefix, label, items, active, onChange }: Props<T>) {
  // Pick the tab a key points at, then focus it
  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const index = items.findIndex((item) => item.id === active);
    const last = items.length - 1;
    const next = { ArrowLeft: index === 0 ? last : index - 1, ArrowRight: index === last ? 0 : index + 1, Home: 0, End: last }[event.key];
    const tab = next === undefined ? undefined : items[next];
    if (tab === undefined) return;
    event.preventDefault();
    onChange(tab.id);
    document.getElementById(`${idPrefix}-tab-${tab.id}`)?.focus();
  };

  return (
    <div role="tablist" aria-label={label} className="flex overflow-x-auto border-b border-border" onKeyDown={handleKeyDown}>
      {items.map((item) => {
        const isActive = item.id === active;
        return (
          <button
            key={item.id}
            type="button"
            role="tab"
            id={`${idPrefix}-tab-${item.id}`}
            aria-controls={isActive ? `${idPrefix}-panel-${item.id}` : undefined}
            aria-selected={isActive}
            tabIndex={isActive ? 0 : -1}
            className={`${TAB} ${isActive ? "border-primary text-primary" : "border-transparent text-muted-foreground hover:text-foreground"}`}
            onClick={() => onChange(item.id)}
          >
            {item.label}
            {item.extra}
          </button>
        );
      })}
    </div>
  );
}
