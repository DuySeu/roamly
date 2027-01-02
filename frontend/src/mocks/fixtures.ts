import type {
  BookingLink,
  Category,
  CurrentLocation,
  FlightCard,
  HealthStats,
  HotelCard,
  ItemStatus,
  ModelsInfo,
  OntologyNode,
  OntologySchema,
  Place,
  Plan,
  PlanDay,
  PriceBasis,
  RealTrips,
  SuggestionCard,
  SuggestionRanking,
  TransportMode,
  UsageDays,
  UsageStats,
} from "../api/api.types.ts";
import { addDays } from "../format/dates.ts";

export const MINH_ID = "6f1c2b9e-0d4a-4c1e-9a51-3b7e2f0a1c01";
export const DOMESTIC_TRIP_ID = "1b8e4c2a-7d3f-4a9b-8e21-5c6d7e8f9a02";
export const ABROAD_TRIP_ID = "2c9f5d3b-8e4a-4b0c-9f32-6d7e8f9a0b03";
export const FAILED_TRIP_ID = "3d0a6e4c-9f5b-4c1d-a043-7e8f9a0b1c04";
export const SEED_CONVERSATION_ID = "4e1b7f5d-a06c-4d2e-b154-8f9a0b1c2d05";
export const THB_RATE = 720.5;
export const RATE_DATE = "2026-11-16";

export const CURRENT_LOCATION: CurrentLocation = {
  city: "Thành phố Hồ Chí Minh",
  country_code: "VN",
  weather: { temperature_c: 28.4, weather_code: 1, summary: "Mainly clear" },
};

export const PLACES: Place[] = [
  { name: "Hà Nội", country_code: "VN", admin1: "Hà Nội", lat: 21.0245, lon: 105.8412 },
  { name: "Hồ Chí Minh", country_code: "VN", admin1: "Hồ Chí Minh", lat: 10.8231, lon: 106.6297 },
  { name: "Đà Nẵng", country_code: "VN", admin1: "Đà Nẵng", lat: 16.0678, lon: 108.2208 },
  { name: "Đà Lạt", country_code: "VN", admin1: "Lâm Đồng", lat: 11.9404, lon: 108.4583 },
  { name: "Hội An", country_code: "VN", admin1: "Quảng Nam", lat: 15.8801, lon: 108.338 },
  { name: "Phú Quốc", country_code: "VN", admin1: "Kiên Giang", lat: 10.2899, lon: 103.984 },
  { name: "Sa Pa", country_code: "VN", admin1: "Lào Cai", lat: 22.3364, lon: 103.8438 },
  { name: "Bangkok", country_code: "TH", admin1: "Bangkok", lat: 13.7563, lon: 100.5018 },
  { name: "Chiang Mai", country_code: "TH", admin1: "Chiang Mai", lat: 18.7883, lon: 98.9853 },
  { name: "Singapore", country_code: "SG", admin1: null, lat: 1.2897, lon: 103.8501 },
  { name: "Tokyo", country_code: "JP", admin1: "Tokyo", lat: 35.6895, lon: 139.6917 },
  { name: "Seoul", country_code: "KR", admin1: "Seoul", lat: 37.5665, lon: 126.978 },
  { name: "Paris", country_code: "FR", admin1: "Île-de-France", lat: 48.8534, lon: 2.3488 },
];

export const HOTEL_CARDS: HotelCard[] = [
  {
    name: "Mercure Hai Phong",
    area: "Ngô Quyền",
    stars: 4,
    price_per_night: 1450000,
    price_currency: "VND",
    highlights: ["Outdoor pool", "Near Vincom"],
    source_id: 101,
    url: "https://www.booking.com/hotel/vn/mercure-hai-phong.html",
    links: [
      {
        site: "Booking.com",
        url: "https://www.booking.com/searchresults.html?ss=Mercure%20Hai%20Phong%2C%20H%E1%BA%A3i%20Ph%C3%B2ng&checkin=2026-12-20&checkout=2026-12-22&group_adults=2&no_rooms=1&group_children=0&selected_currency=VND",
      },
      {
        site: "Agoda",
        url: "https://www.agoda.com/search?textToSearch=Mercure%20Hai%20Phong%2C%20H%E1%BA%A3i%20Ph%C3%B2ng&checkIn=2026-12-20&checkOut=2026-12-22&los=2&rooms=1&adults=2&children=0",
      },
    ],
  },
  {
    name: "The Light Hotel",
    area: "Lê Hồng Phong",
    stars: 4,
    price_per_night: null,
    price_currency: "VND",
    highlights: ["Rooftop bar"],
    source_id: 102,
    url: "https://www.agoda.com/the-light-hotel/hotel/haiphong-vn.html",
  },
];

