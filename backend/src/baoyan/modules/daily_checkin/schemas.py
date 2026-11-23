from datetime import date, datetime
from pydantic import BaseModel


class Activity(BaseModel):
    id: str
    title: str
    reason: str


class Card(BaseModel):
    fortune: str
    message: str
    good: list[Activity]
    bad: list[Activity]
    content_version: int
    checked_at: datetime


class Today(BaseModel):
    date: date
    next_reset_at: datetime
    card: Card | None
    total_days: int
    streak_days: int
