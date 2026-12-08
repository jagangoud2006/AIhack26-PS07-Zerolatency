"""Vehicle fleet validation (field-level), CRUD, capacity explanation helpers, and warehouse linkage."""

from __future__ import annotations

import math
from typing import Any

from database.db import DatabaseManager
from src.config import DEFAULT_DEPOT, VEHICLE_STATUSES
from src.road_network import is_valid_coordinate
from src.time_utils import format_time_12h, normalize_time_to_24h, parse_time_to_minutes


def compute_vehicle_capacity_summary(vehicle: dict[str, Any]) -> dict[str, Any]:
    """
    Compute individual vehicle capacity metrics and visual interpretation band.
    Formula: Capacity Utilisation (%) = (Current Assigned Load / Maximum Vehicle Capacity) * 100
    """
    max_cap = float(vehicle.get("max_capacity", 0.0))
    assigned = float(vehicle.get("current_load", 0.0))
    remaining = round(max_cap - assigned, 2)
    util_pct = round((assigned / max_cap) * 100.0, 1) if max_cap > 0 else 0.0

    if util_pct > 100.0 + 1e-6:
        band = "Over capacity (Invalid)"
        band_level = "danger"
    elif util_pct > 85.0:
        band = "High utilisation"
        band_level = "warning"
    elif util_pct > 60.0:
        band = "Moderate utilisation"
        band_level = "teal"
    else:
        band = "Low utilisation"
        band_level = "success"

    return {
        "max_capacity_kg": round(max_cap, 2),
        "assigned_load_kg": round(assigned, 2),
        "remaining_capacity_kg": remaining,
        "utilisation_pct": util_pct,
        "band_label": band,
        "band_level": band_level,
    }