export const HOTEL_SEARCH_LINKS: BookingLink[] = [
  {
    site: "Booking.com",
    url: "https://www.booking.com/searchresults.html?ss=H%E1%BA%A3i%20Ph%C3%B2ng&checkin=2026-12-20&checkout=2026-12-22&group_adults=2&no_rooms=1&group_children=0&selected_currency=VND",
  },
  {
    site: "Agoda",
    url: "https://www.agoda.com/search?textToSearch=H%E1%BA%A3i%20Ph%C3%B2ng&checkIn=2026-12-20&checkOut=2026-12-22&los=2&rooms=1&adults=2&children=0",
  },
];

export const FLIGHT_SEARCH_LINKS: BookingLink[] = [
  {
    site: "Google Flights",
    url: "https://www.google.com/travel/flights?q=Flights%20to%20%C4%90%C3%A0%20N%E1%BA%B5ng%20from%20H%C3%A0%20N%E1%BB%99i%20on%202026-12-20%20oneway&curr=VND",
  },
  { site: "Skyscanner", url: "https://www.skyscanner.com.vn/transport/flights/han/dad/261220/?adultsv2=1" },
];

export const FLIGHT_CARDS: FlightCard[] = [
  {
    carrier: "Vietnam Airlines",
    mode: "flight",
    route: "Hà Nội - Đà Nẵng",
    duration_text: "1h 20m",
    price_from: 1290000,
    price_currency: "VND",
    highlights: ["Daily flights"],
    source_id: 201,
    url: "https://www.traveloka.com/vi-vn/flight/han-dad",
  },
  {
    carrier: "Vietnam Railways",
    mode: "train",
    route: "Hà Nội - Đà Nẵng",
    duration_text: "",
    price_from: null,
    price_currency: "VND",
    highlights: [],
    source_id: 202,
    url: "https://dsvn.vn/",
  },
];

export const SUGGESTION_CARDS: SuggestionCard[] = [
  {
    name: "Đà Lạt",
    country_code: "VN",
    length_days: 4,
    est_cost_per_person_vnd: "3500000",
    best_months: ["December", "January", "February", "March"],
    source_ids: [1, 2],
    sources: [
      { n: 1, title: "Đà Lạt in December", url: "https://vnexpress.net/da-lat" },
      { n: 2, title: null, url: "https://dalat.example.com/guide" },
    ],
    fit: { level: "good", label: "Great for a cool, food-heavy trip" },
    real_trips: { trips: 4, basis: "actual", cost_per_person_vnd: 3_900_000, includes_travel: true, min_days: 3, max_days: 4 },
    scenery: "Pine hills, lakes and flower valleys",
    relaxation: "Lakeside resorts and garden homestays",
    experience: "Night market, coffee farms, Langbiang by jeep",
    downside: "Crowded and pricier around New Year",
    fit_if: "you want cool air and food within one bus ride of Saigon",
  },
  {
    name: "Phú Quốc",
    country_code: "VN",
    length_days: 5,
    est_cost_per_person_vnd: "6000000",
    best_months: ["November", "December", "January", "February"],
    source_ids: [],
    fit: { level: "good", label: "Great for a beach break" },
    scenery: "Calm west coast sea and sunset beaches",
    relaxation: "Beach resorts with pools and spas",
    experience: "Seafood at the night market, Hòn Thơm cable car",
    downside: "Peak season flights and hotels cost more",
    fit_if: "you want to stay by the sea and move around little",
  },
  {
    name: "Chiang Mai",
    country_code: "TH",
    length_days: 5,
    est_cost_per_person_vnd: "9000000",
    best_months: ["November", "December", "January"],
    source_ids: [],
    fit: { level: "other", label: "Leans to culture" },
    scenery: "Temples in the Old City, mountains around it",
    relaxation: "Massage and quiet guesthouses",
    experience: "Street food, Doi Suthep, the Sunday walking street",
    downside: "No direct bus; the flight takes most of the budget",
    fit_if: "you want temples and street food abroad",
  },
  {
    name: "Hà Giang",
    country_code: "VN",
    length_days: 4,
    est_cost_per_person_vnd: "5500000",
    best_months: ["September", "October", "November", "December"],
    source_ids: [],
    fit: { level: "other", label: "Leans to exploring" },
    scenery: "Stone plateau, deep passes and the Nho Quế river",
    relaxation: "Mountain-view homestays and lodges",
    experience: "Pass drives, village markets, local culture",
    downside: "Long winding roads and a lot of moving",
    fit_if: "you want wild scenery more than rest in one place",
  },
  {
    name: "Nha Trang",
    country_code: "VN",
    length_days: 4,
    est_cost_per_person_vnd: "4500000",
    best_months: ["January", "February", "March", "April", "May"],
    source_ids: [],
    fit: { level: "good", label: "Great for a beach break" },
    scenery: "Blue bay, islands and a long sandy beach",
    relaxation: "Seafront hotels, pools and mud baths",
    experience: "Island boats, snorkelling, seafood",
    downside: "Early December can still be rainy",
    fit_if: "you like the sea with a city next to it",
  },
];

