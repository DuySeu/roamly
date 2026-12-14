"""Booking agent: a short reply and hotel or ticket cards from booking-site search results.

One LLM call per method (purpose ``hotel_options`` or ``flight_options``), parsed and repaired once by
``call_json``. The caller searches, renders the prompt content, and keeps only the cards whose
source it knows."""

from __future__ import annotations

from agents.base_agent import BaseAgent
from core.prompts import flight_options_prompt, hotel_options_prompt
from domain.booking import FlightOptionsReply, HotelOptionsReply
from models.model_router import CallContext


class BookingAgent(BaseAgent):
    # Write the reply and the hotel cards; content is the tagged prompt with the search results
    def hotels(self, content: str, ctx: CallContext) -> HotelOptionsReply:
        return self.ask_json("hotel_options", hotel_options_prompt, HotelOptionsReply, content, ctx)

    # Write the reply and the ticket cards; content is the tagged prompt with the search results
    def flights(self, content: str, ctx: CallContext) -> FlightOptionsReply:
        return self.ask_json(
            "flight_options", flight_options_prompt, FlightOptionsReply, content, ctx
        )
