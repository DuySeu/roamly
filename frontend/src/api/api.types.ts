// The API contract the client codes against. If the backend picks other field names,
// only this file and src/mocks/fixtures.ts change.

export const TRAVEL_STYLES = [
  "relax",
  "adventure",
  "culture",
  "food",
  "nature",
  "nightlife",
  "shopping",
  "luxury",
  "budget",
] as const;
export const TRANSPORT_MODES = ["flight", "train", "bus", "car", "motorbike", "boat", "walk"] as const;
// What the visitor can pick for a long leg, and for getting around at the destination
export const LEG_MODES = ["flight", "train", "bus", "car", "motorbike", "boat"] as const;
export const LOCAL_MODES = ["walk", "motorbike", "car", "bus"] as const;
export const ACTIVE_STATUSES = ["queued", "researching", "planning"] as const;
export const CHAT_EVENT_TYPES = ["token", "plan", "metadata", "progress", "error", "done"] as const;

export type TravelStyle = (typeof TRAVEL_STYLES)[number];
export type TransportMode = (typeof TRANSPORT_MODES)[number];
export type LegMode = (typeof LEG_MODES)[number];
export type LocalMode = (typeof LOCAL_MODES)[number];
export type TripStatus = (typeof ACTIVE_STATUSES)[number] | "ready" | "failed";
export type Category = "transport" | "accommodation" | "food" | "shopping" | "service" | "sightseeing";
export type BudgetScope = "per_person" | "total";
export type Language = "en" | "vi";
export type PriceBasis = "source" | "estimate" | "visitor";
export type ItemStatus = "planned" | "booked" | "paid";
export type WeatherBasis = "forecast" | "typical";
export type Leg = "outbound" | "return" | "local";
export type TripStage = "researching" | "planning" | "validating";
export type MessageIntent = "advice" | "discover" | "booking_search" | "create_trip" | "edit_plan";

export interface ErrorBody {
  code: string;
  message: string;
  blocked_until?: string;
}

export interface PageMeta {
  total: number;
  limit: number;
  offset: number;
}

export interface ApiResponse<T> {
  success: boolean;
  data: T | null;
  error: ErrorBody | null;
  meta: PageMeta | null;
}

export interface User {
  id: string;
  name: string;
  created_at: string;
  trip_count: number;
}

export interface Place {
  name: string;
  country_code: string;
  admin1: string | null;
  lat: number;
  lon: number;
}

// GET /weather/current - the visitor's city and its weather now; weather is null when it could not be read
export interface CurrentLocation {
  city: string;
  country_code: string;
  weather: { temperature_c: number; weather_code: number; summary: string } | null;
}

export interface Destination {
  name: string;
  country_code: string;
  lat: number;
  lon: number;
}

export interface Currencies {
  home: "VND";
  local: string | null;
  local_to_home_rate: number | null;
  rate_date: string | null;
}

export interface Weather {
  summary: string;
  temp_min_c: number;
  temp_max_c: number;
  precip_mm: number;
  basis: WeatherBasis;
}

export interface PlanItem {
  id: string;
  start_time: string | null;
  end_time: string | null;
  title: string;
  description: string | null;
  location: string | null;
  category: Category;
  transport_mode: TransportMode | null;
  price_per_person: number;
  price_currency: string;
  price_basis: PriceBasis;
  source_id: number | null;
  status: ItemStatus;
  note: string | null;
  option_id: string | null;
  getting_there: string | null;
}

export interface PlanDay {
  date: string;
  theme: string;
  weather: Weather | null;
  items: PlanItem[];
}

export interface TransportOption {
  id: string;
  leg: Leg;
  mode: TransportMode;
  summary: string;
  depart: string | null;
  duration_minutes: number | null;
  price_per_person: number;
  price_currency: string;
  price_basis: PriceBasis;
  source_id: number | null;
  pros: string;
  cons: string;
  chosen: boolean;
}

export interface Accommodation {
  id: string;
  name: string;
  area: string;
  check_in: string;
  check_out: string;
  price_per_night: number;
  price_currency: string;
  rooms: number;
  price_basis: PriceBasis;
  source_id: number | null;
  chosen: boolean;
}

export interface ChecklistItem {
  id: string;
  label: string;
  category: Category;
  price_per_person: number;
  price_currency: string;
  done: boolean;
}

export interface PlanWarning {
  code: string;
  message: string;
}

export interface Plan {
  title: string;
  summary: string;
  currencies: Currencies;
  days: PlanDay[];
  transport_options: TransportOption[];
  accommodation: Accommodation[];
  checklist: ChecklistItem[];
  warnings: PlanWarning[];
  // Notes about the destination from the tips research; empty for plans made before it
  tips: string[];
}

// One long leg the visitor has fixed; a missing time or price is null
export interface LegChoice {
  mode: LegMode;
  depart_time: string | null;
  price_per_person: string | null;
}

