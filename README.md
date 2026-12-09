# RouteOpt AI — AI-Powered Smart Last-Mile Delivery Optimisation Platform

**Internal AI Hackathon 2026 | Problem Statement PS-07 | Theme 2 – Retail & Supply Chain**

RouteOpt AI is a CPU-friendly, open-source last-mile delivery management and route optimisation platform built for multi-vehicle logistics operations in **Kurnool, Andhra Pradesh, India**. It solves the **Capacitated Vehicle Routing Problem with Time Windows (CVRPTW)** over a **real OpenStreetMap road network** using **Google OR-Tools**, compares performance against a constrained **Nearest-Neighbour baseline**, handles **dynamic urgent order insertion**, simulates **chronological route tracking**, and generates **driver manifests (PDF/CSV)** and **operational analytics**.

---

## 1. Problem Statement (PS-07)

Last-mile delivery fleets face rising fuel costs, missed customer delivery windows, uneven vehicle loading, and mid-shift urgent orders. Straight-line (Euclidean/Haversine) approximations ignore one-way streets, actual road topology, and disconnected paths.

RouteOpt AI optimises heterogeneous fleets across:
- **Vehicle capacity constraints** (`120–500 kg` across 2-wheelers, 3-wheelers, mini vans, and light trucks)
- **Customer delivery time windows** (`earliest_time` to `latest_time` in 12-hour AM/PM UI & minutes-from-midnight backend) and service durations
- **Real OpenStreetMap road-network distances** (OSMnx + NetworkX Dijkstra shortest paths + origin/destination snap access offsets)
- **Vehicle shift boundaries & return-to-depot constraints**
- **Order priority weighting** (`Normal`, `High`, `Urgent`) and **multi-warehouse depots**
- **Dynamic urgent order re-optimisation** locking already-delivered and committed in-transit stops

---

## 2. Key Features

1. **Overview Control Tower**: 8 KPI cards, `Run 1..Run N` Baseline vs OR-Tools chart with rich hover diagnostics, status distribution, vehicle capacity utilisation, and fleet summary.
2. **Order Management**: Add/edit/delete orders with field-level validation (preserving valid inputs on errors), 12-hour AM/PM selectors, CSV import/export, and interactive customer map.
3. **Fleet, Driver & Warehouse Management**: Manage vehicles, active drivers with route conflict prevention, and multiple warehouses/depots (`WH-KNL-01`, custom hubs).
4. **OpenStreetMap Road-Network Integration**: Cached Kurnool drive graph (`8,873` nodes, `24,955` edges), coordinate snapping (`5,000 m` threshold), NetworkX road polylines, unreachable node detection, and labeled Haversine offline fallback.
5. **OR-Tools CVRPTW + Fair Baseline Comparison**: Apples-to-apples comparison over identical road matrices, with accurate solver status (`OPTIMAL` / `FEASIBLE` / `INFEASIBLE`) and feasibility verification.
6. **Urgent Order Re-Optimisation**: Inserts urgent deliveries mid-shift while locking completed & committed stops, recalculating ETAs atomically in SQLite with rollback on infeasibility.
7. **Live Route Tracking (Simulated)**: Clearly labeled simulated dispatch clock (`8:00 AM`–`7:00 PM`), sequential arrival/waiting/service completion progression, driver metrics, post-7 PM scheduling reasons, idempotent `delivery_events`, and monotonic DB sync.
8. **Driver Manifests & Analytics**: One-click ReportLab PDF and Pandas CSV driver manifests plus exportable analytics PDFs and run history CSVs.

---

## 3. System Architecture & Technology Stack

![RouteOpt AI Architecture](docs/architecture.png)

> *UI visual asset note:* Interactive UI views run in Streamlit at `http://localhost:8501` (with sidebar Z-delivery logo `assets/logo.png`). See [docs/demo_script.md](docs/demo_script.md) for walkthrough scenes; live browser screenshot captures are pending local Chrome DevTools connection.

| Layer | Technologies |
|---|---|
| **Frontend & Maps** | Streamlit `1.68`, Folium `1.0`, Streamlit-Folium `0.28`, Plotly `7.2`, Custom CSS |
| **Optimisation Engine** | Google OR-Tools `9.15.6755` (`RoutingModel`, `PATH_CHEAPEST_ARC`, `GUIDED_LOCAL_SEARCH`), Constrained Nearest-Neighbour Baseline |
| **Road Network** | OpenStreetMap (`ODbL`), OSMnx `2.2.0`, NetworkX `3.7`, GeoPandas `1.2.1`, Shapely `2.2.0` |
| **Persistence & Export** | SQLite WAL (`database/routeopt.db`), ReportLab `5.1.3` (PDF), Pandas `3.1.2` (CSV), Pytest `9.2.0` |

