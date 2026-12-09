"""RouteOpt AI — Main Streamlit Application Entry Point."""

from __future__ import annotations

import base64
from pathlib import Path

import streamlit as st

from database.db import get_db
from pages import analytics, fleet, optimisation, orders, overview, settings, tracking, urgent_orders
from src.config import ASSETS_DIR, DATABASE_PATH
from src.data_loader import seed_database_if_empty
from src.road_network import get_road_network


@st.cache_data(show_spinner=False)
def _load_static_text(file_path_str: str) -> str:
    """Cache static stylesheet text across Streamlit reruns."""
    return Path(file_path_str).read_text(encoding="utf-8")


@st.cache_data(show_spinner=False)
def _load_logo_b64(file_path_str: str) -> str:
    """Cache base64-encoded sidebar logo across Streamlit reruns."""
    return base64.b64encode(Path(file_path_str).read_bytes()).decode("ascii")


@st.cache_resource(show_spinner=False)
def _bootstrap_database(db_path_str: str) -> bool:
    """Initialize SQLite schema and seed demo records once per DB path per server process."""
    boot_db = get_db(db_path_str, auto_init=True)
    seed_database_if_empty(boot_db, order_count=100)
    return True


st.set_page_config(
    page_title="RouteOpt AI | Last-Mile Delivery Optimisation",
    page_icon=str(ASSETS_DIR / "logo.png") if (ASSETS_DIR / "logo.png").exists() else None,
    layout="wide",
    initial_sidebar_state="expanded",
)

# Load custom SaaS CSS (cached across reruns)
css_path = ASSETS_DIR / "styles.css"
if css_path.exists():
    st.markdown(f"<style>{_load_static_text(str(css_path))}</style>", unsafe_allow_html=True)

# Initialize SQLite database & seed deterministic Kurnool demo dataset if missing/empty
db_path_str = str(DATABASE_PATH)
if not DATABASE_PATH.exists():
    _bootstrap_database.clear()
_bootstrap_database(db_path_str)
db = get_db(db_path_str, auto_init=False)

PAGES = {
    "Overview": overview.render,
    "Order Management": orders.render,
    "Route Optimisation": optimisation.render,
    "Live Route Tracking": tracking.render,
    "Fleet Management": fleet.render,
    "Urgent Orders": urgent_orders.render,
    "Analytics & Reports": analytics.render,
    "Settings": settings.render,
}

if "active_page" not in st.session_state:
    st.session_state["active_page"] = "Overview"

with st.sidebar:
    logo_file = ASSETS_DIR / "logo.png"
    logo_html = ""
    if logo_file.exists():
        logo_b64 = _load_logo_b64(str(logo_file))
        logo_html = (
            '<div style="width:46px;height:46px;border-radius:10px;background:#FFFFFF;'
            'padding:3px;flex-shrink:0;display:flex;align-items:center;justify-content:center;'
            'box-shadow:0 1px 4px rgba(0,0,0,0.28);">'
            f'<img src="data:image/png;base64,{logo_b64}" alt="RouteOpt AI Logo" '
            'style="width:100%;height:100%;object-fit:contain;display:block;" />'
            "</div>"
        )
    st.markdown(
        f"""
        <div class="sb-brand" style="border-bottom:none;padding:0;margin:0;display:flex;align-items:center;gap:11px;">
            {logo_html}
            <div>
                <div style="font-family:Manrope,sans-serif;font-weight:800;font-size:1.08rem;color:#FFFFFF;line-height:1.15;">
                    RouteOpt AI
                </div>
                <div style="font-size:0.72rem;color:#9FB3C0;margin-top:2px;">
                    Last-Mile Dispatch · Kurnool
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown("<hr style='border-color:rgba(255,255,255,0.1);margin:0.5rem 0 0.7rem 0;'>", unsafe_allow_html=True)
    st.markdown('<div class="sb-section-label">Operations</div>', unsafe_allow_html=True)
    for nav_name in ["Overview", "Order Management", "Route Optimisation", "Live Route Tracking"]:
        btn_type = "primary" if st.session_state["active_page"] == nav_name else "secondary"
        if st.button(nav_name, key=f"nav_{nav_name}", type=btn_type, use_container_width=True):
            st.session_state["active_page"] = nav_name
            st.rerun()

    st.markdown('<div class="sb-section-label">Fleet & Dynamic</div>', unsafe_allow_html=True)
    for nav_name in ["Fleet Management", "Urgent Orders"]:
        btn_type = "primary" if st.session_state["active_page"] == nav_name else "secondary"
        if st.button(nav_name, key=f"nav_{nav_name}", type=btn_type, use_container_width=True):
            st.session_state["active_page"] = nav_name
            st.rerun()

    st.markdown('<div class="sb-section-label">Intelligence & System</div>', unsafe_allow_html=True)
    for nav_name in ["Analytics & Reports", "Settings"]:
        btn_type = "primary" if st.session_state["active_page"] == nav_name else "secondary"
        if st.button(nav_name, key=f"nav_{nav_name}", type=btn_type, use_container_width=True):
            st.session_state["active_page"] = nav_name
            st.rerun()

    cfg = db.get_config()
    _, road_meta = get_road_network(filename=cfg.get("osm_cache_filename", "kurnool_drive.graphml"))
    road_status = (
        f"OSM Cache Active ({road_meta['nodes']:,} nodes)"
        if road_meta["available"]
        else "Haversine Fallback (No Cache)"
    )
    dot_color = "#24845D" if road_meta["available"] else "#D99A35"

    st.markdown(
        f"""
        <div class="sb-status-box">
            <div style="font-size:0.7rem;text-transform:uppercase;letter-spacing:0.06em;color:#8BA0AE;margin-bottom:0.35rem;">
                System Status
            </div>
            <div style="display:flex;align-items:center;gap:6px;margin-bottom:0.25rem;color:#E2E8F0;">
                <span style="width:8px;height:8px;border-radius:50%;background:{dot_color};display:inline-block;"></span>
                <span>{road_status}</span>
            </div>
            <div style="color:#9FB3C0;font-size:0.74rem;">
                OR-Tools CVRPTW · SQLite Ready
            </div>
        </div>
        <div class="sb-status-box" style="margin-top:0.55rem;">
            <div style="font-weight:600;color:#FFFFFF;font-size:0.82rem;">Kurnool Dispatch Ops</div>
            <div style="color:#9FB3C0;font-size:0.73rem;">PS-07 Hackathon Console</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

active_renderer = PAGES.get(st.session_state["active_page"], overview.render)
active_renderer(db)