export const SUGGESTION_RANKINGS: SuggestionRanking[] = [
  { criterion: "Cool air and food", places: ["Đà Lạt"] },
  { criterion: "Beach and sea views", places: ["Phú Quốc", "Nha Trang"] },
  { criterion: "Temples and street food", places: ["Chiang Mai"] },
  { criterion: "Wild mountain scenery", places: ["Hà Giang"] },
  { criterion: "Little moving around", places: ["Phú Quốc"] },
];

// [start, end, title, location, category, price, currency, basis, extras]
type Row = [
  string,
  string,
  string,
  string,
  Category,
  number,
  string,
  PriceBasis,
  { mode?: TransportMode; sourceId?: number; status?: ItemStatus; note?: string; optionId?: string; gettingThere?: string }?,
];

interface Recipe {
  arrival: Row[];
  middle: Row[][];
  departure: Row[];
  themes: { arrival: string; middle: string[]; departure: string };
  weather: { summary: string; min: number; max: number; precip: number };
}

const DALAT: Recipe = {
  arrival: [
    ["06:30", "13:00", "Sleeper bus Sài Gòn to Đà Lạt", "Miền Đông bus station", "transport", 300000, "VND", "source", { mode: "bus", sourceId: 1, status: "booked", optionId: "tr_1" }],
    ["14:00", "15:00", "Check in at Dalat Wonder Resort", "Tuyền Lâm lake", "accommodation", 0, "VND", "estimate"],
    ["18:00", "19:30", "Dinner at the night market", "Chợ đêm Đà Lạt", "food", 150000, "VND", "estimate", { mode: "walk", gettingThere: "10 min walk from the resort", note: "It drops to 14 °C after dark; bring a jacket." }],
  ],
  middle: [
    [
      ["08:00", "11:00", "Langbiang mountain by jeep", "Lạc Dương", "sightseeing", 150000, "VND", "source", { sourceId: 3, mode: "car", gettingThere: "Jeep pickup from the hotel, 40 min" }],
      ["12:00", "13:00", "Lunch: bánh căn at Nhà Chung", "Nhà Chung street", "food", 60000, "VND", "estimate"],
      ["15:00", "17:30", "Coffee at a hillside farm", "Cầu Đất", "food", 80000, "VND", "estimate"],
    ],
    [
      ["07:30", "10:30", "Datanla waterfall and alpine coaster", "Đèo Prenn", "sightseeing", 250000, "VND", "estimate"],
      ["12:00", "13:00", "Lunch: lẩu gà lá é", "Tao Ngộ", "food", 120000, "VND", "estimate"],
      ["16:00", "18:00", "Strawberry farm and local market", "Trại Mát", "shopping", 100000, "VND", "estimate"],
    ],
  ],
  departure: [
    ["09:00", "11:00", "Souvenirs at Đà Lạt market", "Chợ Đà Lạt", "shopping", 200000, "VND", "estimate"],
    ["13:00", "19:30", "Sleeper bus Đà Lạt to Sài Gòn", "Đà Lạt bus station", "transport", 300000, "VND", "source", { mode: "bus", sourceId: 1, status: "paid", optionId: "tr_3" }],
  ],
  themes: { arrival: "Arrival and the night market", middle: ["Mountains and coffee", "Waterfalls and farms"], departure: "Market morning, bus home" },
  weather: { summary: "Sunny spells", min: 14, max: 23, precip: 2 },
};

const BANGKOK: Recipe = {
  arrival: [
    ["07:00", "08:30", "Flight SGN to BKK", "Tân Sơn Nhất airport", "transport", 2400000, "VND", "source", { mode: "flight", sourceId: 4, status: "paid", optionId: "tr_11" }],
    ["11:00", "12:00", "Check in at Sukhumvit 11 Boutique Hotel", "Sukhumvit Soi 11", "accommodation", 0, "THB", "estimate"],
    ["18:30", "20:30", "Street food in Yaowarat", "Chinatown", "food", 400, "THB", "estimate"],
  ],
  middle: [
    [
      ["08:30", "11:30", "Grand Palace and Wat Phra Kaew", "Phra Nakhon", "sightseeing", 500, "THB", "source", { sourceId: 5, mode: "train", gettingThere: "BTS then river boat, about 45 min" }],
      ["12:00", "13:00", "Lunch: boat noodles", "Victory Monument", "food", 120, "THB", "estimate"],
      ["17:00", "18:30", "Thai massage", "Sukhumvit Soi 11", "service", 350, "THB", "source", { sourceId: 6 }],
    ],
    [
      ["09:00", "13:00", "Chatuchak weekend market", "Chatuchak", "shopping", 300, "THB", "estimate"],
      ["16:00", "18:00", "Wat Arun at sunset", "Bangkok Yai", "sightseeing", 200, "THB", "estimate"],
      ["19:00", "20:30", "Dinner cruise on the Chao Phraya", "Asiatique pier", "food", 1500, "THB", "estimate"],
    ],
  ],
  departure: [
    ["09:00", "11:00", "Last coffee and packing", "Sukhumvit", "food", 150, "THB", "estimate"],
    ["15:00", "16:30", "Flight BKK to SGN", "Suvarnabhumi airport", "transport", 2300000, "VND", "source", { mode: "flight", sourceId: 4, optionId: "tr_13" }],
  ],
  themes: { arrival: "Arrival and Chinatown", middle: ["Old town temples", "Markets and the river"], departure: "Fly home" },
  weather: { summary: "Hot and dry", min: 24, max: 32, precip: 0 },
};

