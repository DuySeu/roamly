"""The wording of edit_plan replies, in the language of the visitor's message; no ids reach them."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date
from decimal import Decimal

from domain.plan import Plan
from domain.plan_edit import Change, ChangeKind
from domain.trip_edits import TripEdit
from domain.trip_request import ProblemCode, RequestProblem
from orchestration.prompt_text import localized

# The ids of a plan's items, stays, transport options and checklist entries
ID_PATTERN = re.compile(r"\b(?:it|ac|tr|ck)_\d+\b")

# Fixed replies, as (English, Vietnamese)
OPEN_TRIP = (
    "Open the trip you want to change first, then ask me again.",
    "Hãy mở chuyến đi bạn muốn thay đổi rồi nhắn lại cho mình nhé.",
)
CANNOT_APPLY = (
    "I could not turn that into a valid change to the plan. Please say which item to change and how.",
    "Mình chưa thể biến yêu cầu đó thành một thay đổi hợp lệ. Hãy nói rõ mục nào cần đổi và đổi thế nào nhé.",
)
CANNOT_REQUEST = (
    "I cannot make that change: {errors}",
    "Mình không thể thay đổi như vậy: {errors}",
)
REPLAN_STARTED = (
    "Re-planning has started. The current plan stays here until the new one is ready.",
    "Đã bắt đầu lập lại kế hoạch. Kế hoạch hiện tại vẫn ở đây cho tới khi bản mới xong.",
)
CHANGED = ("Changed:", "Đã đổi:")

# One line per change, as (English, Vietnamese); ids never reach the visitor
CHANGE_LINES: dict[ChangeKind, tuple[str, str]] = {
    "add_item": ("Added {title} on {day}", "Thêm {title} vào ngày {day}"),
    "update_item": ("Updated {title}", "Cập nhật {title}"),
    "retime_item": (
        "Moved {title}: {old_slot} → {new_slot}",
        "Dời giờ {title}: {old_slot} → {new_slot}",
    ),
    "remove_item": ("Removed {title}", "Bỏ {title}"),
    "move_item": ("Moved {title} to {day}", "Dời {title} sang ngày {day}"),
    "set_accommodation": ("Chose the stay {title}", "Chọn chỗ ở {title}"),
    "choose_option": ("Chose {title} for {leg}", "Chọn {title} cho {leg}"),
    "update_option": ("Updated {title} for {leg}", "Cập nhật {title} cho {leg}"),
    "replace_day": (
        "Replaced the plan for {day} ({count} items)",
        "Thay kế hoạch ngày {day} ({count} mục)",
    ),
    "update_checklist": (
        "Updated the checklist ({count} entries)",
        "Cập nhật danh sách chuẩn bị ({count} mục)",
    ),
    "update_request": ("Updated the trip: {fields}", "Cập nhật chuyến đi: {fields}"),
    "set_travelers": ("Travelers: {old} → {count}{rooms}", "Số người: {old} → {count}{rooms}"),
    "set_dates": ("Dates: {day} – {until}", "Ngày đi: {day} – {until}"),
    "remove_days": (
        "Removed {count} day(s), the trip is now {day} – {until}",
        "Bỏ {count} ngày, chuyến đi còn {day} – {until}",
    ),
}
LEG_NAMES = {
    "outbound": ("getting there", "chiều đi"),
    "return": ("getting back", "chiều về"),
    "local": ("getting around", "đi lại tại chỗ"),
}
FIELD_NAMES = {
    "origin": ("origin", "nơi xuất phát"),
    "language": ("language", "ngôn ngữ"),
}


NOTHING_CHANGED = (
    "The trip is already like that, so I changed nothing.",
    "Chuyến đi đã đúng như vậy rồi, mình không đổi gì.",
)
ASK_WHAT = ("What would you like to change, and on which day?", "Bạn muốn đổi gì và vào ngày nào?")
ROOMS = (" ({count} rooms)", " ({count} phòng)")
DROPPED = (
    "The plans for these days are gone: {days}.",
    "Lịch của các ngày này đã bị bỏ: {days}.",
)
KEPT_PRICES = ("I kept the old price for now: {prices}.", "Mình đang tạm giữ giá cũ: {prices}.")
KEPT_PRICE = {
    "person": ("{title} {amount} per person", "{title} {amount}/người"),
    "night": ("{title} {amount} per room per night", "{title} {amount}/phòng/đêm"),
}
KEPT_TIME = ("The departure {leg} is still {time}.", "Giờ khởi hành {leg} vẫn là {time}.")
KEPT_END = (
    "Tell me if any of this needs updating.",
    "Nếu cần cập nhật, bạn nhắn mình để sửa nhé.",
)
NO_PRICE = (
    "There is no price for {title} yet. Tell me when you have one.",
    "Chưa có giá cho {title}. Nếu có, bạn nhắn mình để cập nhật nhé.",
)
CLASH = (
    'The plan for day {n} may no longer fit, say "redo day {n}" if you want it rearranged.',
    'Lịch ngày {n} có thể không còn khớp, nhắn "đổi plan ngày {n}" nếu bạn muốn xếp lại.',
)
GAPS = {
    "outbound": (
        "You leave {time} earlier, so day {n} has more time. Would you like to add anything?",
        "Bạn khởi hành sớm hơn {time} nên ngày {n} có thêm thời gian. Bạn muốn bổ sung gì không?",
    ),
    "return": (
        "You come back {time} later, so day {n} has more time. Would you like to add anything?",
        "Bạn về muộn hơn {time} nên ngày {n} có thêm thời gian. Bạn muốn bổ sung gì không?",
    ),
}
DAY_NAME = ("day {n} ({day})", "ngày {n} ({day})")
EMPTY_DAYS = (
    "{days} has nothing planned yet. What would you like to do then?",
    "{days} đang trống. Bạn muốn thêm lịch gì cho ngày này không?",
)
NO_STAY = (
    "The trip has no place to stay yet, tell me the hotel once you have picked one.",
    "Chuyến đi chưa có chỗ ở, bạn nhắn tên khách sạn nếu đã chọn nhé.",
)
PART_FAILED = (
    "I could not change the itinerary itself, please tell me again in more detail.",
    "Phần lịch trình chưa sửa được, bạn nhắn lại rõ hơn giúp mình nhé.",
)


# One change in the language of the visitor's message
def change_line(change: Change, message: str) -> str:
    return localized(message, CHANGE_LINES[change.kind]).format(
        title=change.title,
        day=change.day.strftime("%d/%m/%Y") if change.day else "",
        leg=localized(message, LEG_NAMES[change.leg]) if change.leg else "",
        until=change.until.strftime("%d/%m/%Y") if change.until else "",
        old=change.old,
        old_slot=change.old_slot,
        new_slot=change.new_slot,
        count=change.count,
        rooms=localized(message, ROOMS).format(count=change.rooms) if change.rooms else "",
        fields=", ".join(localized(message, FIELD_NAMES.get(f, (f, f))) for f in change.fields),
    )


# Why a request change was refused, as (English, Vietnamese); no field names reach the visitor
PROBLEM_LINES: dict[ProblemCode, tuple[str, str]] = {
    "start_in_past": (
        "the start date must be today ({day}) or later",
        "ngày đi phải từ hôm nay ({day}) trở đi",
    ),
    "end_before_start": (
        "the end date must not be before the start date",
        "ngày về không được trước ngày đi",
    ),
    "too_long": ("a trip lasts at most {count} days", "chuyến đi dài tối đa {count} ngày"),
    "same_day_stay": ("a same-day trip has no hotel", "chuyến đi trong ngày không có khách sạn"),
    "country_unsupported": (
        "trips to {country} are not supported yet",
        "chưa hỗ trợ chuyến đi tới quốc gia {country}",
    ),
    "no_such_day": ("the trip has only {count} days", "chuyến đi chỉ có {count} ngày"),
    "all_days_removed": (
        "a trip needs at least one day",
        "không thể bỏ hết các ngày của chuyến đi",
    ),
    "no_stay": (
        "the trip has no place to stay to set a price for",
        "chuyến đi chưa có chỗ ở để cập nhật giá",
    ),
}


# One refusal reason in the language of the visitor's message
def problem_line(problem: RequestProblem, message: str) -> str:
    return localized(message, PROBLEM_LINES[problem.code]).format(
        day=problem.day.strftime("%d/%m/%Y") if problem.day else "",
        count=problem.count,
        country=problem.country,
    )


# Why a change was refused, every reason in one sentence
def refusal(problems: Sequence[RequestProblem], message: str) -> str:
    reasons = "; ".join(problem_line(p, message) for p in problems)
    return localized(message, CANNOT_REQUEST).format(errors=reasons)


# The model's text with every id replaced by the name of what it stands for; unknown ids are dropped
def without_ids(text: str, plan: Plan) -> str:
    names = {i.id: i.title for day in plan.days for i in day.items}
    names |= {c.id: c.label for c in plan.checklist}
    names |= {o.id: o.summary for o in plan.transport_options}
    names |= {a.id: a.name for a in plan.accommodation}
    named = ID_PATTERN.sub(lambda match: names.get(match[0], ""), text)
    return re.sub(r" +([.,;:!?])", r"\1", re.sub(r" {2,}", " ", named)).strip()


# The reply to an edit: what changed, what was kept from before, and what to ask next. Questions
# about a day the model has just written, or about any day of a trip being re-planned, are left out
def edit_reply(
    edit: TripEdit,
    message: str,
    *,
    written: frozenset[date] = frozenset(),
    explanation: str = "",
    failed: bool = False,
    replanned: bool = False,
) -> str:
    lines = "\n".join(f"- {change_line(c, message)}" for c in edit.changes)
    parts = [explanation, f"{localized(message, CHANGED)}\n{lines}" if lines else ""]
    if edit.dropped_days:
        days = ", ".join(d.strftime("%d/%m") for d in edit.dropped_days)
        parts.append(localized(message, DROPPED).format(days=days))
    parts.append(_kept_text(edit, message))
    if not replanned:
        parts += _day_questions(edit, message, written)
    multi_day = edit.request.end_date > edit.request.start_date
    if "set_trip_dates" in edit.queries and multi_day and not edit.plan.accommodation:
        parts.append(localized(message, NO_STAY))
    if failed:
        parts.append(localized(message, PART_FAILED))
    if replanned:
        parts.append(localized(message, REPLAN_STARTED))
    return "\n\n".join(p for p in parts if p)


# The old prices and times still in use, with the offer to update them, then what has no price
def _kept_text(edit: TripEdit, message: str) -> str:
    vietnamese = localized(message, ("", "vi")) == "vi"
    prices = "; ".join(
        localized(message, KEPT_PRICE[k.unit]).format(
            title=k.title, amount=_money(k.amount, k.currency, vietnamese)
        )
        for k in edit.kept_prices
        if k.amount > 0
    )
    sentences = [localized(message, KEPT_PRICES).format(prices=prices)] if prices else []
    sentences += [
        localized(message, KEPT_TIME).format(leg=localized(message, LEG_NAMES[leg]), time=time)
        for leg, time in edit.kept_times
    ]
    if sentences:
        sentences.append(localized(message, KEPT_END))
    sentences += [
        localized(message, NO_PRICE).format(title=k.title)
        for k in edit.kept_prices
        if k.amount <= 0
    ]
    return " ".join(sentences)


# What may clash, where time was gained and which new days are empty, by day number
def _day_questions(edit: TripEdit, message: str, written: frozenset[date]) -> list[str]:
    number = {day.date: n for n, day in enumerate(edit.plan.days, start=1)}
    ends = {"outbound": edit.request.start_date, "return": edit.request.end_date}
    parts = [
        localized(message, CLASH).format(n=number[day])
        for day in dict.fromkeys(ends[leg] for leg in edit.clashes)
        if day not in written
    ]
    parts += [
        localized(message, GAPS[gap.leg]).format(
            n=number[ends[gap.leg]], time=_duration(gap.minutes, message)
        )
        for gap in edit.gaps
        if ends[gap.leg] not in written
    ]
    empty = [
        localized(message, DAY_NAME).format(n=number[day.date], day=day.date.strftime("%d/%m"))
        for day in edit.plan.days
        if day.date in edit.new_days
        and day.date not in written
        and all(i.option_id for i in day.items)
    ]
    if empty:
        names = ", ".join(empty)
        names = names[0].upper() + names[1:]
        parts.append(localized(message, EMPTY_DAYS).format(days=names))
    return parts


# An amount with thousands separators, "300.000 VND" in Vietnamese and "300,000 VND" in English
def _money(amount: Decimal, currency: str, vietnamese: bool) -> str:
    text = f"{amount:,.2f}".removesuffix(".00")
    if vietnamese:
        text = text.translate(str.maketrans(",.", ".,"))
    return f"{text} {currency}"


# Minutes as hours and minutes in words
def _duration(minutes: int, message: str) -> str:
    hours, rest = divmod(minutes, 60)
    parts = [localized(message, (f"{hours} h", f"{hours} giờ"))] if hours else []
    if rest:
        parts.append(localized(message, (f"{rest} min", f"{rest} phút")))
    return " ".join(parts)
