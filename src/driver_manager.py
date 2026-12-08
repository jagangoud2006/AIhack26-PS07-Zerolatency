"""Driver CRUD, validation, live eligibility filtering, and route assignment management."""

from __future__ import annotations

import json
from typing import Any

from database.db import DatabaseManager
from src.config import DEFAULT_DEPOT

DRIVER_STATUSES = ["Active", "On Leave", "Inactive"]


def validate_driver_fields(payload: dict[str, Any]) -> tuple[bool, dict[str, str], dict[str, Any]]:
    """Validate driver payload and return (ok, field_errors, cleaned_payload)."""
    field_errors: dict[str, str] = {}
    cleaned: dict[str, Any] = {}

    driver_id = str(payload.get("driver_id", "")).strip().upper()
    if not driver_id:
        field_errors["driver_id"] = "Driver ID is required."
    elif " " in driver_id:
        field_errors["driver_id"] = "Driver ID cannot contain spaces."
    cleaned["driver_id"] = driver_id

    name = str(payload.get("name", "")).strip()
    if not name:
        field_errors["name"] = "Driver full name is required."
    cleaned["name"] = name

    phone = str(payload.get("phone", "")).strip()
    if not phone:
        field_errors["phone"] = "Driver phone number is required."
    cleaned["phone"] = phone

    cleaned["license_number"] = str(payload.get("license_number", "") or "").strip().upper()
    cleaned["warehouse_id"] = str(payload.get("warehouse_id") or DEFAULT_DEPOT["id"]).strip()

    status = str(payload.get("status", "Active")).strip()
    if status not in DRIVER_STATUSES:
        field_errors["status"] = f"Status must be one of {DRIVER_STATUSES}."
    cleaned["status"] = status
    cleaned["is_available"] = 1 if (status == "Active" and bool(payload.get("is_available", True))) else 0

    return (len(field_errors) == 0), field_errors, cleaned