// A Đà Lạt plan, all in VND
export function planDomestic(start: string, days: number): Plan {
  const last = addDays(start, days - 1);
  return {
    title: `Đà Lạt in ${days} days with friends`,
    summary: "Cool mountain air, pine forests and night-market food. A sleeper bus both ways keeps the cost down.",
    currencies: { home: "VND", local: null, local_to_home_rate: null, rate_date: null },
    days: layOut(start, days, DALAT),
    transport_options: [
      { id: "tr_1", leg: "outbound", mode: "bus", summary: "Phương Trang sleeper bus, Sài Gòn to Đà Lạt", depart: `${start}T06:30`, duration_minutes: 390, price_per_person: 300000, price_currency: "VND", price_basis: "source", source_id: 1, pros: "Cheapest; stops in the city centre", cons: "Six and a half hours of mountain road", chosen: true },
      { id: "tr_2", leg: "outbound", mode: "flight", summary: "Vietjet SGN to DLI", depart: `${start}T07:15`, duration_minutes: 55, price_per_person: 1500000, price_currency: "VND", price_basis: "estimate", source_id: null, pros: "Under an hour in the air", cons: "Five times the bus fare; the airport is 30 km out", chosen: false },
      { id: "tr_3", leg: "return", mode: "bus", summary: "Phương Trang sleeper bus, Đà Lạt to Sài Gòn", depart: `${last}T13:00`, duration_minutes: 390, price_per_person: 300000, price_currency: "VND", price_basis: "source", source_id: 1, pros: "Cheapest", cons: "A long ride after a long trip", chosen: true },
      { id: "tr_4", leg: "return", mode: "flight", summary: "Vietjet DLI to SGN", depart: `${last}T17:40`, duration_minutes: 55, price_per_person: 1400000, price_currency: "VND", price_basis: "estimate", source_id: null, pros: "An extra afternoon in Đà Lạt", cons: "Costs more", chosen: false },
      { id: "tr_5", leg: "local", mode: "motorbike", summary: "Rent motorbikes in town", depart: null, duration_minutes: null, price_per_person: 120000, price_currency: "VND", price_basis: "estimate", source_id: null, pros: "Go anywhere on your own time", cons: "Steep roads and cold mornings", chosen: true },
    ],
    accommodation: [
      { id: "ac_1", name: "Dalat Wonder Resort", area: "Tuyền Lâm lake", check_in: start, check_out: last, price_per_night: 1200000, price_currency: "VND", rooms: 2, price_basis: "source", source_id: 2, chosen: true },
      { id: "ac_2", name: "Pine Hill Homestay", area: "Phường 3", check_in: start, check_out: last, price_per_night: 600000, price_currency: "VND", rooms: 2, price_basis: "estimate", source_id: null, chosen: false },
    ],
    checklist: [
      { id: "ck_1", label: "Book the sleeper bus seats", category: "transport", price_per_person: 0, price_currency: "VND", done: true },
      { id: "ck_2", label: "Rent motorbikes for 2 days", category: "transport", price_per_person: 120000, price_currency: "VND", done: false },
      { id: "ck_3", label: "Pack a warm jacket", category: "service", price_per_person: 0, price_currency: "VND", done: false },
    ],
    warnings: [],
    tips: ["Mornings and nights drop to 12 °C, so bring a warm layer", "Motorbike taxis by the night market overcharge; agree on the fare first", "Book the Sunday bus back a few days ahead"],
  };
}

