"""Order validation, CRUD operations, CSV import/export, and filtering."""

from __future__ import annotations

import io
import re
from typing import Any

import pandas as pd

from database.db import DatabaseManager
from src.config import KURNOOL_BOUNDS, ORDER_PRIORITIES, ORDER_STATUSES

TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")

REQUIRED_CSV_COLUMNS = [
    "order_id",
    "customer_name",
    "customer_address",
    "latitude",
    "longitude",
    "demand",
    "earliest_time",
    "latest_time",
]


def parse_time_to_minutes(time_str: str) -> int:
    """Convert HH:MM string to minutes since midnight."""
    match = TIME_RE.match(str(time_str).strip())
    if not match:
        raise ValueError(f"Invalid time format '{time_str}'. Expected HH:MM (24-hour).")
    hours, mins = int(match.group(1)), int(match.group(2))
    return hours * 60 + mins


def minutes_to_time_str(minutes: int) -> str:
    """Format minutes since midnight as HH:MM."""
    clamped = max(0, min(23 * 60 + 59, int(round(minutes))))
    return f"{clamped // 60:02d}:{clamped % 60:02d}"


def validate_order_payload(
    payload: dict[str, Any],
    enforce_kurnool_bounds: bool = False,
) -> tuple[bool, list[str], dict[str, Any]]:
    """Validate and normalize an order dictionary."""
    errors: list[str] = []
    cleaned: dict[str, Any] = {}

    order_id = str(payload.get("order_id", "")).strip()
    if not order_id:
        errors.append("Order ID is required.")
    cleaned["order_id"] = order_id

    customer_name = str(payload.get("customer_name", "")).strip()
    if not customer_name:
        errors.append("Customer name is required.")
    cleaned["customer_name"] = customer_name

    customer_address = str(payload.get("customer_address", "")).strip()
    if not customer_address:
        errors.append("Customer address is required.")
    cleaned["customer_address"] = customer_address

    try:
        lat = float(payload["latitude"])
        if not (-90.0 <= lat <= 90.0) or lat == 0.0:
            errors.append(f"Latitude {lat} is out of valid range.")
        elif enforce_kurnool_bounds and not (
            KURNOOL_BOUNDS["min_lat"] - 0.15 <= lat <= KURNOOL_BOUNDS["max_lat"] + 0.15
        ):
            errors.append(f"Latitude {lat} is outside the Kurnool service region.")
        cleaned["latitude"] = round(lat, 6)
    except (KeyError, TypeError, ValueError):
        errors.append("Latitude must be a valid decimal coordinate.")

    try:
        lon = float(payload["longitude"])
        if not (-180.0 <= lon <= 180.0) or lon == 0.0:
            errors.append(f"Longitude {lon} is out of valid range.")
        elif enforce_kurnool_bounds and not (
            KURNOOL_BOUNDS["min_lon"] - 0.15 <= lon <= KURNOOL_BOUNDS["max_lon"] + 0.15
        ):
            errors.append(f"Longitude {lon} is outside the Kurnool service region.")
        cleaned["longitude"] = round(lon, 6)
    except (KeyError, TypeError, ValueError):
        errors.append("Longitude must be a valid decimal coordinate.")

    try:
        demand = float(payload["demand"])
        if demand <= 0:
            errors.append("Package demand/weight must be greater than 0 kg.")
        cleaned["demand"] = round(demand, 2)
    except (KeyError, TypeError, ValueError):
        errors.append("Package demand/weight must be a positive number.")

    earliest = str(payload.get("earliest_time", "")).strip()
    latest = str(payload.get("latest_time", "")).strip()
    try:
        e_min = parse_time_to_minutes(earliest)
        l_min = parse_time_to_minutes(latest)
        if e_min >= l_min:
            errors.append(
                f"Earliest delivery time ({earliest}) must be before latest delivery time ({latest})."
            )
    except ValueError as exc:
        errors.append(str(exc))
    cleaned["earliest_time"] = earliest
    cleaned["latest_time"] = latest

    try:
        service_dur = int(float(payload.get("service_duration_min", 5)))
        if service_dur < 0 or service_dur > 180:
            errors.append("Service duration must be between 0 and 180 minutes.")
        cleaned["service_duration_min"] = service_dur
    except (TypeError, ValueError):
        errors.append("Service duration must be a whole number of minutes.")

    priority = str(payload.get("priority", "Normal")).strip().title()
    if priority not in ORDER_PRIORITIES:
        errors.append(f"Priority '{priority}' must be one of {ORDER_PRIORITIES}.")
    cleaned["priority"] = priority

    status = str(payload.get("status", "Pending")).strip().title()
    if status not in ORDER_STATUSES:
        errors.append(f"Status '{status}' must be one of {ORDER_STATUSES}.")
    cleaned["status"] = status

    cleaned["customer_phone"] = str(payload.get("customer_phone", "") or "").strip()
    cleaned["is_demo"] = int(payload.get("is_demo", 0))

    return (len(errors) == 0), errors, cleaned