### Algorithms Overview
1. **Road Distance Matrix ([src/distance_matrix.py](src/distance_matrix.py))**: Snaps coordinates via `osmnx.nearest_nodes`, computes `nx.single_source_dijkstra_path_length` per unique road node, and adds straight-line node-snap access offsets (`origin_snap_m + road_m + dest_snap_m`) while avoiding shared-node double-counting.
2. **Nearest-Neighbour Baseline ([src/baseline.py](src/baseline.py))**: Greedy nearest-feasible stop builder enforcing identical capacities, time windows, shifts, and reachability.
3. **OR-Tools CVRPTW ([src/optimizer.py](src/optimizer.py))**: Uses `0.1 kg` capacity scaling, `0.1 min` time scaling, CP domain pruning for unreachable arcs, priority-weighted disjunction penalties (`Urgent: 5x`, `High: 2x`, `Normal: 1x`), `GUIDED_LOCAL_SEARCH`, and independent post-solve `verify_solution_feasibility()`.

---

## 4. Verified Performance & Baseline Comparison

Measured on Windows CPU (`AMD64`, 16 cores) over the cached Kurnool OpenStreetMap road network (`8,873` nodes, `24,955` edges, `28 km/h`, `10 s` OR-Tools time limit, `v2` snap-offset road methodology; full JSON saved in [docs/benchmark_results.json](docs/benchmark_results.json)):

| Stops | Matrix Build (Uncached) | Baseline Distance (Assigned) | OR-Tools Distance (Assigned) | Improvement (%) | Solver Time | Total Time (Uncached) | On-Time % |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 0.71 s | 30.75 km (10/10) | 26.63 km (10/10) | 13.41% | 10.05 s | 10.76 s | 100.0% |
| 20 | 1.25 s | 47.67 km (20/20) | 38.47 km (20/20) | 19.29% | 10.00 s | 11.25 s | 100.0% |
| 50 | 2.90 s | 121.50 km (50/50) | 90.65 km (50/50) | 25.39% | 10.00 s | 12.93 s | 100.0% |
| **100** | **5.60 s** | **235.43 km (98/100)** | **137.45 km (100/100)** | **41.62%** | **10.01 s** | **15.70 s** | **100.0%** |
| **98 (Same Set)** | — | **235.43 km (98/98)** | **133.01 km (98/98)** | **43.50%** | **10.01 s** | *Fair Identical Set* | **100.0%** |

Full benchmark methodology, historical run reconciliation (`44.05%` in legacy pre-`v2` DB run `RUN-20261208-111116-2BCA` vs `41.62%`/`43.50%`), urgent-order benchmarks, and export metrics are documented in [docs/test_report.md](docs/test_report.md).

---

## 5. Installation & Execution

### Local Python Setup
- **Prerequisites:** Python 3.11–3.13 (tested on **Python 3.13.5** on Windows CPU and **Python 3.11** in Linux CI/Docker).

```bash
git clone https://github.com/jagangoud2006/AIhack26-PS07-Zerolatency.git
cd AIhack26-PS07-Zerolatency

python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux/macOS:
# source .venv/bin/activate

pip install -r requirements.txt
streamlit run app.py
```
Open `http://localhost:8501` in your browser.

### Automated Tests & Benchmark Runner
```bash
pytest -v
python scripts/run_benchmarks.py
```

---

## 6. Docker Deployment

RouteOpt AI includes production-ready Docker and Docker Compose configuration (`Dockerfile`, `.dockerignore`, `docker-compose.yml`, `.env.example`, and `.streamlit/config.toml`).

### Prerequisites
- Docker Engine 24+ (or Docker Desktop on Windows/macOS) with Docker Compose v2 (`docker compose`)

### Quick Start with Docker Compose
1. Optionally create a local environment file from the template:
   ```bash
   cp .env.example .env
   ```
2. Build and start the container:
   ```bash
   docker compose up --build -d
   ```
3. Open `http://localhost:8501` (or `http://localhost:<ROUTEOPT_PORT>` if customized).

### Direct Docker CLI
```bash
docker build -t routeopt-ai:latest .
docker run -d --name routeopt-ai -p 8501:8501 \
  -v routeopt_db:/app/storage/db \
  -v routeopt_road_cache:/app/storage/road_network \
  -v routeopt_outputs:/app/outputs \
  routeopt-ai:latest
```