// A Bangkok plan: flights in VND, everything on the ground in THB
export function planAbroad(start: string, days: number): Plan {
  const last = addDays(start, days - 1);
  return {
    title: `Bangkok in ${days} days`,
    summary: "Temples in the morning, markets and street food at night. Flights are priced in VND, the rest in baht.",
    currencies: { home: "VND", local: "THB", local_to_home_rate: THB_RATE, rate_date: RATE_DATE },
    days: layOut(start, days, BANGKOK),
    transport_options: [
      { id: "tr_11", leg: "outbound", mode: "flight", summary: "Vietjet SGN to BKK", depart: `${start}T07:00`, duration_minutes: 90, price_per_person: 2400000, price_currency: "VND", price_basis: "source", source_id: 4, pros: "Fast, morning arrival", cons: "Checked bags cost extra", chosen: true },
      { id: "tr_13", leg: "return", mode: "flight", summary: "Vietjet BKK to SGN", depart: `${last}T15:00`, duration_minutes: 90, price_per_person: 2300000, price_currency: "VND", price_basis: "source", source_id: 4, pros: "Afternoon departure", cons: "Rush hour on the way to the airport", chosen: true },
      { id: "tr_15", leg: "local", mode: "train", summary: "BTS Skytrain day passes", depart: null, duration_minutes: null, price_per_person: 150, price_currency: "THB", price_basis: "estimate", source_id: null, pros: "Beats the traffic", cons: "Does not reach the old town", chosen: true },
    ],
    accommodation: [
      { id: "ac_11", name: "Sukhumvit 11 Boutique Hotel", area: "Sukhumvit", check_in: start, check_out: last, price_per_night: 1800, price_currency: "THB", rooms: 1, price_basis: "estimate", source_id: null, chosen: true },
    ],
    checklist: [
      { id: "ck_11", label: "Buy a Rabbit card for the BTS", category: "transport", price_per_person: 200, price_currency: "THB", done: false },
      { id: "ck_12", label: "Travel insurance", category: "service", price_per_person: 350000, price_currency: "VND", done: false },
      { id: "ck_13", label: "Check passports are valid for 6 more months", category: "service", price_per_person: 0, price_currency: "VND", done: true },
    ],
    warnings: [],
    tips: ["Cover shoulders and knees to enter temples and the Grand Palace", "Tuk-tuk drivers offering a cheap tour often stop at gem shops", "Carry small notes; street stalls rarely take cards"],
  };
}

// Spread a recipe over the trip dates: arrival day, rotating middle days, departure day
function layOut(start: string, days: number, recipe: Recipe): PlanDay[] {
  let nextId = 1;
  return Array.from({ length: days }, (_, index) => {
    const isFirst = index === 0;
    const isLast = index === days - 1;
    const middle = recipe.middle[(index - 1) % recipe.middle.length] ?? [];
    const rows = [...(isFirst ? recipe.arrival : []), ...(!isFirst && !isLast ? middle : []), ...(isLast ? recipe.departure : [])];
    const theme = isFirst
      ? recipe.themes.arrival
      : isLast
        ? recipe.themes.departure
        : (recipe.themes.middle[(index - 1) % recipe.themes.middle.length] ?? "");

    return {
      date: addDays(start, index),
      theme,
      weather: {
        summary: recipe.weather.summary,
        temp_min_c: recipe.weather.min + (index % 2),
        temp_max_c: recipe.weather.max - (index % 3),
        precip_mm: recipe.weather.precip + (index % 2),
        // The last day is past the 16-day forecast in the seeds, so it shows typical weather
        basis: isLast && days > 1 ? "typical" : "forecast",
      },
      items: rows.map(([startTime, endTime, title, location, category, price, currency, basis, extra = {}]) => ({
        id: `it_${nextId++}`,
        start_time: startTime,
        end_time: endTime,
        title,
        description: null,
        location,
        category,
        transport_mode: extra.mode ?? null,
        price_per_person: price,
        price_currency: currency,
        price_basis: basis,
        source_id: extra.sourceId ?? null,
        status: extra.status ?? "planned",
        note: extra.note ?? null,
        option_id: extra.optionId ?? null,
        getting_there: extra.gettingThere ?? null,
      })),
    };
  });
}

// GET /models: two OpenRouter chat models; "Auto" stands for the first
export const LIGHTNING_MODEL = { id: "nvidia/nemotron-3.5-lightning:free", label: "NVIDIA: Nemotron 3.5 Lightning (free)" };
export const MODELS: ModelsInfo = {
  provider: "openrouter",
  default_model: "google/gemma-4-31b-it:free",
  models: [{ id: "google/gemma-4-31b-it:free", label: "Google: Gemma 4 31B (free)" }, LIGHTNING_MODEL],
};

// GET /stats/health: near the new-trip ceiling, a few errors in the last hour, nothing blocked
export const HEALTH_STATS: HealthStats = {
  generated_at: "2026-11-24T12:00:00Z",
  llm_today: { calls: 412, input_tokens: 820_000, output_tokens: 190_000, ceiling_new_trips: 800, ceiling_chat: 950 },
  llm_last_hour: {
    calls: 64,
    errors: 3,
    outcomes: [
      { key: "ok", count: 61 },
      { key: "rate_limited", count: 3 },
    ],
    p50_latency_ms: 2100,
    p95_latency_ms: 8200,
  },
  jobs: { queued: 1, running: 1, oldest_queued_s: 40 },
  plans_last_day: { succeeded: 18, p50_s: 48, p95_s: 110, failed: 1, last_failure: { reason: "generation_failed", finished_at: "2026-11-24T10:20:00Z" } },
  blocks: [],
};

