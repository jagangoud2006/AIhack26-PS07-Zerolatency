# RouteOpt AI — AI-Powered Smart Last-Mile Delivery Optimisation Platform

**Internal AI Hackathon 2026 | Problem Statement PS-07 | Theme 2 – Retail & Supply Chain**

RouteOpt AI is a CPU-friendly, open-source last-mile delivery management and route optimisation platform built for multi-vehicle logistics operations in **Kurnool, Andhra Pradesh, India**. It solves the **Capacitated Vehicle Routing Problem with Time Windows (CVRPTW)** over a **real OpenStreetMap road network** using **Google OR-Tools**, compares performance against an independent **Nearest-Neighbour baseline**, handles **dynamic urgent order insertion**, and generates **driver manifests (PDF/CSV)** and **operational analytics**.

---

## Problem Statement (PS-07)

Last-mile delivery fleets face rising fuel costs, missed customer time windows, uneven vehicle loading, and mid-shift urgent orders. Static straight-line distance planning ignores one-way streets, actual road connectivity, and delivery windows.

RouteOpt AI addresses these challenges by optimising multiple heterogeneous vehicles across:
- **Vehicle capacity constraints** (kg weight limits across 2-wheeler EVs, 3-wheelers, mini vans, and light trucks)
- **Customer delivery time windows** (`earliest_time` to `latest_time`) and stop service durations
- **Real OpenStreetMap road-network distances** (OSMnx + NetworkX Dijkstra shortest paths)
- **Vehicle shift boundaries & return-to-depot constraints**
- **Order priority weighting** (`Normal`, `High`, `Urgent`)
- **Dynamic urgent order re-optimisation** preserving already-completed deliveries

---

## System Architecture

![RouteOpt AI Architecture](docs/architecture.png)

### Technology Stack
| Layer | Technologies |
|---|---|
| **Frontend & Maps** | Streamlit, Folium, Streamlit-Folium, Plotly, Custom SaaS CSS |
| **Optimisation Engine** | Google OR-Tools (`RoutingModel`, `PATH_CHEAPEST_ARC`, `GUIDED_LOCAL_SEARCH`), Nearest-Neighbour Baseline |
| **Road Network** | OpenStreetMap, OSMnx 2.2, NetworkX 3.7, GeoPandas, Shapely |
| **Persistence** | SQLite (`database/routeopt.db`) with parameterized queries |
| **Reports & Testing** | ReportLab (PDF), Pandas (CSV), Pytest |

---

## Key Features

1. **Overview Control Tower**: 8 KPI cards, baseline vs optimised distance trends, status distribution, vehicle utilisation, and run summaries.
2. **Order Management**: Add/edit/delete orders, search & filter, CSV import with row-level validation error reporting, CSV export, and customer map view.
3. **Fleet Management**: Manage heterogeneous vehicles, driver contacts, shift windows, capacity utilisation progress bars, and enable/disable controls.
4. **OpenStreetMap Road-Network Integration**: Cached Kurnool drive graph (`8,873` nodes, `24,955` edges), coordinate snapping, NetworkX shortest-path road polylines, unreachable node detection, and labeled Haversine offline fallback.
5. **OR-Tools CVRPTW + Baseline Comparison**: Side-by-side comparison against a constrained Nearest-Neighbour baseline over identical road matrices, with accurate solver status reporting (`OPTIMAL` vs `FEASIBLE` vs `INFEASIBLE`).
6. **Urgent Order Re-Optimisation**: Inserts urgent deliveries mid-route while locking already-delivered stops, recalculating affected vehicles, and displaying before/after distance & sequence diffs.
7. **Live Route Tracking (Simulated)**: Clearly labeled simulated telemetry view with clock scrubbing, stop-level status updates, and road map visualisation.
8. **Driver Manifests & Analytics**: One-click ReportLab PDF and Pandas CSV driver manifests per vehicle plus exportable analytics reports.

---

## Installation & Execution

### Prerequisites
- Python 3.11–3.13 (tested on **Python 3.13.5** on Windows CPU)

### Setup
```bash
git clone <your-repo-url>
cd zerolatency
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux/macOS:
# source .venv/bin/activate

pip install -r requirements.txt
```

### Run the Application
```bash
streamlit run app.py
```
Open `http://localhost:8501` in your browser.

### Run Automated Tests
```bash
pytest -v
```

---

## Verified Performance & Baseline Comparison

Measured on Windows CPU over the cached Kurnool OpenStreetMap road network (`28 km/h` assumed speed, `10s` OR-Tools time limit):

| Stops | Matrix Build (Uncached) | Baseline Distance | OR-Tools Optimised | Distance Saved | Solver Time | On-Time % |
|---:|---:|---:|---:|---:|---:|---:|
| 10 | 1.64 s | 29.06 km | 25.04 km | 13.82% | 10.02 s | 100.0% |
| 20 | 0.92 s | 43.26 km | 34.06 km | 21.26% | 10.00 s | 100.0% |
| 50 | 2.59 s | 111.73 km | 81.22 km | 27.31% | 10.01 s | 100.0% |
| **100** | **5.75 s** | **217.28 km** | **121.57 km** | **44.05%** | **10.01 s** | **100.0%** |

Full benchmark and pytest details are documented in [docs/test_report.md](docs/test_report.md).

---

## Dataset Source & Licence

- **Road Network Data**: © OpenStreetMap contributors, licensed under the **Open Database Licence (ODbL)**, retrieved via `OSMnx`.
- **Delivery Orders & Fleet Records**: Synthetic demonstration dataset (`data/orders.csv`) built around realistic Kurnool localities (Rajvihar, Bellary Chowrasta, C-Camp, Kallur, Budhawarpet, Nandyal Checkpost, Joharapuram, etc.). All simulated telemetry and demo data are explicitly labeled in the UI.

---

## Hackathon Demo Walkthrough

1. Start on **Overview** to inspect the seeded 100-stop Kurnool dispatch metrics and KPIs.
2. Open **Order Management** to filter orders, inspect the customer map, or import a sample CSV.
3. Open **Route Optimisation**, select `Benchmark Subset: 100 Stops` (or `All Active Orders`), and click **Optimise Routes** to view color-coded road-following Folium routes and the **44.05%** distance savings vs Nearest-Neighbour.
4. Open **Live Route Tracking** to scrub the simulated dispatch clock and inspect progress.
5. Open **Urgent Orders**, simulate completed stops, insert an urgent hospital/clinic order, and review the before-and-after route diff.
6. Open **Analytics & Reports** to export per-vehicle **Driver Manifest PDFs/CSVs** and the summary **Analytics PDF**.

---

## Team Details

- **Track**: Internal AI Hackathon 2026 — PS-07 (Theme 2: Retail & Supply Chain)
- **Team / Repository**: `zerolatency` / RouteOpt AI

