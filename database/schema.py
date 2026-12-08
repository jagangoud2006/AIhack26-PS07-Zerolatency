"""SQLite schema definitions for RouteOpt AI."""

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS warehouses (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    address TEXT NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    is_default INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    customer_name TEXT NOT NULL,
    customer_address TEXT NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    demand REAL NOT NULL CHECK (demand >= 0),
    earliest_time TEXT NOT NULL,
    latest_time TEXT NOT NULL,
    service_duration_min INTEGER NOT NULL DEFAULT 5 CHECK (service_duration_min >= 0),
    priority TEXT NOT NULL DEFAULT 'Normal' CHECK (priority IN ('Normal', 'High', 'Urgent')),
    status TEXT NOT NULL DEFAULT 'Pending' CHECK (status IN ('Pending', 'Assigned', 'In Transit', 'Delivered', 'Failed')),
    customer_phone TEXT DEFAULT '',
    is_demo INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS drivers (
    driver_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    phone TEXT NOT NULL,
    license_number TEXT DEFAULT '',
    warehouse_id TEXT DEFAULT 'WH-KNL-01',
    status TEXT NOT NULL DEFAULT 'Active' CHECK (status IN ('Active', 'On Leave', 'Inactive')),
    is_available INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS vehicles (
    vehicle_id TEXT PRIMARY KEY,
    registration_number TEXT NOT NULL UNIQUE,
    vehicle_type TEXT NOT NULL,
    max_capacity REAL NOT NULL CHECK (max_capacity > 0),
    current_load REAL NOT NULL DEFAULT 0 CHECK (current_load >= 0),
    driver_id TEXT DEFAULT NULL,
    driver_name TEXT NOT NULL,
    driver_contact TEXT NOT NULL,
    start_location_name TEXT NOT NULL,
    start_lat REAL NOT NULL,
    start_lon REAL NOT NULL,
    warehouse_id TEXT DEFAULT 'WH-KNL-01',
    shift_start TEXT NOT NULL,
    shift_end TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Active' CHECK (status IN ('Active', 'In Transit', 'Maintenance', 'Disabled')),
    is_enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS optimisation_runs (
    run_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    warehouse_id TEXT NOT NULL,
    distance_mode TEXT NOT NULL,
    speed_kmh REAL NOT NULL,
    solver_limit_sec INTEGER NOT NULL,
    solver_status TEXT NOT NULL,
    total_orders INTEGER NOT NULL,
    assigned_orders INTEGER NOT NULL,
    unassigned_orders INTEGER NOT NULL,
    vehicles_used INTEGER NOT NULL,
    baseline_distance_km REAL NOT NULL,
    optimised_distance_km REAL NOT NULL,
    distance_saved_km REAL NOT NULL,
    distance_saved_pct REAL NOT NULL,
    baseline_on_time_pct REAL NOT NULL,
    optimised_on_time_pct REAL NOT NULL,
    baseline_exec_sec REAL NOT NULL,
    solver_exec_sec REAL NOT NULL,
    total_travel_time_min REAL NOT NULL,
    notes TEXT DEFAULT '',
    result_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS route_assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    vehicle_id TEXT NOT NULL,
    driver_id TEXT DEFAULT NULL,
    stop_sequence INTEGER NOT NULL,
    order_id TEXT NOT NULL,
    arrival_time TEXT NOT NULL,
    departure_time TEXT NOT NULL,
    leg_distance_km REAL NOT NULL,
    cumulative_distance_km REAL NOT NULL,
    leg_travel_min REAL NOT NULL,
    on_time INTEGER NOT NULL DEFAULT 1,
    delivery_status TEXT NOT NULL DEFAULT 'Pending',
    status_source TEXT NOT NULL DEFAULT 'clock_sync',
    completed_at TEXT DEFAULT NULL,
    FOREIGN KEY (run_id) REFERENCES optimisation_runs(run_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS delivery_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    order_id TEXT NOT NULL,
    vehicle_id TEXT NOT NULL,
    driver_id TEXT DEFAULT NULL,
    event_status TEXT NOT NULL CHECK (event_status IN ('Pending', 'Assigned', 'In Transit', 'Delivered', 'Failed')),
    sim_time_min INTEGER NOT NULL,
    event_source TEXT NOT NULL DEFAULT 'clock_sync',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(run_id, order_id, event_status, sim_time_min),
    FOREIGN KEY (run_id) REFERENCES optimisation_runs(run_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS urgent_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    order_id TEXT NOT NULL,
    previous_run_id TEXT,
    new_run_id TEXT NOT NULL,
    affected_vehicles TEXT NOT NULL,
    prev_distance_km REAL NOT NULL,
    new_distance_km REAL NOT NULL,
    delta_distance_km REAL NOT NULL,
    summary_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_config (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""

