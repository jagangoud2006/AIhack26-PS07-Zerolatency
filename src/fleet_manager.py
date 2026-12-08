"""Vehicle fleet validation, CRUD, utilisation metrics, and enable/disable controls."""

from __future__ import annotations

from typing import Any

from database.db import DatabaseManager
from src.config import DEFAULT_DEPOT, VEHICLE_STATUSES
from src.order_manager import parse_time_to_minutes


def validate_vehicle_payload(payload: dict[str, Any]) -> tuple[bool, list[str], dict[str, Any]]:
    """Validate and normalize a vehicle record."""
    errors: list[str] = []
    cleaned: dict[str, Any] = {}

    vehicle_id = str(payload.get("vehicle_id", "")).strip()
    if not vehicle_id:
        errors.append("Vehicle ID is required.")
    cleaned["vehicle_id"] = vehicle_id

    reg = str(payload.get("registration_number", "")).strip().upper()
    if not reg:
        errors.append("Registration number is required.")
    cleaned["registration_number"] = reg

    v_type = str(payload.get("vehicle_type", "")).strip()
    if not v_type:
        errors.append("Vehicle type is required.")
    cleaned["vehicle_type"] = v_type

    try:
        cap = float(payload["max_capacity"])
        if cap <= 0:
            errors.append("Maximum capacity must be greater than 0 kg.")
        cleaned["max_capacity"] = round(cap, 2)
    except (KeyError, TypeError, ValueError):
        errors.append("Maximum capacity must be a positive number.")

    try:
        load = float(payload.get("current_load", 0.0))
        if load < 0:
            errors.append("Current load cannot be negative.")
        if "max_capacity" in cleaned and load > cleaned["max_capacity"]:
            errors.append("Current load cannot exceed maximum capacity.")
        cleaned["current_load"] = round(load, 2)
    except (TypeError, ValueError):
        errors.append("Current load must be a valid number.")

    driver_name = str(payload.get("driver_name", "")).strip()
    if not driver_name:
        errors.append("Driver name is required.")
    cleaned["driver_name"] = driver_name

    cleaned["driver_contact"] = str(payload.get("driver_contact", "")).strip() or "N/A"
    cleaned["start_location_name"] = (
        str(payload.get("start_location_name", DEFAULT_DEPOT["name"])).strip()
        or DEFAULT_DEPOT["name"]
    )

    try:
        lat = float(payload.get("start_lat", DEFAULT_DEPOT["latitude"]))
        lon = float(payload.get("start_lon", DEFAULT_DEPOT["longitude"]))
        if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
            errors.append("Starting depot coordinates are invalid.")
        cleaned["start_lat"] = round(lat, 6)
        cleaned["start_lon"] = round(lon, 6)
    except (TypeError, ValueError):
        errors.append("Starting latitude/longitude must be valid decimal numbers.")

    s_start = str(payload.get("shift_start", "08:00")).strip()
    s_end = str(payload.get("shift_end", "18:30")).strip()
    try:
        m_start = parse_time_to_minutes(s_start)
        m_end = parse_time_to_minutes(s_end)
        if m_start >= m_end:
            errors.append("Shift start time must be earlier than shift end time.")
    except ValueError as exc:
        errors.append(str(exc))
    cleaned["shift_start"] = s_start
    cleaned["shift_end"] = s_end

    status = str(payload.get("status", "Active")).strip()
    if status not in VEHICLE_STATUSES:
        errors.append(f"Operational status must be one of {VEHICLE_STATUSES}.")
    cleaned["status"] = status
    cleaned["is_enabled"] = 0 if status in ("Disabled", "Maintenance") else int(payload.get("is_enabled", 1))

    return (len(errors) == 0), errors, cleaned


