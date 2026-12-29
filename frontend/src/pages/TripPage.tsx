import { MapPinOff, MessageCircle, SquarePen, X } from "lucide-react";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { flushSync } from "react-dom";
import { Link, useParams, useSearchParams } from "react-router";
import { ACTIVE_STATUSES } from "../api/api.types.ts";
import { ApiError } from "../api/client.ts";
import { useRetryTrip, useTrip } from "../api/trips.ts";
import { ChatHistoryMenu } from "../components/ChatHistoryMenu.tsx";
import { ChatPanel } from "../components/ChatPanel.tsx";
import { ExportButton } from "../components/ExportButton.tsx";
import { JobProgress } from "../components/JobProgress.tsx";
import { type PlanTab, parsePlanTab } from "../components/planTab.ts";
import { PlanView } from "../components/PlanView.tsx";
import { errorKey } from "../i18n/errorKey.ts";
import { useT } from "../i18n/LanguageProvider.tsx";
import { BANNER, BUTTON, EMPTY_STATE, SKELETON, TITLE } from "../styles/recipes.ts";

// Below this width the sidebar leaves no room for the chat column, so the chat moves into a sheet
const SMALL_SCREEN = "(max-width: 1279px)";
const CHAT_HEADER = "flex min-h-14 items-center justify-between gap-2 border-b border-border px-4 py-2";

interface ChatState {
  // Bumped to remount the chat (new or switched conversation), dropping its draft and any reply in flight
  key: number;
  conversationId: string | null;
  isOpen: boolean;
}