// GET /stats/usage: a daily series of `days` entries ending today
export function usageStats(days: UsageDays, today: string): UsageStats {
  return {
    days,
    users: { total: 310, new: 42, active: 96 },
    trips: {
      created: 118,
      by_status: [
        { key: "ready", count: 107 },
        { key: "failed", count: 7 },
        { key: "planning", count: 4 },
      ],
      domestic: 85,
      abroad: 33,
      avg_days: 4.2,
      avg_travelers: 2.3,
      median_budget_per_person_vnd: 6_000_000,
      with_plan: 107,
      over_budget: 19,
    },
    daily: Array.from({ length: days }, (_, i) => ({ day: addDays(today, i - days + 1), trips: (i * 7) % 9, messages: (i * 13) % 50 })),
    conversations: 204,
    messages: 1204,
    intents: [
      { key: "advice", count: 600 },
      { key: "discover", count: 210 },
      { key: "booking_search", count: 150 },
      { key: "create_trip", count: 90 },
      { key: "edit_plan", count: 60 },
    ],
    trip_forms: [
      { key: "created", count: 30 },
      { key: "open", count: 15 },
      { key: "canceled", count: 6 },
    ],
    destinations: [
      { name: "Đà Lạt", country: "VN", trips: 21 },
      { name: "Bangkok", country: "TH", trips: 14 },
      { name: "Phú Quốc", country: "VN", trips: 9 },
    ],
    styles: [
      { key: "food", count: 72 },
      { key: "nature", count: 52 },
      { key: "culture", count: 45 },
    ],
    models: [
      { model_id: "meta-llama/llama-3.3-70b-instruct:free", calls: 4100, errors: 250 },
      { model_id: "qwen/qwen-2.5-72b-instruct:free", calls: 2300, errors: 260 },
    ],
  };
}

// GET /ontology: the definition of src/domain/ontology.py with the counts of the trips below
export const ONTOLOGY_SCHEMA: OntologySchema = {
  nodes: [
    {
      type: "Request",
      label: { vi: "Nhu cầu", en: "Request" },
      group: "request",
      count: null,
      props: [],
    },
    {
      type: "Trip",
      label: { vi: "Chuyến đi", en: "Trip" },
      group: "trip",
      count: 4,
      props: [
        { name: "start_date", type: "date", label: { vi: "Ngày đi", en: "Start date" } },
        { name: "end_date", type: "date", label: { vi: "Ngày về", en: "End date" } },
        { name: "days", type: "integer", label: { vi: "Số ngày", en: "Days" } },
        { name: "travelers", type: "integer", label: { vi: "Số người", en: "Travelers" } },
        { name: "origin", type: "text", label: { vi: "Xuất phát", en: "From" } },
        { name: "group", type: "text", label: { vi: "Nhóm", en: "Group" } },
        { name: "budget_per_person", type: "money", label: { vi: "Budget/người", en: "Budget/person" } },
        { name: "weather", type: "text", label: { vi: "Thời tiết", en: "Weather" } },
        { name: "tips", type: "text", label: { vi: "Lưu ý", en: "Good to know" } },
      ],
    },
    {
      type: "Visit",
      label: { vi: "Lượt ghé", en: "Visit" },
      group: "trip",
      count: 5,
      props: [
        { name: "name", type: "text", label: { vi: "Tên", en: "Name" } },
        { name: "date", type: "date", label: { vi: "Ngày", en: "Date" } },
        { name: "time", type: "text", label: { vi: "Giờ", en: "Time" } },
        { name: "note", type: "text", label: { vi: "Ghi chú", en: "Note" } },
        { name: "category", type: "text", label: { vi: "Danh mục", en: "Category" } },
        { name: "rating", type: "integer", label: { vi: "Điểm (1-5)", en: "Rating (1-5)" } },
      ],
    },
    {
      type: "Leg",
      label: { vi: "Chặng đi", en: "Leg" },
      group: "trip",
      count: 4,
      props: [
        { name: "name", type: "text", label: { vi: "Tên", en: "Name" } },
        { name: "date", type: "date", label: { vi: "Ngày", en: "Date" } },
        { name: "time", type: "text", label: { vi: "Giờ", en: "Time" } },
        { name: "mode", type: "text", label: { vi: "Phương tiện", en: "Transport" } },
        { name: "price_per_person", type: "money", label: { vi: "Giá/người", en: "Price/person" } },
        { name: "note", type: "text", label: { vi: "Ghi chú", en: "Note" } },
      ],
    },
    {
      type: "Expense",
      label: { vi: "Khoản chi", en: "Expense" },
      group: "trip",
      count: 5,
      props: [
        { name: "name", type: "text", label: { vi: "Tên", en: "Name" } },
        { name: "category", type: "text", label: { vi: "Danh mục", en: "Category" } },
        { name: "kind", type: "text", label: { vi: "Loại", en: "Kind" } },
        { name: "amount", type: "number", label: { vi: "Số tiền", en: "Amount" } },
        { name: "currency", type: "text", label: { vi: "Tiền tệ", en: "Currency" } },
        { name: "amount_vnd", type: "money", label: { vi: "Thành tiền", en: "Amount in VND" } },
      ],
    },
    {
      type: "Place",
      label: { vi: "Địa điểm", en: "Place" },
      group: "shared",
      count: 4,
      props: [
        { name: "name", type: "text", label: { vi: "Tên", en: "Name" } },
      ],
    },
    {
      type: "Destination",
      label: { vi: "Điểm đến", en: "Destination" },
      group: "shared",
      count: 3,
      props: [
        { name: "name", type: "text", label: { vi: "Tên", en: "Name" } },
        { name: "country", type: "text", label: { vi: "Mã nước", en: "Country code" } },
        { name: "lat", type: "number", label: { vi: "Vĩ độ", en: "Latitude" } },
        { name: "lon", type: "number", label: { vi: "Kinh độ", en: "Longitude" } },
      ],
    },
    {
      type: "Style",
      label: { vi: "Phong cách", en: "Style" },
      group: "shared",
      count: 3,
      props: [],
    },
    {
      type: "Season",
      label: { vi: "Tháng", en: "Month" },
      group: "shared",
      count: 3,
      props: [],
    },
  ],
  edges: [
    { type: "wants_style", source: "Request", target: "Style", label: { vi: "muốn", en: "wants" } },
    { type: "travels_in", source: "Request", target: "Season", label: { vi: "đi vào", en: "travels in" } },
    { type: "suggested", source: "Request", target: "Destination", label: { vi: "được gợi ý", en: "suggested" } },
    { type: "to", source: "Trip", target: "Destination", label: { vi: "đến", en: "to" } },
    { type: "has_style", source: "Trip", target: "Style", label: { vi: "theo", en: "has style" } },
    { type: "in_season", source: "Trip", target: "Season", label: { vi: "vào", en: "in" } },
    { type: "has_visit", source: "Trip", target: "Visit", label: { vi: "gồm lượt ghé", en: "has visit" } },
    { type: "has_leg", source: "Trip", target: "Leg", label: { vi: "gồm chặng", en: "has leg" } },
    { type: "has_expense", source: "Trip", target: "Expense", label: { vi: "gồm khoản chi", en: "has expense" } },
    { type: "at", source: "Visit", target: "Place", label: { vi: "tại", en: "at" } },
    { type: "in_destination", source: "Place", target: "Destination", label: { vi: "thuộc", en: "in" } },
  ],
};

