# RouteOpt AI — Hackathon Demo Script (2.5–3 Minutes)

> **Recording Status Note:** Screen video capture is not recorded automatically inside this headless CLI environment. Use this shot-by-shot script with OBS Studio, Windows Game Bar (`Win + Alt + R`), or Loom while running `streamlit run app.py` at `http://localhost:8501`.

---

## Pre-Demo Checklist
1. Activate venv & start app outside sandbox:
   ```powershell
   .\.venv\Scripts\python.exe -m streamlit run app.py
   ```
2. Open `http://localhost:8501` at `1440×900` (or `1920×1080`) browser window.
3. Confirm sidebar Z-logo, **RouteOpt AI** brand header, and `OSM Cache Active (8,873 nodes)` badge are visible.

---

## Shot-by-Shot Demo Plan (165 Seconds Total)

| Time | Scene / Page | Action on Screen | Talking Point |
|---|---|---|---|
| **0:00 – 0:15** | **1. Overview Dashboard** (`Overview`) | Show KPI strip, Z-logo sidebar, and **Distance Comparison: Baseline vs OR-Tools (km)** chart (`Run 1..Run N`). Hover over `Run 1` bar to show the rich tooltip (full Run ID, baseline/optimised km, saved km, `%`, stops, time). | *"RouteOpt AI solves real-road CVRPTW for Kurnool last-mile fleets. Notice our sequential Run labels with full diagnostics on hover."* |
| **0:15 – 0:30** | **2. Warehouses & Fleet** (`Fleet Management`) | Click **Fleet Management**. Briefly show **View Vehicles & Capacity** bars, **Manage Drivers** (`Active` / `On Active Route` / `Available`), and **Manage Warehouses** (`WH-KNL-01` default + ability to add/switch hubs). | *"Dispatchers manage heterogeneous vehicles (120–500 kg), live driver availability, and multi-warehouse depots from SQLite."* |
| **0:30 – 0:45** | **3. Delivery Orders** (`Order Management`) | Click **Order Management**. Filter by `Urgent` / `Pending`, show 12-hour AM/PM windows, and switch briefly to **Customer Map** tab showing Kurnool stops & legend. | *"Orders support CSV import, row-level validation without losing valid inputs, 12-hour time windows, and priority tiers."* |
| **0:45 – 1:15** | **4. Route Optimisation** (`Route Optimisation`) | Click **Route Optimisation**. Step 1: confirm `WH-KNL-01` depot. Step 2: select `Demo Subset: 100 Stops`. Step 3: confirm active eligible vehicles & drivers. Click **Optimise Routes**. | *"Both Nearest-Neighbour Baseline and Google OR-Tools run on the exact same OpenStreetMap Dijkstra road distance matrix."* |
| **1:15 – 1:35** | **5. Comparison & Road Map** (`Route Optimisation`) | Inspect road-following Folium route polylines and legend. Open **Step 7 · Compare Baseline vs Optimised** tab and **Step 8 · Export Driver Manifests**, downloading one PDF & CSV. | *"Across 100 Kurnool stops on CPU, OR-Tools solves in ~10 seconds (15.7 s uncached / 10.2 s cached), saving 41.62% distance and exporting printable PDF/CSV driver manifests."* |
| **1:35 – 2:10** | **6. Live Route Tracking** (`Live Route Tracking`) | Click **Live Route Tracking**. Point out the explicit **SIMULATED LIVE DATA** notice. Scrub slider from `8:00 AM` (`480`) -> `1:30 PM` (`810`) -> `7:00 PM` (`1140`), click **Sync Stop Statuses to Clock**, and show KPI reconciliation (`Completed`, `In Transit`, `Pending`, `Delayed`), remaining route distance, and driver metrics. | *"Our simulated dispatch clock tracks sequential arrival, waiting, service completion, and driver metrics without erasing persisted history."* |
| **2:10 – 2:40** | **7. Urgent Order Re-Optimisation** (`Urgent Orders`) | Click **Urgent Orders**. Select preset `Kurnool Government Hospital (Medical Emergency)`, click **Insert Urgent Order & Recalculate**, and inspect **Before vs After** distance diff and route sequence update while completed stops stay locked. | *"When an urgent medical delivery arrives mid-shift, RouteOpt AI locks completed and committed stops, evaluates vehicle positions, and inserts the urgent order atomically."* |
| **2:40 – 2:55** | **8. Analytics & Wrap-Up** (`Analytics & Reports`) | Open **Analytics & Reports** to show fleet utilisation, status distribution, and one-click **Export Report (PDF)**. | *"RouteOpt AI delivers reproducible CPU-only savings, constraint guarantees, and dispatch-ready manifests for PS-07."* |

