from datetime import date
from decimal import Decimal

from domain.fixed_choices import choices_from_plan, fixed_stay, fixed_transport_options
from domain.plan import Accommodation, TransportOption
from tests.fixtures.builders import dalat_fixed_request, dalat_plan, dalat_request

REQ_FIXED = dalat_fixed_request()


def by_leg(request, estimates=None):
    return {o.leg: o for o in fixed_transport_options(request, estimates or {})}


def test_visitor_price_and_time_are_kept():
    out = by_leg(REQ_FIXED)
    assert out["outbound"].depart == "2026-12-20T08:00"
    assert out["return"].depart == "2026-12-23T08:00"
    assert out["outbound"].price_per_person == Decimal("1500000")
    assert out["outbound"].price_basis == "visitor" and out["outbound"].chosen
    assert out["outbound"].summary == "Máy bay Hà Nội → Đà Lạt"
    assert out["local"].summary == "Xe máy – Đà Lạt"


def test_no_transport_means_no_options():
    assert fixed_transport_options(dalat_request(), {}) == ()


def test_missing_price_takes_the_model_estimate():
    ret = REQ_FIXED.transport.return_.model_copy(update={"price_per_person": None})
    req = REQ_FIXED.model_copy(
        update={"transport": REQ_FIXED.transport.model_copy(update={"return_": ret})}
    )
    est = TransportOption(leg="return", mode="train", summary="x", price_per_person=Decimal(900000))
    out = by_leg(req, {"return": est})
    assert out["return"].price_per_person == Decimal(900000)
    assert out["return"].price_basis == "estimate"
    assert by_leg(req)["return"].price_per_person == 0


def test_no_time_means_no_depart():
    out = REQ_FIXED.transport.outbound.model_copy(update={"depart_time": None})
    req = REQ_FIXED.model_copy(
        update={"transport": REQ_FIXED.transport.model_copy(update={"outbound": out})}
    )
    assert by_leg(req)["outbound"].depart is None


def test_moved_dates_keep_the_time():
    moved = REQ_FIXED.model_copy(
        update={"start_date": date(2026, 12, 22), "end_date": date(2026, 12, 25)}
    )
    assert by_leg(moved)["outbound"].depart == "2026-12-22T08:00"


def test_stay_rooms_and_dates():
    stay = fixed_stay(REQ_FIXED.model_copy(update={"travelers": 3}), None)
    assert stay.rooms == 2 and stay.check_in == REQ_FIXED.start_date and stay.chosen
    assert stay.price_per_night == Decimal(800000) and stay.price_basis == "visitor"
    assert fixed_stay(dalat_request(), None) is None


def test_choices_from_plan_leaves_ai_trips_alone():
    assert choices_from_plan(dalat_plan(), dalat_request()) == dalat_request()


def test_choices_from_plan_round_trips_fixed_options():
    plan = dalat_plan().model_copy(
        update={
            "transport_options": fixed_transport_options(REQ_FIXED, {}),
            "accommodation": (fixed_stay(REQ_FIXED, None),),
        }
    )
    assert choices_from_plan(plan, REQ_FIXED) == REQ_FIXED


def test_choices_from_plan_reads_a_changed_hotel():
    hotel = Accommodation(
        name="Ana Mandara",
        area="Phường 5",
        check_in=REQ_FIXED.start_date,
        check_out=REQ_FIXED.end_date,
        price_per_night=Decimal(2000000),
        price_basis="estimate",
        chosen=True,
    )
    plan = dalat_plan().model_copy(update={"accommodation": (hotel,)})
    stay = choices_from_plan(plan, REQ_FIXED).stay
    assert stay.text == "Ana Mandara, Phường 5"
    assert stay.price_per_night is None


def test_choices_from_plan_keeps_old_choice_without_chosen_option():
    plan = dalat_plan().model_copy(update={"transport_options": (), "accommodation": ()})
    assert choices_from_plan(plan, REQ_FIXED) == REQ_FIXED