class OrderManager:
    """Service layer for order persistence, filtering, and validated CSV import."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def list_orders(
        self,
        search: str = "",
        priority: str = "All",
        status: str = "All",
    ) -> list[dict[str, Any]]:
        """Query orders with optional search and priority/status filters."""
        query = "SELECT * FROM orders WHERE 1=1"
        params: list[Any] = []

        if search.strip():
            like = f"%{search.strip()}%"
            query += " AND (order_id LIKE ? OR customer_name LIKE ? OR customer_address LIKE ?)"
            params.extend([like, like, like])

        if priority and priority != "All":
            query += " AND priority = ?"
            params.append(priority)

        if status and status != "All":
            query += " AND status = ?"
            params.append(status)

        query += " ORDER BY CASE priority WHEN 'Urgent' THEN 1 WHEN 'High' THEN 2 ELSE 3 END, order_id ASC"
        return self.db.fetch_all(query, tuple(params))

    def get_order(self, order_id: str) -> dict[str, Any] | None:
        """Fetch a single order by ID."""
        return self.db.fetch_one("SELECT * FROM orders WHERE order_id = ?", (order_id,))

    def create_order(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate and insert a new order."""
        ok, errors, cleaned = validate_order_payload(payload)
        if not ok:
            raise ValueError("; ".join(errors))

        if self.get_order(cleaned["order_id"]) is not None:
            raise ValueError(f"Duplicate Order ID '{cleaned['order_id']}' already exists.")

        self.db.execute(
            """
            INSERT INTO orders (
                order_id, customer_name, customer_address, latitude, longitude,
                demand, earliest_time, latest_time, service_duration_min,
                priority, status, customer_phone, is_demo
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cleaned["order_id"],
                cleaned["customer_name"],
                cleaned["customer_address"],
                cleaned["latitude"],
                cleaned["longitude"],
                cleaned["demand"],
                cleaned["earliest_time"],
                cleaned["latest_time"],
                cleaned["service_duration_min"],
                cleaned["priority"],
                cleaned["status"],
                cleaned["customer_phone"],
                cleaned["is_demo"],
            ),
        )
        return self.get_order(cleaned["order_id"])  # type: ignore[return-value]

    def update_order(self, order_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate and update an existing order."""
        existing = self.get_order(order_id)
        if existing is None:
            raise ValueError(f"Order '{order_id}' does not exist.")

        merged = {**existing, **payload, "order_id": order_id}
        ok, errors, cleaned = validate_order_payload(merged)
        if not ok:
            raise ValueError("; ".join(errors))

        self.db.execute(
            """
            UPDATE orders SET
                customer_name = ?,
                customer_address = ?,
                latitude = ?,
                longitude = ?,
                demand = ?,
                earliest_time = ?,
                latest_time = ?,
                service_duration_min = ?,
                priority = ?,
                status = ?,
                customer_phone = ?,
                is_demo = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE order_id = ?
            """,
            (
                cleaned["customer_name"],
                cleaned["customer_address"],
                cleaned["latitude"],
                cleaned["longitude"],
                cleaned["demand"],
                cleaned["earliest_time"],
                cleaned["latest_time"],
                cleaned["service_duration_min"],
                cleaned["priority"],
                cleaned["status"],
                cleaned["customer_phone"],
                cleaned["is_demo"],
                order_id,
            ),
        )
        return self.get_order(order_id)  # type: ignore[return-value]

    def delete_order(self, order_id: str) -> bool:
        """Delete an order by ID."""
        affected = self.db.execute("DELETE FROM orders WHERE order_id = ?", (order_id,))
        return affected > 0

    def update_order_statuses(self, order_ids: list[str], status: str) -> int:
        """Bulk-update order status."""
        if not order_ids:
            return 0
        if status not in ORDER_STATUSES:
            raise ValueError(f"Invalid status '{status}'.")
        rows = [(status, oid) for oid in order_ids]
        return self.db.execute_many(
            "UPDATE orders SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE order_id = ?",
            rows,
        )

    def import_csv(
        self,
        file_bytes: bytes,
        overwrite_duplicates: bool = False,
    ) -> dict[str, Any]:
        """Parse, validate, and import orders from uploaded CSV bytes."""
        try:
            df = pd.read_csv(io.BytesIO(file_bytes))
        except Exception as exc:
            raise ValueError(f"Unable to parse CSV file: {exc}") from exc

        df.columns = [str(c).strip().lower() for c in df.columns]
        missing_cols = [c for c in REQUIRED_CSV_COLUMNS if c not in df.columns]
        if missing_cols:
            raise ValueError(f"CSV is missing required columns: {', '.join(missing_cols)}")

        existing_ids = {
            row["order_id"] for row in self.db.fetch_all("SELECT order_id FROM orders")
        }
        seen_in_file: set[str] = set()
        valid_rows: list[dict[str, Any]] = []
        invalid_rows: list[dict[str, Any]] = []

        for idx, raw_row in df.iterrows():
            row_dict = {k: (None if pd.isna(v) else v) for k, v in raw_row.to_dict().items()}
            row_dict.setdefault("service_duration_min", 5)
            row_dict.setdefault("priority", "Normal")
            row_dict.setdefault("status", "Pending")
            row_dict.setdefault("is_demo", 0)

            ok, errors, cleaned = validate_order_payload(row_dict)
            oid = cleaned.get("order_id", "")
            if oid in seen_in_file:
                ok = False
                errors.append(f"Duplicate Order ID '{oid}' within uploaded CSV.")
            elif oid in existing_ids and not overwrite_duplicates:
                ok = False
                errors.append(f"Order ID '{oid}' already exists in database.")

            if oid:
                seen_in_file.add(oid)

            if ok:
                valid_rows.append(cleaned)
            else:
                invalid_rows.append(
                    {
                        "row_number": int(idx) + 2,
                        "order_id": oid or "(missing)",
                        "customer_name": str(row_dict.get("customer_name") or ""),
                        "errors": "; ".join(errors),
                    }
                )

        imported_count = 0
        for row in valid_rows:
            if row["order_id"] in existing_ids and overwrite_duplicates:
                self.update_order(row["order_id"], row)
            else:
                self.create_order(row)
            imported_count += 1

        return {
            "total_rows": len(df),
            "imported_count": imported_count,
            "invalid_count": len(invalid_rows),
            "invalid_rows": invalid_rows,
        }

    def export_csv(self, orders: list[dict[str, Any]] | None = None) -> bytes:
        """Export orders to UTF-8 CSV bytes."""
        records = orders if orders is not None else self.list_orders()
        df = pd.DataFrame(records)
        return df.to_csv(index=False).encode("utf-8")

    def next_order_id(self, prefix: str = "ORD-KNL") -> str:
        """Generate the next sequential order ID."""
        rows = self.db.fetch_all(
            "SELECT order_id FROM orders WHERE order_id LIKE ?",
            (f"{prefix}-%",),
        )
        max_num = 0
        for row in rows:
            tail = row["order_id"].replace(f"{prefix}-", "")
            if tail.isdigit():
                max_num = max(max_num, int(tail))
        return f"{prefix}-{max_num + 1:03d}"