// Four real trips as GET /ontology/nodes and /ontology/nodes/{id} show them
export const ONTOLOGY_NODES: OntologyNode[] = [
  { id: 1, type: "Destination", label: "Quy Nhơn", props: { name: "Quy Nhơn", country: "VN", lat: 13.776, lon: 109.224 } },
  { id: 2, type: "Destination", label: "Đà Lạt", props: { name: "Đà Lạt", country: "VN", lat: 11.946, lon: 108.442 } },
  { id: 3, type: "Destination", label: "Bangkok", props: { name: "Bangkok", country: "TH", lat: 13.754, lon: 100.501 } },
  { id: 4, type: "Trip", label: "Quy Nhơn 12/2025", props: { start_date: "2025-12-20", end_date: "2025-12-22", days: 3, travelers: 2, origin: "Hà Nội", group: "couple", budget_per_person: 3500000, weather: "20-25°C", tips: "• Đi Kỳ Co buổi sáng\n• Mang theo kem chống nắng" } },
  { id: 5, type: "Season", label: "Tháng 12", props: {} },
  { id: 6, type: "Style", label: "Nghỉ dưỡng", props: {} },
  { id: 7, type: "Style", label: "Ẩm thực", props: {} },
  { id: 8, type: "Trip", label: "Quy Nhơn 6/2026", props: { start_date: "2026-06-10", end_date: "2026-06-13", days: 4, travelers: 4, origin: "Hà Nội", group: "family", budget_per_person: 4000000 } },
  { id: 9, type: "Season", label: "Tháng 6", props: {} },
  { id: 10, type: "Trip", label: "Đà Lạt 12/2025", props: { start_date: "2025-12-05", end_date: "2025-12-07", days: 3, travelers: 2, origin: "Hà Nội", group: "friends", budget_per_person: 3000000 } },
  { id: 11, type: "Style", label: "Thiên nhiên", props: {} },
  { id: 12, type: "Trip", label: "Bangkok 3/2026", props: { start_date: "2026-03-14", end_date: "2026-03-17", days: 4, travelers: 2, origin: "Hà Nội", group: "couple", budget_per_person: 9000000 } },
  { id: 13, type: "Season", label: "Tháng 3", props: {} },
  { id: 14, type: "Visit", label: "Tắm biển", props: { name: "Tắm biển", date: "2025-12-20", category: "sightseeing", rating: 5 } },
  { id: 15, type: "Place", label: "Kỳ Co", props: { name: "Kỳ Co" } },
  { id: 16, type: "Visit", label: "Lặn ngắm san hô", props: { name: "Lặn ngắm san hô", date: "2026-06-11", category: "sightseeing", rating: 4 } },
  { id: 17, type: "Visit", label: "Ngắm hoàng hôn", props: { name: "Ngắm hoàng hôn", date: "2026-06-12", category: "sightseeing", rating: 5 } },
  { id: 18, type: "Place", label: "Eo Gió", props: { name: "Eo Gió" } },
  { id: 19, type: "Visit", label: "Máng trượt", props: { name: "Máng trượt", date: "2025-12-06", category: "sightseeing", rating: 4 } },
  { id: 20, type: "Place", label: "Thác Datanla", props: { name: "Thác Datanla" } },
  { id: 21, type: "Visit", label: "Tham quan chùa", props: { name: "Tham quan chùa", date: "2026-03-15", category: "sightseeing", rating: 5 } },
  { id: 22, type: "Place", label: "Wat Arun", props: { name: "Wat Arun" } },
  { id: 23, type: "Leg", label: "Bay Hà Nội → Quy Nhơn", props: { name: "Bay Hà Nội → Quy Nhơn", date: "2025-12-20", mode: "Máy bay", price_per_person: 1200000 } },
  { id: 24, type: "Leg", label: "Bay Hà Nội → Quy Nhơn", props: { name: "Bay Hà Nội → Quy Nhơn", date: "2026-06-10", mode: "Máy bay", price_per_person: 1500000 } },
  { id: 25, type: "Leg", label: "Xe giường nằm đi Đà Lạt", props: { name: "Xe giường nằm đi Đà Lạt", date: "2025-12-05", mode: "Xe khách", price_per_person: 450000 } },
  { id: 26, type: "Leg", label: "Bay Hà Nội → Bangkok", props: { name: "Bay Hà Nội → Bangkok", date: "2026-03-14", mode: "Máy bay", price_per_person: 2600000 } },
  { id: 27, type: "Expense", label: "Khách sạn", props: { name: "Khách sạn", category: "accommodation", kind: "actual", amount: 4000000, currency: "VND", amount_vnd: 4000000 } },
  { id: 28, type: "Expense", label: "Vé máy bay", props: { name: "Vé máy bay", category: "transport", kind: "actual", amount: 2400000, currency: "VND", amount_vnd: 2400000 } },
  { id: 29, type: "Expense", label: "Khách sạn và ăn uống", props: { name: "Khách sạn và ăn uống", category: "accommodation", kind: "actual", amount: 16000000, currency: "VND", amount_vnd: 16000000 } },
  { id: 30, type: "Expense", label: "Homestay", props: { name: "Homestay", category: "accommodation", kind: "planned", amount: 3600000, currency: "VND", amount_vnd: 3600000 } },
  { id: 31, type: "Expense", label: "Hotel", props: { name: "Hotel", category: "accommodation", kind: "actual", amount: 16000, currency: "THB", amount_vnd: 11528000 } },
];