class DriverManager:
    """Service layer for driver management, live availability, and route assignments."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def list_drivers(self, active_only: bool = False) -> list[dict[str, Any]]:
        """Fetch drivers directly from SQLite (never cached or hardcoded)."""
        query = "SELECT * FROM drivers"
        if active_only:
            query += " WHERE status = 'Active' AND is_available = 1"
        query += " ORDER BY driver_id ASC"
        return self.db.fetch_all(query)

    def get_driver(self, driver_id: str) -> dict[str, Any] | None:
        """Fetch a single driver by ID."""
        return self.db.fetch_one("SELECT * FROM drivers WHERE driver_id = ?", (driver_id,))

    def next_driver_id(self, prefix: str = "DRV-KNL") -> str:
        """Generate next sequential Driver ID."""
        rows = self.db.fetch_all("SELECT driver_id FROM drivers WHERE driver_id LIKE ?", (f"{prefix}-%",))
        max_num = 0
        for row in rows:
            tail = row["driver_id"].replace(f"{prefix}-", "")
            if tail.isdigit():
                max_num = max(max_num, int(tail))
        return f"{prefix}-{max_num + 1:02d}"

    def create_driver(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate and insert a new driver into SQLite."""
        ok, field_errors, cleaned = validate_driver_fields(payload)
        if not ok:
            raise ValueError("; ".join(field_errors.values()))
        if self.get_driver(cleaned["driver_id"]) is not None:
            raise ValueError(f"Driver ID '{cleaned['driver_id']}' already exists.")

        self.db.execute(
            """
            INSERT INTO drivers (driver_id, name, phone, license_number, warehouse_id, status, is_available)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cleaned["driver_id"],
                cleaned["name"],
                cleaned["phone"],
                cleaned["license_number"],
                cleaned["warehouse_id"],
                cleaned["status"],
                cleaned["is_available"],
            ),
        )
        return self.get_driver(cleaned["driver_id"])  # type: ignore[return-value]

    def update_driver(self, driver_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate and update an existing driver and keep linked vehicles in sync."""
        existing = self.get_driver(driver_id)
        if existing is None:
            raise ValueError(f"Driver '{driver_id}' not found.")
        merged = {**existing, **payload, "driver_id": driver_id}
        ok, field_errors, cleaned = validate_driver_fields(merged)
        if not ok:
            raise ValueError("; ".join(field_errors.values()))

        with self.db.connection() as conn:
            conn.execute(
                """
                UPDATE drivers
                SET name = ?, phone = ?, license_number = ?, warehouse_id = ?, status = ?, is_available = ?
                WHERE driver_id = ?
                """,
                (
                    cleaned["name"],
                    cleaned["phone"],
                    cleaned["license_number"],
                    cleaned["warehouse_id"],
                    cleaned["status"],
                    cleaned["is_available"],
                    driver_id,
                ),
            )
            conn.execute(
                "UPDATE vehicles SET driver_name = ?, driver_contact = ? WHERE driver_id = ?",
                (cleaned["name"], cleaned["phone"], driver_id),
            )
        return self.get_driver(driver_id)  # type: ignore[return-value]

    def toggle_driver_availability(self, driver_id: str, available: bool) -> dict[str, Any]:
        """Enable or disable a driver's operational availability."""
        return self.update_driver(
            driver_id,
            {"status": "Active" if available else "Inactive", "is_available": 1 if available else 0},
        )

    def delete_driver(self, driver_id: str) -> bool:
        """Delete a driver only if not referenced by historical route assignments or active vehicles."""
        ref_ra = self.db.fetch_one(
            "SELECT COUNT(*) AS cnt FROM route_assignments WHERE driver_id = ?",
            (driver_id,),
        )
        if ref_ra and ref_ra["cnt"] > 0:
            raise ValueError(
                f"Cannot delete '{driver_id}' because {ref_ra['cnt']} historical route assignment(s) reference this driver. "
                "Set status to 'Inactive' instead."
            )
        ref_veh = self.db.fetch_one(
            "SELECT vehicle_id FROM vehicles WHERE driver_id = ?",
            (driver_id,),
        )
        if ref_veh:
            raise ValueError(
                f"Cannot delete '{driver_id}' because they are currently linked to vehicle {ref_veh['vehicle_id']}."
            )
        return self.db.execute("DELETE FROM drivers WHERE driver_id = ?", (driver_id,)) > 0

    def get_active_busy_assignments(self, run_id: str | None = None) -> dict[str, set[str]]:
        """
        Return sets of driver_ids and vehicle_ids currently committed to active
        (non-completed) stops on the latest optimisation run (or specified run).
        """
        target_run_id = run_id
        if target_run_id is None:
            latest = self.db.fetch_one(
                "SELECT run_id FROM optimisation_runs ORDER BY created_at DESC, rowid DESC LIMIT 1"
            )
            if not latest:
                return {"busy_driver_ids": set(), "busy_vehicle_ids": set()}
            target_run_id = latest["run_id"]

        rows = self.db.fetch_all(
            """
            SELECT DISTINCT ra.vehicle_id, COALESCE(ra.driver_id, v.driver_id) AS resolved_driver_id
            FROM route_assignments ra
            LEFT JOIN vehicles v ON v.vehicle_id = ra.vehicle_id
            WHERE ra.run_id = ? AND ra.delivery_status IN ('Pending', 'Assigned', 'In Transit')
            """,
            (target_run_id,),
        )
        busy_vehicles = {r["vehicle_id"] for r in rows if r.get("vehicle_id")}
        busy_drivers = {r["resolved_driver_id"] for r in rows if r.get("resolved_driver_id")}
        return {"busy_driver_ids": busy_drivers, "busy_vehicle_ids": busy_vehicles}

    def get_eligible_drivers(
        self,
        warehouse_id: str | None = None,
        exclude_busy: bool = True,
        run_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Fetch eligible drivers directly from SQLite:
        - Active & available
        - Belonging to selected warehouse (when warehouse_id is provided)
        - Not already assigned to another active route (when exclude_busy=True)
        """
        drivers = self.list_drivers(active_only=True)
        busy = self.get_active_busy_assignments(run_id=run_id) if exclude_busy else {"busy_driver_ids": set()}
        eligible: list[dict[str, Any]] = []
        for d in drivers:
            if warehouse_id and d.get("warehouse_id") and d["warehouse_id"] != warehouse_id:
                continue
            if exclude_busy and d["driver_id"] in busy["busy_driver_ids"]:
                continue
            eligible.append(d)
        return eligible

    def get_eligible_vehicles(
        self,
        warehouse_id: str | None = None,
        exclude_busy: bool = True,
        min_capacity: float = 0.0,
        run_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Fetch eligible vehicles directly from SQLite:
        - Enabled & Active
        - Belonging to selected warehouse (when warehouse_id is provided)
        - Sufficient max_capacity >= min_capacity
        - Not already assigned to another active route (when exclude_busy=True)
        """
        vehicles = self.db.fetch_all(
            "SELECT * FROM vehicles WHERE is_enabled = 1 AND status = 'Active' ORDER BY vehicle_id ASC"
        )
        busy = self.get_active_busy_assignments(run_id=run_id) if exclude_busy else {"busy_vehicle_ids": set()}
        eligible: list[dict[str, Any]] = []
        for v in vehicles:
            if warehouse_id and v.get("warehouse_id") and v["warehouse_id"] != warehouse_id:
                continue
            if float(v["max_capacity"]) + 1e-6 < min_capacity:
                continue
            if exclude_busy and v["vehicle_id"] in busy["busy_vehicle_ids"]:
                continue
            eligible.append(v)
        return eligible

    def assign_driver_and_vehicle_to_route(
        self,
        run_id: str,
        current_vehicle_id: str,
        new_driver_id: str,
        new_vehicle_id: str,
    ) -> dict[str, Any]:
        """
        Assign an eligible driver and eligible vehicle to an existing route in `run_id`,
        preventing duplicate active route assignments and validating capacity.
        """
        driver = self.get_driver(new_driver_id)
        if not driver or driver["status"] != "Active" or driver["is_available"] != 1:
            raise ValueError(f"Driver '{new_driver_id}' is not active/available.")

        vehicle = self.db.fetch_one("SELECT * FROM vehicles WHERE vehicle_id = ?", (new_vehicle_id,))
        if not vehicle or vehicle["is_enabled"] != 1 or vehicle["status"] not in ("Active", "In Transit"):
            raise ValueError(f"Vehicle '{new_vehicle_id}' is disabled or unavailable.")

        run_row = self.db.fetch_one("SELECT * FROM optimisation_runs WHERE run_id = ?", (run_id,))
        if not run_row:
            raise ValueError(f"Optimisation run '{run_id}' not found.")

        run_data = json.loads(run_row["result_json"])
        target_route = next((r for r in run_data.get("routes", []) if r["vehicle_id"] == current_vehicle_id), None)
        if not target_route:
            raise ValueError(f"Route for '{current_vehicle_id}' not found in run '{run_id}'.")

        route_load = float(target_route["total_load"])
        if route_load > float(vehicle["max_capacity"]) + 1e-6:
            raise ValueError(
                f"Vehicle '{new_vehicle_id}' capacity ({vehicle['max_capacity']:.0f} kg) is insufficient for route load ({route_load:.1f} kg)."
            )

        if driver.get("warehouse_id") and vehicle.get("warehouse_id") and driver["warehouse_id"] != vehicle["warehouse_id"]:
            raise ValueError(
                f"Warehouse mismatch: driver '{new_driver_id}' ({driver['warehouse_id']}) and "
                f"vehicle '{new_vehicle_id}' ({vehicle['warehouse_id']}) belong to different warehouses."
            )

        # Prevent duplicate assignment on other active routes in the same run
        other_active = self.db.fetch_all(
            """
            SELECT DISTINCT ra.vehicle_id, COALESCE(ra.driver_id, v.driver_id) AS resolved_driver_id
            FROM route_assignments ra
            LEFT JOIN vehicles v ON v.vehicle_id = ra.vehicle_id
            WHERE ra.run_id = ? AND ra.vehicle_id != ? AND ra.delivery_status IN ('Pending', 'Assigned', 'In Transit')
            """,
            (run_id, current_vehicle_id),
        )
        other_busy_drivers = {r["resolved_driver_id"] for r in other_active if r.get("resolved_driver_id")}
        other_busy_vehicles = {r["vehicle_id"] for r in other_active if r.get("vehicle_id")}

        if new_driver_id in other_busy_drivers:
            raise ValueError(f"Driver '{new_driver_id}' is already assigned to another active route.")
        if new_vehicle_id in other_busy_vehicles:
            raise ValueError(f"Vehicle '{new_vehicle_id}' is already assigned to another active route.")

        with self.db.connection() as conn:
            # Update target route metadata inside result_json
            target_route["vehicle_id"] = new_vehicle_id
            target_route["registration_number"] = vehicle["registration_number"]
            target_route["vehicle_type"] = vehicle["vehicle_type"]
            target_route["driver_id"] = driver["driver_id"]
            target_route["driver_name"] = driver["name"]
            target_route["driver_contact"] = driver["phone"]
            target_route["max_capacity"] = float(vehicle["max_capacity"])
            target_route["capacity_utilisation_pct"] = round(
                (route_load / float(vehicle["max_capacity"])) * 100.0, 1
            )

            conn.execute(
                "UPDATE route_assignments SET vehicle_id = ?, driver_id = ? WHERE run_id = ? AND vehicle_id = ?",
                (new_vehicle_id, new_driver_id, run_id, current_vehicle_id),
            )
            conn.execute(
                "UPDATE vehicles SET driver_id = ?, driver_name = ?, driver_contact = ? WHERE vehicle_id = ?",
                (driver["driver_id"], driver["name"], driver["phone"], new_vehicle_id),
            )
            if current_vehicle_id != new_vehicle_id:
                conn.execute("UPDATE vehicles SET current_load = 0 WHERE vehicle_id = ?", (current_vehicle_id,))
            conn.execute(
                "UPDATE vehicles SET current_load = ? WHERE vehicle_id = ?",
                (round(route_load, 2), new_vehicle_id),
            )
            conn.execute(
                "UPDATE optimisation_runs SET result_json = ? WHERE run_id = ?",
                (json.dumps(run_data), run_id),
            )

        return target_route

    def release_route_assignments(self, run_id: str, vehicle_id: str, mark_completed: bool = False) -> int:
        """
        Complete or unassign a route's active stops so its driver and vehicle become
        immediately available again for new route assignments.
        """
        new_stop_status = "Delivered" if mark_completed else "Pending"
        run_row = self.db.fetch_one("SELECT result_json FROM optimisation_runs WHERE run_id = ?", (run_id,))
        affected_orders = self.db.fetch_all(
            "SELECT order_id FROM route_assignments WHERE run_id = ? AND vehicle_id = ?",
            (run_id, vehicle_id),
        )
        order_ids = [r["order_id"] for r in affected_orders]

        with self.db.connection() as conn:
            if mark_completed:
                conn.execute(
                    """
                    UPDATE route_assignments
                    SET delivery_status = 'Delivered', completed_at = CURRENT_TIMESTAMP
                    WHERE run_id = ? AND vehicle_id = ?
                    """,
                    (run_id, vehicle_id),
                )
            else:
                conn.execute(
                    "DELETE FROM route_assignments WHERE run_id = ? AND vehicle_id = ?",
                    (run_id, vehicle_id),
                )

            if order_ids:
                conn.executemany(
                    "UPDATE orders SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE order_id = ?",
                    [(new_stop_status, oid) for oid in order_ids],
                )
            conn.execute("UPDATE vehicles SET current_load = 0 WHERE vehicle_id = ?", (vehicle_id,))

            if run_row:
                data = json.loads(run_row["result_json"])
                for r in data.get("routes", []):
                    if r["vehicle_id"] == vehicle_id:
                        for s in r.get("stops", []):
                            s["delivery_status"] = new_stop_status
                if not mark_completed:
                    data["routes"] = [r for r in data.get("routes", []) if r["vehicle_id"] != vehicle_id]
                    data["vehicles_used"] = len(data["routes"])
                    data["assigned_orders"] = sum(r["stop_count"] for r in data["routes"])
                    data["unassigned_orders"] = list(dict.fromkeys(data.get("unassigned_orders", []) + order_ids))
                    data["unassigned_count"] = len(data["unassigned_orders"])
                conn.execute(
                    "UPDATE optimisation_runs SET result_json = ? WHERE run_id = ?",
                    (json.dumps(data), run_id),
                )

        return len(order_ids)

