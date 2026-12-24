import { describe, expect, it } from "vitest";
import { PLACES } from "../mocks/fixtures.ts";
import { fromDraft, type TripFormValues, toCreateTripBody, toDraft, validateTripForm } from "./validateTripForm.ts";

const TODAY = "2026-11-17";
const valid: TripFormValues = {
  destination: PLACES[3] ?? null,
  origin: " Hà Nội ",
  start_date: "2026-12-01",
  end_date: "2026-12-04",
  travelers: 2,
  travel_styles: ["nature"],
  budget_amount: "5000000",
  budget_scope: "per_person",
  budget_auto: false,
  notes: "  ",
  transport_auto: true,
  outbound: { mode: "flight", depart_time: "", price: "" },
  return_same: true,
  return_leg: { mode: "flight", depart_time: "", price: "" },
  local_mode: "motorbike",
  stay_auto: true,
  stay_text: "",
  stay_price: "",
};

describe("validateTripForm", () => {
  it("accepts_valid_values", () => {
    expect(validateTripForm(valid, TODAY)).toEqual({});
  });

  it("rejects_start_date_before_today_in_vietnam", () => {
    expect(validateTripForm({ ...valid, start_date: "2026-11-16" }, TODAY).start_date).toBe("form.errors.startInPast");
  });

  it("accepts_30_days_and_rejects_31", () => {
    expect(validateTripForm({ ...valid, end_date: "2026-12-30" }, TODAY).end_date).toBeUndefined();
    expect(validateTripForm({ ...valid, end_date: "2026-12-31" }, TODAY).end_date).toBe("form.errors.tooLong");
  });

  it("rejects_end_before_start", () => {
    expect(validateTripForm({ ...valid, end_date: "2026-11-30" }, TODAY).end_date).toBe("form.errors.endBeforeStart");
  });

  it("requires_a_destination_from_search_and_one_style", () => {
    const errors = validateTripForm({ ...valid, destination: null, travel_styles: [] }, TODAY);
    expect(errors).toMatchObject({ destination: "form.errors.destination", travel_styles: "form.errors.styles" });
  });

  it("rejects_zero_budget_and_51_travelers", () => {
    const errors = validateTripForm({ ...valid, budget_amount: "0", travelers: 51 }, TODAY);
    expect(errors).toMatchObject({ budget_amount: "form.errors.budget", travelers: "form.errors.travelers" });
  });

  it("ai_suggested_budget_needs_no_amount_and_sends_null_budget", () => {
    const values = { ...valid, budget_amount: "", budget_auto: true };
    expect(validateTripForm(values, TODAY)).toEqual({});
    const body = toCreateTripBody(values, "u1", "en");
    expect([body.budget_amount, body.budget_scope]).toEqual([null, null]);
    expect(toDraft(values)).not.toHaveProperty("budget_scope");
  });

  it("to_create_trip_body_sends_null_notes_and_no_removed_fields", () => {
    const body = toCreateTripBody(valid, "u1", "vi");
    expect(body).toMatchObject({ notes: null, origin: "Hà Nội", language: "vi" });
    expect(body).not.toHaveProperty("group_type");
    expect(body).not.toHaveProperty("transport_modes");
    expect(body).not.toHaveProperty("conversation_id");
    expect(body.destination).toEqual({ name: "Đà Lạt", country_code: "VN", lat: 11.9404, lon: 108.4583 });
  });

  it("to_draft_leaves_out_blank_notes_and_the_removed_fields", () => {
    const draft = toDraft(valid);
    expect(draft).toMatchObject({ origin: "Hà Nội", travelers: 2, travel_styles: ["nature"] });
    expect(draft).not.toHaveProperty("notes");
    expect(draft).not.toHaveProperty("group_type");
  });

  it("from_draft_fills_end_date_from_length_days", () => {
    const values = fromDraft({ start_date: "2026-12-10", length_days: 4, travelers: 4 }, null);
    expect(values).toMatchObject({ start_date: "2026-12-10", end_date: "2026-12-13", travelers: 4 });
  });

  it("card_length_sets_the_end_date_only_when_the_draft_has_none", () => {
    const start = { start_date: "2027-07-10", length_days: 7 };
    expect(fromDraft(start, null, undefined, 4).end_date).toBe("2027-07-13");
    expect(fromDraft({ ...start, end_date: "2027-07-12" }, null, undefined, 4).end_date).toBe("2027-07-12");
    expect(fromDraft({}, null, undefined, 4).end_date).toBe("");
  });

  it("from_draft_with_only_a_month_leaves_dates_empty", () => {
    expect(fromDraft({ month: "2026-12" }, null)).toMatchObject({ start_date: "", end_date: "" });
  });
});

describe("transport and stay", () => {
  it("stay_text_required_when_not_auto", () => {
    const errors = validateTripForm({ ...valid, stay_auto: false, stay_text: "  " }, TODAY);
    expect(errors.stay_text).toBe("form.errors.stayText");
  });

  it("stay_text_over_200_is_an_error", () => {
    expect(validateTripForm({ ...valid, stay_auto: false, stay_text: "a".repeat(200) }, TODAY).stay_text).toBeUndefined();
    expect(validateTripForm({ ...valid, stay_auto: false, stay_text: "a".repeat(201) }, TODAY).stay_text).toBe("form.errors.stayText");
  });

  it("return_copies_outbound_when_same", () => {
    const values: TripFormValues = {
      ...valid,
      transport_auto: false,
      outbound: { mode: "train", depart_time: "08:00", price: "1500000" },
      return_leg: { mode: "bus", depart_time: "", price: "" },
      local_mode: "walk",
    };
    expect(toCreateTripBody(values, "u1", "en").transport).toEqual({
      outbound: { mode: "train", depart_time: "08:00", price_per_person: "1500000" },
      return: { mode: "train", depart_time: "08:00", price_per_person: "1500000" },
      local_mode: "walk",
    });
    const own = toCreateTripBody({ ...values, return_same: false }, "u1", "en").transport;
    expect(own?.return).toEqual({ mode: "bus", depart_time: null, price_per_person: null });
  });

  it("auto_sends_null_transport_and_stay", () => {
    const body = toCreateTripBody(valid, "u1", "en");
    expect([body.transport, body.stay]).toEqual([null, null]);
  });

  it("same_day_trip_sends_null_stay", () => {
    const values = { ...valid, end_date: valid.start_date, stay_auto: false, stay_text: "Hotel A", stay_price: "800000" };
    expect(toCreateTripBody(values, "u1", "en").stay).toBeNull();
    expect(toCreateTripBody({ ...values, end_date: "2026-12-04" }, "u1", "en").stay).toEqual({
      text: "Hotel A",
      price_per_night: "800000",
    });
  });

  it("zero_price_is_an_error", () => {
    const values: TripFormValues = {
      ...valid,
      transport_auto: false,
      return_same: false,
      outbound: { mode: "flight", depart_time: "", price: "0" },
      return_leg: { mode: "flight", depart_time: "", price: "0" },
      stay_auto: false,
      stay_text: "Hotel A",
      stay_price: "0",
    };
    expect(validateTripForm(values, TODAY)).toMatchObject({
      outbound_price: "form.errors.price",
      return_price: "form.errors.price",
      stay_price: "form.errors.price",
    });
  });
});
