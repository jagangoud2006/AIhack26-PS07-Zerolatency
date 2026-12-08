"""12-hour AM/PM and 24-hour time conversion and validation utilities."""

from __future__ import annotations

import re

TIME_24H_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
TIME_12H_RE = re.compile(r"^(0?[1-9]|1[0-2]):([0-5]\d)\s*(AM|PM)$", re.IGNORECASE)


def parse_time_to_minutes(time_str: str) -> int:
    """
    Convert either 24-hour ('09:00', '13:30') or 12-hour ('09:00 AM', '01:30 PM',
    '12:00 AM', '12:00 PM') time strings into minutes since midnight (0..1439).
    """
    raw = str(time_str).strip()
    m12 = TIME_12H_RE.match(raw)
    if m12:
        hour = int(m12.group(1))
        minute = int(m12.group(2))
        period = m12.group(3).upper()
        if period == "AM":
            hour = 0 if hour == 12 else hour
        else:
            hour = 12 if hour == 12 else hour + 12
        return hour * 60 + minute

    m24 = TIME_24H_RE.match(raw)
    if m24:
        hours, mins = int(m24.group(1)), int(m24.group(2))
        return hours * 60 + mins

    raise ValueError(
        f"Invalid time format '{time_str}'. Expected 12-hour (e.g., '09:00 AM') or 24-hour ('09:00')."
    )


def normalize_time_to_24h(time_str: str) -> str:
    """Convert any valid 12-hour or 24-hour time string to canonical 'HH:MM' 24-hour format."""
    mins = parse_time_to_minutes(time_str)
    return minutes_to_time_str(mins)


def minutes_to_time_str(minutes: int) -> str:
    """Format minutes since midnight as canonical 24-hour 'HH:MM'."""
    clamped = max(0, min(23 * 60 + 59, int(round(minutes))))
    return f"{clamped // 60:02d}:{clamped % 60:02d}"


def minutes_to_12h_str(minutes: int) -> str:
    """Format minutes since midnight as 12-hour 'HH:MM AM/PM'."""
    clamped = max(0, min(23 * 60 + 59, int(round(minutes))))
    hour24 = clamped // 60
    minute = clamped % 60
    period = "AM" if hour24 < 12 else "PM"
    hour12 = hour24 % 12
    if hour12 == 0:
        hour12 = 12
    return f"{hour12:02d}:{minute:02d} {period}"


def format_time_12h(time_str: str) -> str:
    """Safely convert a stored 24-hour or 12-hour time string into 'HH:MM AM/PM' display format."""
    if not time_str:
        return ""
    try:
        mins = parse_time_to_minutes(time_str)
        return minutes_to_12h_str(mins)
    except ValueError:
        return str(time_str)


def split_24h_to_12h_parts(time_str: str, default_24h: str = "09:00") -> tuple[int, int, str]:
    """Return (hour_12 [1..12], minute [0..59], period ['AM'|'PM']) from a time string."""
    try:
        mins = parse_time_to_minutes(time_str)
    except ValueError:
        mins = parse_time_to_minutes(default_24h)
    hour24 = mins // 60
    minute = mins % 60
    period = "AM" if hour24 < 12 else "PM"
    hour12 = hour24 % 12
    if hour12 == 0:
        hour12 = 12
    return hour12, minute, period


def parts_12h_to_24h(hour_12: int, minute: int, period: str) -> str:
    """Convert (hour_12, minute, 'AM'/'PM') to canonical 24-hour 'HH:MM'."""
    h = int(hour_12)
    m = int(minute)
    p = str(period).strip().upper()
    if not (1 <= h <= 12):
        raise ValueError(f"12-hour value must be 1..12, got {hour_12}.")
    if not (0 <= m <= 59):
        raise ValueError(f"Minute must be 0..59, got {minute}.")
    if p not in ("AM", "PM"):
        raise ValueError(f"Period must be AM or PM, got {period}.")
    if p == "AM":
        hour24 = 0 if h == 12 else h
    else:
        hour24 = 12 if h == 12 else h + 12
    return f"{hour24:02d}:{m:02d}"