export interface TransportChoice {
  outbound: LegChoice;
  return: LegChoice;
  local_mode: LocalMode;
}

export interface StayChoice {
  text: string;
  price_per_night: string | null;
}

export interface Trip {
  id: string;
  destination: Destination;
  origin: string;
  start_date: string;
  end_date: string;
  travelers: number;
  travel_styles: TravelStyle[];
  // Both null: the visitor left the budget to the AI
  budget_amount: string | null;
  budget_scope: BudgetScope | null;
  local_currency: string | null;
  language: Language;
  notes: string | null;
  // Null: the visitor left it to the AI
  transport: TransportChoice | null;
  stay: StayChoice | null;
  status: TripStatus;
  stage: TripStage | null;
  failure_reason: string | null;
  plan: Plan | null;
  total_cost_vnd: string | null;
  over_budget: boolean | null;
  plan_revision: number;
  created_at: string;
  updated_at: string;
}

// One row of GET /users/{id}/trips
export type TripSummary = Pick<
  Trip,
  "id" | "destination" | "start_date" | "end_date" | "travelers" | "status" | "total_cost_vnd" | "over_budget" | "created_at" | "updated_at"
>;

// What POST /trips and POST /trips/{id}/retry return: where to poll
export interface TripCreated {
  id: string;
  status: TripStatus;
}

export interface CreateTripBody {
  user_id: string;
  destination: Destination;
  origin: string;
  start_date: string;
  end_date: string;
  travelers: number;
  travel_styles: TravelStyle[];
  // Both null: the visitor left the budget to the AI
  budget_amount: string | null;
  budget_scope: BudgetScope | null;
  language: Language;
  notes: string | null;
  // Null: the visitor left it to the AI
  transport: TransportChoice | null;
  stay: StayChoice | null;
  // The chat trip form this trip is made from
  message_id?: string;
}

export type RequestDraft = Partial<Omit<CreateTripBody, "user_id">> & {
  month?: string | null;
  length_days?: number | null;
};

export interface SuggestionCard {
  name: string;
  country_code: string;
  length_days: number;
  est_cost_per_person_vnd: string;
  best_months: string[];
  source_ids: number[];
  // The pages behind the card, up to 3; absent on messages saved before cards carried links
  sources?: CitedSource[];
  // What the stored real trips to this place show; absent when none matched and on older messages
  real_trips?: RealTrips;
  // Only on messages saved before the comparison fields below
  why?: string;
  highlights?: string[];
  // The comparison fields, absent on those older messages; a line can be ""
  // good suits the visitor's main wish, other leans another way; the label says which
  fit?: { level: "good" | "other"; label: string } | null;
  scenery?: string | null;
  relaxation?: string | null;
  experience?: string | null;
  downside?: string | null;
  // Completes "A good fit if ..."
  fit_if?: string | null;
}

// One need and the one or two suggested places that suit it best
export interface SuggestionRanking {
  criterion: string;
  places: string[];
}

// A booking or ticket site's search, filled by the server with the place, dates and travellers
export interface BookingLink {
  site: string;
  url: string;
}

// One hotel from a booking-site search; the server sets url from the source and links to this
// hotel on booking sites for the searched dates (absent on messages saved before links existed)
export interface HotelCard {
  name: string;
  area: string;
  stars: number | null;
  price_per_night: number | null;
  price_currency: string;
  highlights: string[];
  source_id: number;
  url: string;
  links?: BookingLink[];
}

// One ticket option from a search; the server sets url from the source
export interface FlightCard {
  carrier: string;
  mode: TransportMode;
  route: string;
  duration_text: string;
  price_from: number | null;
  price_currency: string;
  highlights: string[];
  source_id: number;
  url: string;
}

export type BookingKind = "hotel" | "flight";
export interface HotelDates {
  check_in: string;
  check_out: string;
}
export interface FlightDates {
  depart: string;
  return: string | null;
}

// The structured part of an assistant message, by intent; see docs/api.md
// One source of a web answer; the answer text cites it as [n]
export interface CitedSource {
  n: number;
  title: string | null;
  url: string;
}
// How a reply's web search went; absent on messages saved before it was recorded
export type SearchStatus = "ok" | "empty" | "failed" | "quota";
export interface AdviceMeta {
  clarify?: boolean;
  searched?: boolean;
  search?: SearchStatus;
  sources?: CitedSource[];
}
export interface QuestionnaireMeta {
  kind: "questionnaire";
  status: "open" | "done";
  step: number;
  answers: RequestDraft & { notes?: string | null };
  choices: Record<string, string | string[] | null>;
}
export interface SuggestionsMeta {
  kind: "suggestions";
  search?: SearchStatus;
  cards: SuggestionCard[];
  // Absent on messages saved before rankings
  rankings?: SuggestionRanking[];
}
// What a dates card was opened with, and what its search used once the visitor pressed Search
export interface BookingPrefill {
  origin?: string | null;
  destination?: string | null;
  trip_type?: "round_trip" | "one_way";
  dates?: HotelDates | FlightDates;
}
export interface BookingChosen {
  dates: HotelDates | FlightDates;
  origin?: string | null;
  destination: string | null;
}
export type BookingMeta =
  | { kind: BookingKind; status: "need_dates" | "done"; query: string; prefill?: BookingPrefill; chosen?: BookingChosen }
  | { kind: "hotel"; status: "results"; search?: SearchStatus; query: string; dates: HotelDates | null; cards: HotelCard[]; links?: BookingLink[] }
  | { kind: "flight"; status: "results"; search?: SearchStatus; query: string; dates: FlightDates | null; cards: FlightCard[]; links?: BookingLink[] };
