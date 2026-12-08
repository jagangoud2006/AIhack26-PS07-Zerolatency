"""Warehouse / depot CRUD, validation, default selection, and safe deletion guards."""

from __future__ import annotations

from typing import Any

from database.db import DatabaseManager
from src.road_network import is_valid_coordinate


def validate_warehouse_fields(payload: dict[str, Any]) -> tuple[bool, dict[str, str], dict[str, Any]]:
    """Validate warehouse fields and return (ok, field_errors, cleaned_payload)."""
    field_errors: dict[str, str] = {}
    cleaned: dict[str, Any] = {}

    wh_id = str(payload.get("id", "")).strip().upper()
    if not wh_id:
        field_errors["id"] = "Warehouse ID is required."
    elif " " in wh_id:
        field_errors["id"] = "Warehouse ID cannot contain spaces."
    cleaned["id"] = wh_id

    name = str(payload.get("name", "")).strip()
    if not name:
        field_errors["name"] = "Warehouse name is required."
    cleaned["name"] = name

    address = str(payload.get("address", "")).strip()
    if not address:
        field_errors["address"] = "Warehouse address is required."
    cleaned["address"] = address

    lat_raw = payload.get("latitude")
    lon_raw = payload.get("longitude")
    try:
        lat = float(lat_raw)  # type: ignore[arg-type]
        lon = float(lon_raw)  # type: ignore[arg-type]
        if not is_valid_coordinate(lat, lon):
            field_errors["latitude"] = "Latitude/Longitude must be valid non-zero WGS84 coordinates."
            field_errors["longitude"] = "Latitude/Longitude must be valid non-zero WGS84 coordinates."
        cleaned["latitude"] = round(lat, 6)
        cleaned["longitude"] = round(lon, 6)
    except (TypeError, ValueError):
        field_errors["latitude"] = "Latitude must be a valid decimal number."
        field_errors["longitude"] = "Longitude must be a valid decimal number."

    cleaned["is_default"] = 1 if payload.get("is_default") else 0
    return (len(field_errors) == 0), field_errors, cleaned


class WarehouseManager:
    """Service layer for warehouse management and depot switching."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def list_warehouses(self) -> list[dict[str, Any]]:
        """Return all registered warehouses, default first."""
        return self.db.fetch_all("SELECT * FROM warehouses ORDER BY is_default DESC, id ASC")

    def get_warehouse(self, warehouse_id: str) -> dict[str, Any] | None:
        """Fetch one warehouse by ID."""
        return self.db.fetch_one("SELECT * FROM warehouses WHERE id = ?", (warehouse_id,))

    def get_default_warehouse(self) -> dict[str, Any] | None:
        """Fetch the default warehouse."""
        row = self.db.fetch_one("SELECT * FROM warehouses WHERE is_default = 1 LIMIT 1")
        if row:
            return row
        return self.db.fetch_one("SELECT * FROM warehouses ORDER BY id ASC LIMIT 1")

    def next_warehouse_id(self, prefix: str = "WH-KNL") -> str:
        """Generate the next sequential warehouse ID."""
        rows = self.db.fetch_all("SELECT id FROM warehouses WHERE id LIKE ?", (f"{prefix}-%",))
        max_num = 0
        for r in rows:
            tail = r["id"].replace(f"{prefix}-", "")
            if tail.isdigit():
                max_num = max(max_num, int(tail))
        return f"{prefix}-{max_num + 1:02d}"

    def create_warehouse(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate and create a new warehouse in SQLite."""
        ok, field_errors, cleaned = validate_warehouse_fields(payload)
        if not ok:
            raise ValueError("; ".join(field_errors.values()))
        if self.get_warehouse(cleaned["id"]) is not None:
            raise ValueError(f"Warehouse ID '{cleaned['id']}' already exists.")

        with self.db.connection() as conn:
            if cleaned["is_default"]:
                conn.execute("UPDATE warehouses SET is_default = 0")
            conn.execute(
                """
                INSERT INTO warehouses (id, name, address, latitude, longitude, is_default)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    cleaned["id"],
                    cleaned["name"],
                    cleaned["address"],
                    cleaned["latitude"],
                    cleaned["longitude"],
                    cleaned["is_default"],
                ),
            )
        return self.get_warehouse(cleaned["id"])  # type: ignore[return-value]

    def update_warehouse(self, warehouse_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate and update an existing warehouse and sync vehicles assigned to it."""
        existing = self.get_warehouse(warehouse_id)
        if existing is None:
            raise ValueError(f"Warehouse '{warehouse_id}' not found.")
        merged = {**existing, **payload, "id": warehouse_id}
        ok, field_errors, cleaned = validate_warehouse_fields(merged)
        if not ok:
            raise ValueError("; ".join(field_errors.values()))

        with self.db.connection() as conn:
            if cleaned["is_default"]:
                conn.execute("UPDATE warehouses SET is_default = 0")
            conn.execute(
                """
                UPDATE warehouses
                SET name = ?, address = ?, latitude = ?, longitude = ?, is_default = ?
                WHERE id = ?
                """,
                (
                    cleaned["name"],
                    cleaned["address"],
                    cleaned["latitude"],
                    cleaned["longitude"],
                    cleaned["is_default"],
                    warehouse_id,
                ),
            )
            # Keep vehicles linked to this warehouse in sync
            conn.execute(
                """
                UPDATE vehicles
                SET start_location_name = ?, start_lat = ?, start_lon = ?
                WHERE warehouse_id = ?
                """,
                (cleaned["name"], cleaned["latitude"], cleaned["longitude"], warehouse_id),
            )
        return self.get_warehouse(warehouse_id)  # type: ignore[return-value]

    def set_default_warehouse(self, warehouse_id: str) -> dict[str, Any]:
        """Set one registered warehouse as the default starting depot."""
        existing = self.get_warehouse(warehouse_id)
        if existing is None:
            raise ValueError(f"Warehouse '{warehouse_id}' not found.")
        with self.db.connection() as conn:
            conn.execute("UPDATE warehouses SET is_default = 0")
            conn.execute("UPDATE warehouses SET is_default = 1 WHERE id = ?", (warehouse_id,))
        return self.get_warehouse(warehouse_id)  # type: ignore[return-value]

    def delete_warehouse(self, warehouse_id: str) -> bool:
        """Delete a warehouse only if it is not default and not referenced by historical runs or vehicles."""
        existing = self.get_warehouse(warehouse_id)
        if existing is None:
            return False
        if existing["is_default"]:
            raise ValueError("Cannot delete the default warehouse. Set another warehouse as default first.")
        ref_run = self.db.fetch_one(
            "SELECT COUNT(*) AS cnt FROM optimisation_runs WHERE warehouse_id = ?",
            (warehouse_id,),
        )
        if ref_run and ref_run["cnt"] > 0:
            raise ValueError(
                f"Cannot delete '{warehouse_id}' because {ref_run['cnt']} historical optimisation run(s) reference it."
            )
        ref_veh = self.db.fetch_one(
            "SELECT COUNT(*) AS cnt FROM vehicles WHERE warehouse_id = ?",
            (warehouse_id,),
        )
        if ref_veh and ref_veh["cnt"] > 0:
            raise ValueError(
                f"Cannot delete '{warehouse_id}' because {ref_veh['cnt']} vehicle(s) are assigned to it."
            )
        return self.db.execute("DELETE FROM warehouses WHERE id = ?", (warehouse_id,)) > 0

