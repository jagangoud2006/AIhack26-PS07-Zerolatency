# Third-Party Software & Asset Notices

RouteOpt AI itself is licensed under the **MIT License** (see [LICENSE](LICENSE)).  
This document lists third-party Python packages, geospatial/map data, and UI assets used by RouteOpt AI, based on inspected package metadata from the project virtual environment.

---

## 1. Python Dependencies (`requirements.txt`)

| Package | Installed Version | Declared Licence (from package metadata) | Purpose in RouteOpt AI |
|---|---:|---|---|
| **streamlit** | `1.68.0` | `Apache-2.0` | Web dashboard framework & UI controls |
| **streamlit-folium** | `0.28.1` | Frontend JS notices carry `MIT` *(no top-level package `License` metadata field declared)* | Embedding Folium maps in Streamlit |
| **folium** | `1.0.0` | `MIT` | Interactive Leaflet/OpenStreetMap route visualisation |
| **plotly** | `7.2.0` | `MIT` | Interactive KPI & distance/time comparison charts |
| **ortools** | `9.15.6755` | `Apache 2.0` | Google OR-Tools CVRPTW routing solver |
| **osmnx** | `2.2.0` | `MIT` | OpenStreetMap drivable road-graph retrieval & node snapping |
| **networkx** | `3.7` | `BSD-3-Clause` | Dijkstra shortest paths & road geometry traversal |
| **geopandas** | `1.2.1` | `BSD-3-Clause` | Geospatial table operations (OSMnx dependency) |
| **shapely** | `2.2.0` | `BSD-3-Clause` | Road segment LineString geometry handling |
| **pandas** | `3.1.2` | `BSD-3-Clause` | Tabular data manipulation & CSV generation |
| **numpy** | `2.5.5` | `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0` | Numerical arrays (used by Pandas/SciPy/OSMnx) |
| **scipy** | `1.18.1` | `BSD-3-Clause` *(binary distribution includes bundled OpenBLAS `BSD-3-Clause` / LAPACK `BSD-3-Clause-Open-MPI` notices)* | Spatial indexing / scientific primitives |
| **scikit-learn** | `1.9.1` | `BSD-3-Clause` | Nearest-neighbour spatial lookup utilities (OSMnx dependency) |
| **reportlab** | `5.1.3` | `BSD` (`BSD license`) | Driver manifest & analytics PDF generation |
| **pillow** | `13.0.0` | `MIT-CMU` | Image processing & PDF logo embedding |
| **requests** | `2.34.2` | `Apache-2.0` | HTTP client support |
| **pytest** | `9.2.0` | `MIT` | Automated unit, integration & UI test suite |

---

## 2. Map Data, Fonts & Visual Assets

| Resource | Source | Licence / Terms | Attribution / Notes |
|---|---|---|---|
| **OpenStreetMap Road Network & Map Tiles** | OpenStreetMap / Overpass / OSM Tile Servers | **ODbL** (`opendatacommons.org/licenses/odbl/`) | © OpenStreetMap contributors (`https://www.openstreetmap.org/copyright`) |
| **Google Fonts (`Inter`, `Manrope`)** | Loaded via `@import` in [assets/styles.css](assets/styles.css) | **SIL Open Font License 1.1 (OFL-1.1)** | Typography styling for dashboard UI |
| **FontAwesome Icons (Leaflet Markers)** | Bundled via Folium `folium.Icon(..., prefix="fa")` | **Font Awesome Free License** (MIT / SIL OFL / CC BY 4.0) | Warehouse & simulated truck map markers |
| **RouteOpt AI Z-Delivery Logo (`assets/logo.png`)** | Project-supplied Z-delivery network artwork | Project MIT License | Prepared transparent PNG for sidebar & PDF manifests |
| **Architecture Diagram (`docs/architecture.png`)** | Project-authored architecture diagram | Project MIT License | Embedded in `README.md` & presentation |