class FleetManager:
    """Service layer for fleet CRUD, activation, and capacity tracking."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def list_vehicles(self, enabled_only: bool = False) -> list[dict[str, Any]]:
        """Return all vehicles or only enabled operational vehicles."""
        query = "SELECT * FROM vehicles"
        if enabled_only:
            query += " WHERE is_enabled = 1 AND status IN ('Active', 'In Transit')"
        query += " ORDER BY vehicle_id ASC"
        return self.db.fetch_all(query)

    def get_vehicle(self, vehicle_id: str) -> dict[str, Any] | None:
        """Fetch a single vehicle by ID."""
        return self.db.fetch_one("SELECT * FROM vehicles WHERE vehicle_id = ?", (vehicle_id,))

    def create_vehicle(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate and add a new vehicle."""
        ok, errors, cleaned = validate_vehicle_payload(payload)
        if not ok:
            raise ValueError("; ".join(errors))
        if self.get_vehicle(cleaned["vehicle_id"]) is not None:
            raise ValueError(f"Vehicle ID '{cleaned['vehicle_id']}' already exists.")
        dup_reg = self.db.fetch_one(
            "SELECT vehicle_id FROM vehicles WHERE registration_number = ?",
            (cleaned["registration_number"],),
        )
        if dup_reg is not None:
            raise ValueError(
                f"Registration number '{cleaned['registration_number']}' is already assigned to {dup_reg['vehicle_id']}."
            )

        self.db.execute(
            """
            INSERT INTO vehicles (
                vehicle_id, registration_number, vehicle_type, max_capacity,
                current_load, driver_name, driver_contact, start_location_name,
                start_lat, start_lon, shift_start, shift_end, status, is_enabled
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cleaned["vehicle_id"],
                cleaned["registration_number"],
                cleaned["vehicle_type"],
                cleaned["max_capacity"],
                cleaned["current_load"],
                cleaned["driver_name"],
                cleaned["driver_contact"],
                cleaned["start_location_name"],
                cleaned["start_lat"],
                cleaned["start_lon"],
                cleaned["shift_start"],
                cleaned["shift_end"],
                cleaned["status"],
                cleaned["is_enabled"],
            ),
        )
        return self.get_vehicle(cleaned["vehicle_id"])  # type: ignore[return-value]

    def update_vehicle(self, vehicle_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate and update an existing vehicle."""
        existing = self.get_vehicle(vehicle_id)
        if existing is None:
            raise ValueError(f"Vehicle '{vehicle_id}' not found.")
        merged = {**existing, **payload, "vehicle_id": vehicle_id}
        ok, errors, cleaned = validate_vehicle_payload(merged)
        if not ok:
            raise ValueError("; ".join(errors))

        self.db.execute(
            """
            UPDATE vehicles SET
                registration_number = ?,
                vehicle_type = ?,
                max_capacity = ?,
                current_load = ?,
                driver_name = ?,
                driver_contact = ?,
                start_location_name = ?,
                start_lat = ?,
                start_lon = ?,
                shift_start = ?,
                shift_end = ?,
                status = ?,
                is_enabled = ?
            WHERE vehicle_id = ?
            """,
            (
                cleaned["registration_number"],
                cleaned["vehicle_type"],
                cleaned["max_capacity"],
                cleaned["current_load"],
                cleaned["driver_name"],
                cleaned["driver_contact"],
                cleaned["start_location_name"],
                cleaned["start_lat"],
                cleaned["start_lon"],
                cleaned["shift_start"],
                cleaned["shift_end"],
                cleaned["status"],
                cleaned["is_enabled"],
                vehicle_id,
            ),
        )
        return self.get_vehicle(vehicle_id)  # type: ignore[return-value]

    def toggle_vehicle(self, vehicle_id: str, enable: bool) -> dict[str, Any]:
        """Enable or disable a vehicle."""
        status = "Active" if enable else "Disabled"
        return self.update_vehicle(
            vehicle_id,
            {"is_enabled": 1 if enable else 0, "status": status},
        )

    def delete_vehicle(self, vehicle_id: str) -> bool:
        """Remove a vehicle from the fleet."""
        return self.db.execute("DELETE FROM vehicles WHERE vehicle_id = ?", (vehicle_id,)) > 0

    def update_vehicle_loads(self, loads_by_vehicle: dict[str, float]) -> None:
        """Persist current assigned load (kg) per vehicle, validating capacity."""
        vehicles = {v["vehicle_id"]: v for v in self.list_vehicles()}
        for vid, load in loads_by_vehicle.items():
            if vid in vehicles and load > vehicles[vid]["max_capacity"] + 1e-6:
                raise ValueError(
                    f"Capacity violation on {vid}: load {load:.1f} kg exceeds max {vehicles[vid]['max_capacity']:.1f} kg."
                )
        self.db.execute("UPDATE vehicles SET current_load = 0")
        rows = [(round(float(load), 2), vid) for vid, load in loads_by_vehicle.items()]
        if rows:
            self.db.execute_many(
                "UPDATE vehicles SET current_load = ? WHERE vehicle_id = ?",
                rows,
            )

    def next_vehicle_id(self) -> str:
        """Generate next sequential vehicle ID."""
        rows = self.db.fetch_all("SELECT vehicle_id FROM vehicles")
        max_num = 0
        for row in rows:
            tail = row["vehicle_id"].split("-")[-1]
            if tail.isdigit():
                max_num = max(max_num, int(tail))
        return f"VEH-KNL-{max_num + 1:02d}"