// One trip: job progress while it runs, the plan in tabs once there is one, the chat behind a floating button
export function TripPage() {
  const t = useT();
  const { tripId = "" } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const [chat, setChat] = useState<ChatState>({ key: 0, conversationId: null, isOpen: false });
  const sheetRef = useRef<HTMLDialogElement>(null);
  const openerRef = useRef<HTMLButtonElement>(null);
  const isSmall = useSyncExternalStore(subscribeSmallScreen, isSmallScreen, () => false);
  const trip = useTrip(tripId);
  const retry = useRetryTrip();
  const tab = parsePlanTab(searchParams.get("tab"));

  // Open the chat on an empty conversation; it is created on the first send
  const startNewChat = () => {
    setChat((prev) => ({ key: prev.key + 1, conversationId: null, isOpen: true }));
  };

  // Show an existing conversation in the open chat
  const openConversation = (conversationId: string) => {
    setChat((prev) => ({ ...prev, key: prev.key + 1, conversationId }));
  };

  // Hide the wide panel (it stays mounted so a reply in flight still lands) and give focus back to the button
  const closeChat = () => {
    flushSync(() => setChat((prev) => ({ ...prev, isOpen: false })));
    openerRef.current?.focus();
  };

  // Close the sheet; its close event then clears the open flag and refocuses the button
  const closeSheet = () => sheetRef.current?.close();

  // Show the sheet whenever the chat is open on a small screen, also after the window shrinks under 1280px
  useEffect(() => {
    const sheet = sheetRef.current;
    if (isSmall && chat.isOpen && sheet && !sheet.open) sheet.showModal();
  }, [isSmall, chat.isOpen]);

  // Keep the tab in the URL without adding a history entry per switch
  const handleTabChange = (next: PlanTab) => {
    setSearchParams(
      (prev) => {
        const params = new URLSearchParams(prev);
        params.set("tab", next);
        return params;
      },
      { replace: true },
    );
  };

  if (trip.isPending) return <div className={`${SKELETON} h-[480px]`} aria-label={t("home.loading")} />;

  if (trip.isError) {
    const isMissing = trip.error instanceof ApiError && trip.error.status === 404;
    return (
      <section className={EMPTY_STATE}>
        <MapPinOff size={48} strokeWidth={1.75} aria-hidden="true" />
        <h1 className={TITLE.section}>{isMissing ? t("trip.notFound") : t(errorKey(trip.error))}</h1>
        {isMissing ? (
          <>
            <p className="text-muted-foreground">{t("trip.notFoundBody")}</p>
            <Link to="/" className={BUTTON.primary}>
              {t("notFound.home")}
            </Link>
          </>
        ) : (
          <button type="button" className={BUTTON.primary} onClick={() => trip.refetch()}>
            {t("common.retry")}
          </button>
        )}
      </section>
    );
  }

  const data = trip.data;
  const isActive = (ACTIVE_STATUSES as readonly string[]).includes(data.status);
  const hasPlan = data.plan !== null;
  const isPanelOpen = chat.isOpen && !isSmall;
  // The chat mounts on the first open and then stays, hidden while closed, until the next new chat
  const hasChat = chat.key > 0;

  const chatPanel = (
    <ChatPanel
      key={chat.key}
      conversationId={chat.conversationId}
      trip={{ id: data.id, planRevision: data.plan_revision, origin: data.origin, startDate: data.start_date, endDate: data.end_date }}
      disabledReason={hasPlan ? null : "chat.disabledFirstPlan"}
      onConversationCreated={(conversationId) => setChat((prev) => ({ ...prev, conversationId }))}
    />
  );

  return (
    <div className={`grid items-start gap-8 ${isPanelOpen ? "grid-cols-[minmax(0,1fr)_var(--shell-chat-panel)]" : "grid-cols-1"}`}>
      <div className="flex w-full min-w-0 flex-col gap-6 pb-20">
        {(isActive || data.status === "failed") && (
          <JobProgress
            status={data.status}
            failureReason={data.failure_reason}
            hasPlan={hasPlan}
            isRetrying={retry.isPending}
            onRetry={() => retry.mutate(data.id)}
          />
        )}
        {retry.isError && (
          <p className={BANNER.warning} role="alert">
            {t(errorKey(retry.error))}
          </p>
        )}
        {data.plan !== null && (
          <PlanView
            trip={{ ...data, plan: data.plan }}
            tab={tab}
            onTabChange={handleTabChange}
            actions={<ExportButton tripId={data.id} isDisabled={false} />}
          />
        )}
      </div>

      {!isPanelOpen && (
        <button
          ref={openerRef}
          type="button"
          className={`${BUTTON.primary} fixed right-4 bottom-4 z-[15] min-h-12 rounded-full shadow-raised`}
          onClick={startNewChat}
        >
          <MessageCircle size={20} strokeWidth={1.75} aria-hidden="true" />
          {t("chat.open")}
        </button>
      )}

      {isSmall ? (
        <dialog
          ref={sheetRef}
          className="mx-0 mt-auto mb-0 h-[85vh] max-h-[85vh] w-full max-w-full flex-col rounded-t-lg border border-b-0 border-border bg-card p-0 text-card-foreground shadow-raised open:flex open:animate-sheet-in"
          aria-labelledby="chat-title"
          onClose={() => {
            setChat((prev) => ({ ...prev, isOpen: false }));
            openerRef.current?.focus();
          }}
        >
          <ChatHeader activeId={chat.conversationId} onPick={openConversation} onNew={startNewChat} onClose={closeSheet} />
          {hasChat && chatPanel}
        </dialog>
      ) : (
        hasChat && (
          <aside
            hidden={!chat.isOpen}
            className="sticky top-8 flex h-[calc(100dvh-4rem)] flex-col overflow-hidden rounded-md border border-border bg-card text-card-foreground shadow-surface"
            aria-labelledby="chat-title"
          >
            <ChatHeader activeId={chat.conversationId} onPick={openConversation} onNew={startNewChat} onClose={closeChat} />
            {chatPanel}
          </aside>
        )
      )}
    </div>
  );
}

interface ChatHeaderProps {
  activeId: string | null;
  onPick(conversationId: string): void;
  onNew(): void;
  onClose(): void;
}

// The trip chat's header: title, history, new chat and close
function ChatHeader({ activeId, onPick, onNew, onClose }: ChatHeaderProps) {
  const t = useT();
  return (
    <header className={CHAT_HEADER}>
      <h2 id="chat-title" className={`${TITLE.card} flex-1`}>
        {t("chat.title")}
      </h2>
      <ChatHistoryMenu activeId={activeId} onPick={onPick} />
      <button type="button" className={BUTTON.icon} aria-label={t("chat.new")} onClick={onNew}>
        <SquarePen size={20} strokeWidth={1.75} />
      </button>
      <button type="button" className={BUTTON.icon} aria-label={t("common.close")} onClick={onClose}>
        <X size={20} strokeWidth={1.75} />
      </button>
    </header>
  );
}

// Whether the chat lives in a bottom sheet (below 1024px)
function isSmallScreen(): boolean {
  return window.matchMedia?.(SMALL_SCREEN).matches ?? false;
}

// Follow the breakpoint
function subscribeSmallScreen(onChange: () => void): () => void {
  const query = window.matchMedia?.(SMALL_SCREEN);
  query?.addEventListener("change", onChange);
  return () => query?.removeEventListener("change", onChange);
}