// Type, source id, target id
export const ONTOLOGY_EDGES: [string, number, number][] = [
  ["to", 4, 1],
  ["in_season", 4, 5],
  ["has_style", 4, 6],
  ["has_style", 4, 7],
  ["to", 8, 1],
  ["in_season", 8, 9],
  ["has_style", 8, 6],
  ["to", 10, 2],
  ["in_season", 10, 5],
  ["has_style", 10, 11],
  ["to", 12, 3],
  ["in_season", 12, 13],
  ["has_style", 12, 7],
  ["has_visit", 4, 14],
  ["at", 14, 15],
  ["in_destination", 15, 1],
  ["has_visit", 8, 16],
  ["at", 16, 15],
  ["has_visit", 8, 17],
  ["at", 17, 18],
  ["in_destination", 18, 1],
  ["has_visit", 10, 19],
  ["at", 19, 20],
  ["in_destination", 20, 2],
  ["has_visit", 12, 21],
  ["at", 21, 22],
  ["in_destination", 22, 3],
  ["has_leg", 4, 23],
  ["has_leg", 8, 24],
  ["has_leg", 10, 25],
  ["has_leg", 12, 26],
  ["has_expense", 4, 27],
  ["has_expense", 4, 28],
  ["has_expense", 8, 29],
  ["has_expense", 10, 30],
  ["has_expense", 12, 31],
];

export const ONTOLOGY_REAL_TRIPS: Record<number, RealTrips> = {
  1: { trips: 2, basis: "actual", cost_per_person_vnd: 3000000, includes_travel: false, min_days: 3, max_days: 4 },
  2: { trips: 1, basis: "planned", cost_per_person_vnd: 1800000, includes_travel: false, min_days: 3, max_days: 3 },
  3: { trips: 1, basis: "actual", cost_per_person_vnd: 5764000, includes_travel: false, min_days: 4, max_days: 4 },
};