### Persistent Volumes & Operations
| Volume | Container Path | Purpose |
|---|---|---|
| `routeopt_db` | `/app/storage/db` | SQLite database (`routeopt.db`, WAL files) |
| `routeopt_road_cache` | `/app/storage/road_network` | Cached GraphML road network (`kurnool_drive.graphml`) and OSMnx HTTP cache |
| `routeopt_outputs` | `/app/outputs` | Generated PDF/CSV manifests and reports |

- **Logs / Health:** `docker compose logs -f` · `docker compose ps` (checks `/_stcore/health`)
- **Stop preserving data:** `docker compose down` (avoid `-v` unless resetting volumes)

---

## 6B. Streamlit Community Cloud Deployment

RouteOpt AI can be deployed directly from GitHub to **Streamlit Community Cloud** without modifying Docker settings:

- **Repository:** `jagangoud2006/AIhack26-PS07-Zerolatency`
- **Branch:** `main`
- **Main file path:** `app.py`
- **Python version (Advanced settings):** `3.11`
- **Secrets:** None required by default (`Secrets` may remain empty).

### Important Storage & Performance Notes for Cloud Hosting
- **Ephemeral SQLite Storage:** Streamlit Community Cloud does not guarantee persistent local filesystem storage across container restarts, sleeps, or redeployments. When `database/routeopt.db` does not exist on startup, `DatabaseManager` and `seed_database_if_empty()` automatically create all tables, `WH-KNL-01`, 8 demo vehicles/drivers, and 100 Kurnool orders (`data/orders.csv`). Any new orders, edits, or runs created in the cloud UI may reset after reboot/redeploy. For permanent multi-user cloud persistence, a hosted database (e.g., PostgreSQL / Supabase) would be required.
- **Bundled Road Graph:** `data/road_network/kurnool_drive.graphml` (`8.8 MB`, `8,873` nodes, `24,955` edges) is committed in Git and cached in-process (`@lru_cache`), avoiding Overpass downloads at startup (~`133 MB` active / `~237 MB` peak Python memory during a 100-stop solve). Distance-matrix JSON caches automatically fall back to system temp space if the repo mount is read-only.

---

## 7. Data Sources, Attribution & Licences

- **Code Licence:** MIT License ([LICENSE](LICENSE))
- **Road Network Data:** © OpenStreetMap contributors (`https://www.openstreetmap.org/copyright`), licensed under the **Open Database Licence (ODbL)**, retrieved via `OSMnx`.
- **Synthetic Operational Data:** Orders (`data/orders.csv`), warehouses, fleet vehicles, and drivers are synthetic demonstration records centered on Kurnool localities.
- Full disclosures and package licence notices: [docs/data_sources.md](docs/data_sources.md) · [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)

---

## 8. Hackathon Deliverables & Walkthrough

- **5-Slide Presentation (PDF):** [docs/RouteOpt_AI_Hackathon_Presentation.pdf](docs/RouteOpt_AI_Hackathon_Presentation.pdf) (editable generator: [scripts/generate_presentation.py](scripts/generate_presentation.py))
- **2.5–3 Minute Demo Script:** [docs/demo_script.md](docs/demo_script.md)
- **Test & Benchmark Report:** [docs/test_report.md](docs/test_report.md) · [docs/benchmark_results.json](docs/benchmark_results.json)

---

## 9. Team Information

- **Hackathon Track:** Internal AI Hackathon 2026 — PS-07 (Theme 2: Retail & Supply Chain)
- **Team / Repository:** `zerolatency` — `https://github.com/jagangoud2006/AIhack26-PS07-Zerolatency`
- **Team Members:** `[Team Member 1 – Role / Email]`, `[Team Member 2 – Role / Email]`, `[Team Member 3 – Role / Email]` *(replace placeholders before final submission)*

---

## 10. Limitations & Future Enhancements

- **Current Limitations:** Synthetic order/fleet records; simulated route tracking without hardware GPS; no user login/RBAC; Kurnool single-city default configuration; uncached 500–1,000 stop Dijkstra matrices take `~77–127 s`.
- **Planned Production Enhancements:** Role-based authentication & audit logs; REST/MQTT live mobile GPS telemetry; multi-city graph & delivery zone registry; asynchronous task workers (`Celery`/`RQ`) + PostgreSQL/PostGIS; live traffic speed feeds.
