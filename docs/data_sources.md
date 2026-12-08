# RouteOpt AI — Data Sources, Attribution & Dataset Disclosures

## 1. OpenStreetMap Road Network Data (Real Geographic Data)

- **Source:** [OpenStreetMap (OSM)](https://www.openstreetmap.org/) via Overpass API
- **Retrieval Method:** `osmnx.graph_from_point((15.8281, 78.0373), dist=8000, network_type="drive", simplify=True)` followed by `osmnx.truncate.largest_component(..., strongly=True)` in [src/road_network.py](../src/road_network.py)
- **Geographic Coverage:** Kurnool City, Andhra Pradesh, India (bounding focus `15.73`–`15.92` N, `77.95`–`78.15` E; `8,873` drivable road intersections / nodes and `24,955` directed road edges cached locally in `data/road_network/kurnool_drive.graphml` — `9,226,179` bytes, cached `2026-12-08 05:40:16 UTC`)
- **Licence:** **Open Data Commons Open Database License (ODbL)** (`https://opendatacommons.org/licenses/odbl/`)
- **Required Attribution:**
  > © OpenStreetMap contributors  
  > https://www.openstreetmap.org/copyright

### Related Map & API Usage Terms
- **OSM Standard / Leaflet Map Tiles (Folium):** Displayed interactively in Streamlit via `folium.Map(..., tiles="OpenStreetMap")` subject to the [OpenStreetMap Tile Usage Policy](https://operations.osmfoundation.org/policies/tiles/) and attribution `© OpenStreetMap contributors`.
- **Overpass API (via OSMnx):** Used only on manual cache refresh (`Settings -> Download / Refresh OSM Graph`), with local GraphML and HTTP caching enabled (`data/road_network/kurnool_drive.graphml`, `ox.settings.use_cache = True`) to avoid repeated external API calls.

---

## 2. Synthetic & Demonstration Operational Datasets

All operational logistics entities stored in `data/orders.csv` and `database/routeopt.db` are **synthetic demonstration datasets** generated for Hackathon Problem Statement **PS-07** and **must not be represented as real customer deliveries or real commercial telemetry**:

| Dataset / Table | Source & Generation | Disclosure |
|---|---|---|
| **Delivery Orders** (`orders`, `data/orders.csv`) | Generated deterministically by `generate_kurnool_orders(count=100, seed=2026)` in [src/data_loader.py](../src/data_loader.py) | Synthetic customer names, plot addresses, phone numbers (`+91-9440x-xxxxx`), package weights (`4.5–30.0 kg`), and staggered delivery time windows anchored around real Kurnool locality coordinates. |
| **Warehouses / Depots** (`warehouses`) | Default seeded hub `WH-KNL-01` (`DEFAULT_DEPOT` in [src/config.py](../src/config.py)) + user-created test depots | Simulated logistics hub coordinates in Kurnool. |
| **Fleet Vehicles** (`vehicles`) | Seeded 8-vehicle heterogeneous fleet (`DEFAULT_DEMO_VEHICLES` in [src/data_loader.py](../src/data_loader.py)) + user-created records | Synthetic registration numbers, driver contacts, capacities (`120–500 kg`), and shift windows. |
| **Drivers** (`drivers`) | Seeded `DRV-KNL-01`..`DRV-KNL-08` + user-created driver records | Synthetic driver names, contact numbers, and license identifiers. |
| **Live Route Telemetry** (`delivery_events`, tracking view) | Computed deterministically by `evaluate_run_tracking_state()` in [src/eta_calculator.py](../src/eta_calculator.py) | **Simulated dispatch progression** from cached road schedules and configured `28.0 km/h` average speed. No real GPS hardware or driver mobile app telemetry is connected. |

---

## 3. Privacy & Credentials Check

- No real personal customer PII, API keys, passwords, or private credentials are stored in the repository.
- `.env` files, local SQLite databases (`*.db`, `*.db-wal`, `*.db-shm`), and generated runtime outputs are excluded via `.gitignore` and `.dockerignore`.