export interface TripFormMeta {
  status: "open" | "created" | "canceled";
  draft: RequestDraft;
  trip_id: string | null;
}
export type MessageMetadata = AdviceMeta | QuestionnaireMeta | SuggestionsMeta | BookingMeta | TripFormMeta;

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  intent: MessageIntent | null;
  metadata: MessageMetadata | null;
  created_at: string;
}

export interface Conversation {
  id: string;
  user_id: string;
  title: string | null;
  request_draft: RequestDraft | null;
  // The picked chat model; null is "Auto" (CHAT_MODEL on the server)
  chat_model: string | null;
  created_at: string;
  updated_at: string;
}

export type ConversationDetail = Conversation & { messages: Message[] };

// GET /models: the chat models of the provider in use and the one "Auto" stands for
export interface ModelOption {
  id: string;
  label: string;
}

export interface ModelsInfo {
  provider: string;
  default_model: string | null;
  models: ModelOption[];
}

// A step of the reply that is starting; detail is real data (a query, a place) shown as is
export interface ProgressStep {
  step: string;
  detail: string | null;
}

export type ChatEvent =
  | { type: "token"; data: { text: string } }
  | { type: "progress"; data: ProgressStep }
  | { type: "plan"; data: { plan_revision: number } }
  | { type: "metadata"; data: { message_id: string | null; metadata: MessageMetadata } }
  | { type: "error"; data: ErrorBody }
  | { type: "done"; data: Record<string, never> };

// GET /stats/health and GET /stats/usage (dashboard)
export type UsageDays = 7 | 30 | 90;

export interface StatCount {
  key: string;
  count: number;
}

export interface HealthStats {
  generated_at: string;
  llm_today: { calls: number; input_tokens: number; output_tokens: number; ceiling_new_trips: number; ceiling_chat: number };
  llm_last_hour: { calls: number; errors: number; outcomes: StatCount[]; p50_latency_ms: number | null; p95_latency_ms: number | null };
  jobs: { queued: number; running: number; oldest_queued_s: number | null };
  plans_last_day: {
    succeeded: number;
    p50_s: number | null;
    p95_s: number | null;
    failed: number;
    last_failure: { reason: string | null; finished_at: string } | null;
  };
  blocks: { service: string; blocked_until: string }[];
}

export interface DayCount {
  day: string;
  trips: number;
  messages: number;
}

export interface UsageStats {
  days: UsageDays;
  users: { total: number; new: number; active: number };
  trips: {
    created: number;
    by_status: StatCount[];
    domestic: number;
    abroad: number;
    avg_days: number | null;
    avg_travelers: number | null;
    median_budget_per_person_vnd: number | null;
    with_plan: number;
    over_budget: number;
  };
  daily: DayCount[];
  conversations: number;
  messages: number;
  intents: StatCount[];
  trip_forms: StatCount[];
  destinations: { name: string; country: string; trips: number }[];
  styles: StatCount[];
  models: { model_id: string; calls: number; errors: number }[];
}

export type OntologyLabel = Record<Language, string>;
export type OntologyGroup = "request" | "trip" | "shared";

export interface OntologyProp {
  name: string;
  type: "text" | "integer" | "number" | "money" | "date";
  label: OntologyLabel;
}

// count is null for a type that only exists in the diagram
export interface OntologyNodeType {
  type: string;
  label: OntologyLabel;
  group: OntologyGroup;
  count: number | null;
  props: OntologyProp[];
}

export interface OntologyEdgeType {
  type: string;
  source: string;
  target: string;
  label: OntologyLabel;
}

export interface OntologySchema {
  nodes: OntologyNodeType[];
  edges: OntologyEdgeType[];
}

export interface OntologyNode {
  id: number;
  type: string;
  label: string;
  props: Record<string, string | number>;
}

// What the real trips to a destination cost (VND per person) and how long they were
export interface RealTrips {
  trips: number;
  basis: "actual" | "planned" | null;
  cost_per_person_vnd: number | null;
  includes_travel: boolean;
  min_days: number;
  max_days: number;
}

export interface OntologyNodeDetail {
  node: OntologyNode;
  neighbours: { edge: string; direction: "out" | "in"; node: OntologyNode }[];
  truncated: boolean;
  real_trips: RealTrips | null;
}