def compute_fleet_capacity_summary(vehicles: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Compute aggregate fleet capacity utilisation strictly across enabled operational vehicles.
    """
    enabled = [v for v in vehicles if v.get("is_enabled", 1) == 1 and v.get("status") in ("Active", "In Transit")]
    total_cap = round(sum(float(v["max_capacity"]) for v in enabled), 2)
    total_load = round(sum(float(v.get("current_load", 0.0)) for v in enabled), 2)
    remaining = round(total_cap - total_load, 2)
    util_pct = round((total_load / total_cap) * 100.0, 1) if total_cap > 0 else 0.0
    return {
        "enabled_count": len(enabled),
        "total_count": len(vehicles),
        "total_max_capacity_kg": total_cap,
        "total_assigned_load_kg": total_load,
        "total_remaining_capacity_kg": remaining,
        "fleet_utilisation_pct": util_pct,
    }


def validate_vehicle_fields(payload: dict[str, Any]) -> tuple[bool, dict[str, str], dict[str, Any]]:
    """Validate vehicle fields and return (ok, field_errors, cleaned_payload)."""
    field_errors: dict[str, str] = {}
    cleaned: dict[str, Any] = {}

    vehicle_id = str(payload.get("vehicle_id", "")).strip()
    if not vehicle_id:
        field_errors["vehicle_id"] = "Vehicle ID is required."
    elif " " in vehicle_id:
        field_errors["vehicle_id"] = "Vehicle ID cannot contain spaces."
    cleaned["vehicle_id"] = vehicle_id

    reg = str(payload.get("registration_number", "")).strip().upper()
    if not reg or len(reg) < 4:
        field_errors["registration_number"] = "Valid registration number is required (e.g., AP-21-TC-4101)."
    cleaned["registration_number"] = reg

    v_type = str(payload.get("vehicle_type", "")).strip()
    if not v_type:
        field_errors["vehicle_type"] = "Vehicle type is required."
    cleaned["vehicle_type"] = v_type

    try:
        cap = float(payload["max_capacity"])
        if not math.isfinite(cap) or cap <= 0:
            field_errors["max_capacity"] = "Maximum capacity must be greater than 0 kg."
        cleaned["max_capacity"] = round(cap, 2)
    except (KeyError, TypeError, ValueError):
        field_errors["max_capacity"] = "Maximum capacity must be a positive number."

    try:
        load = float(payload.get("current_load", 0.0))
        if not math.isfinite(load) or load < 0:
            field_errors["current_load"] = "Current assigned load cannot be negative."
        elif "max_capacity" in cleaned and cleaned["max_capacity"] > 0 and load > cleaned["max_capacity"]:
            field_errors["current_load"] = (
                f"Current load ({load:.1f} kg) cannot exceed maximum capacity ({cleaned['max_capacity']:.1f} kg)."
            )
        cleaned["current_load"] = round(load, 2)
    except (TypeError, ValueError):
        field_errors["current_load"] = "Current load must be a valid number."

    cleaned["driver_id"] = str(payload.get("driver_id") or "").strip().upper() or None
    driver_name = str(payload.get("driver_name", "")).strip()
    if not driver_name:
        field_errors["driver_name"] = "Driver name is required."
    cleaned["driver_name"] = driver_name

    driver_contact = str(payload.get("driver_contact", "")).strip()
    if not driver_contact:
        field_errors["driver_contact"] = "Driver contact number is required."
    cleaned["driver_contact"] = driver_contact or "N/A"

    cleaned["warehouse_id"] = str(payload.get("warehouse_id") or DEFAULT_DEPOT["id"]).strip()
    cleaned["start_location_name"] = (
        str(payload.get("start_location_name", DEFAULT_DEPOT["name"])).strip()
        or DEFAULT_DEPOT["name"]
    )

    try:
        lat = float(payload.get("start_lat", DEFAULT_DEPOT["latitude"]))
        lon = float(payload.get("start_lon", DEFAULT_DEPOT["longitude"]))
        if not is_valid_coordinate(lat, lon):
            field_errors["warehouse_id"] = "Assigned depot coordinates are invalid."
        cleaned["start_lat"] = round(lat, 6)
        cleaned["start_lon"] = round(lon, 6)
    except (TypeError, ValueError):
        field_errors["warehouse_id"] = "Assigned depot latitude/longitude must be valid decimal numbers."

    s_start_raw = str(payload.get("shift_start", "08:00")).strip()
    s_end_raw = str(payload.get("shift_end", "18:30")).strip()
    m_start: int | None = None
    m_end: int | None = None
    try:
        m_start = parse_time_to_minutes(s_start_raw)
        cleaned["shift_start"] = normalize_time_to_24h(s_start_raw)
    except ValueError as exc:
        field_errors["shift_start"] = str(exc)
        cleaned["shift_start"] = s_start_raw

    try:
        m_end = parse_time_to_minutes(s_end_raw)
        cleaned["shift_end"] = normalize_time_to_24h(s_end_raw)
    except ValueError as exc:
        field_errors["shift_end"] = str(exc)
        cleaned["shift_end"] = s_end_raw

    if m_start is not None and m_end is not None and m_start >= m_end:
        field_errors["shift_end"] = (
            f"Shift end ({format_time_12h(cleaned['shift_end'])}) must be later than "
            f"shift start ({format_time_12h(cleaned['shift_start'])})."
        )

    status = str(payload.get("status", "Active")).strip()
    if status not in VEHICLE_STATUSES:
        field_errors["status"] = f"Operational status must be one of {VEHICLE_STATUSES}."
    cleaned["status"] = status
    cleaned["is_enabled"] = 0 if status in ("Disabled", "Maintenance") else int(payload.get("is_enabled", 1))

    return (len(field_errors) == 0), field_errors, cleaned


def validate_vehicle_payload(payload: dict[str, Any]) -> tuple[bool, list[str], dict[str, Any]]:
    """Backward-compatible wrapper returning (ok, list_of_errors, cleaned)."""
    ok, field_errors, cleaned = validate_vehicle_fields(payload)
    return ok, list(field_errors.values()), cleaned


class FleetManager:
    """Service layer for fleet CRUD, activation, capacity tracking, and warehouse linkage."""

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

    def _ensure_driver_record(
        self,
        driver_id: str | None,
        driver_name: str,
        driver_contact: str,
        warehouse_id: str,
        status: str,
    ) -> tuple[str, str, str]:
        """Resolve an existing driver by driver_id or create a driver record automatically."""
        if driver_id:
            drv = self.db.fetch_one("SELECT * FROM drivers WHERE driver_id = ?", (driver_id,))
            if drv is None:
                raise ValueError(f"Driver ID '{driver_id}' does not exist in drivers table.")
            return drv["driver_id"], drv["name"], drv["phone"]

        existing_by_name = self.db.fetch_one(
            "SELECT * FROM drivers WHERE LOWER(name) = LOWER(?) AND phone = ?",
            (driver_name, driver_contact),
        )
        if existing_by_name:
            return existing_by_name["driver_id"], existing_by_name["name"], existing_by_name["phone"]

        rows = self.db.fetch_all("SELECT driver_id FROM drivers WHERE driver_id LIKE 'DRV-KNL-%'")
        max_num = 0
        for row in rows:
            tail = row["driver_id"].replace("DRV-KNL-", "")
            if tail.isdigit():
                max_num = max(max_num, int(tail))
        new_id = f"DRV-KNL-{max_num + 1:02d}"
        d_status = "Active" if status in ("Active", "In Transit") else "Inactive"
        self.db.execute(
            """
            INSERT INTO drivers (driver_id, name, phone, license_number, warehouse_id, status, is_available)
            VALUES (?, ?, ?, '', ?, ?, ?)
            """,
            (new_id, driver_name, driver_contact, warehouse_id, d_status, 1 if d_status == "Active" else 0),
        )
        return new_id, driver_name, driver_contact

    def create_vehicle(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate and add a new vehicle."""
        merged_in = dict(payload)
        if merged_in.get("driver_id") and not merged_in.get("driver_name"):
            drv = self.db.fetch_one("SELECT * FROM drivers WHERE driver_id = ?", (merged_in["driver_id"],))
            if drv:
                merged_in["driver_name"] = drv["name"]
                merged_in["driver_contact"] = drv["phone"]

        ok, errors, cleaned = validate_vehicle_payload(merged_in)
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

        resolved_did, resolved_name, resolved_phone = self._ensure_driver_record(
            cleaned.get("driver_id"),
            cleaned["driver_name"],
            cleaned["driver_contact"],
            cleaned["warehouse_id"],
            cleaned["status"],
        )

        self.db.execute(
            """
            INSERT INTO vehicles (
                vehicle_id, registration_number, vehicle_type, max_capacity,
                current_load, driver_id, driver_name, driver_contact, warehouse_id,
                start_location_name, start_lat, start_lon, shift_start,
                shift_end, status, is_enabled
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cleaned["vehicle_id"],
                cleaned["registration_number"],
                cleaned["vehicle_type"],
                cleaned["max_capacity"],
                cleaned["current_load"],
                resolved_did,
                resolved_name,
                resolved_phone,
                cleaned["warehouse_id"],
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
        if payload.get("driver_id") and "driver_name" not in payload:
            drv = self.db.fetch_one("SELECT * FROM drivers WHERE driver_id = ?", (payload["driver_id"],))
            if drv:
                merged["driver_name"] = drv["name"]
                merged["driver_contact"] = drv["phone"]

        ok, errors, cleaned = validate_vehicle_payload(merged)
        if not ok:
            raise ValueError("; ".join(errors))

        dup_reg = self.db.fetch_one(
            "SELECT vehicle_id FROM vehicles WHERE registration_number = ? AND vehicle_id != ?",
            (cleaned["registration_number"], vehicle_id),
        )
        if dup_reg is not None:
            raise ValueError(
                f"Registration number '{cleaned['registration_number']}' is already assigned to {dup_reg['vehicle_id']}."
            )

        resolved_did, resolved_name, resolved_phone = self._ensure_driver_record(
            cleaned.get("driver_id"),
            cleaned["driver_name"],
            cleaned["driver_contact"],
            cleaned["warehouse_id"],
            cleaned["status"],
        )

        self.db.execute(
            """
            UPDATE vehicles SET
                registration_number = ?,
                vehicle_type = ?,
                max_capacity = ?,
                current_load = ?,
                driver_id = ?,
                driver_name = ?,
                driver_contact = ?,
                warehouse_id = ?,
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
                resolved_did,
                resolved_name,
                resolved_phone,
                cleaned["warehouse_id"],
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
        """
        Remove a vehicle only if it is not referenced by historical route assignments.
        Otherwise instruct administrator to disable the vehicle instead.
        """
        ref = self.db.fetch_one(
            "SELECT COUNT(*) AS cnt FROM route_assignments WHERE vehicle_id = ?",
            (vehicle_id,),
        )
        if ref and ref["cnt"] > 0:
            raise ValueError(
                f"Cannot delete '{vehicle_id}' because it appears in {ref['cnt']} historical route assignment(s). "
                "Use 'Disable' instead to preserve optimisation history."
            )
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
