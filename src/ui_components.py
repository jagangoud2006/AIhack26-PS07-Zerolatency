"""Shared Streamlit UI rendering helpers adhering strictly to the RouteOpt AI design system."""

from __future__ import annotations

import html
from typing import Any

import streamlit as st

from src.config import PALETTE, VEHICLE_COLORS
from src.time_utils import parts_12h_to_24h, split_24h_to_12h_parts


def render_page_header(breadcrumb: str, title: str, subtitle: str) -> None:
    """Render a clean Linear/Stripe-inspired workspace header."""
    st.markdown(
        f"""
        <div class="page-header">
            <div>
                <div class="page-breadcrumb">{html.escape(breadcrumb)}</div>
                <h1 class="page-title">{html.escape(title)}</h1>
                <div class="page-subtitle">{html.escape(subtitle)}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(label: str, value: str, delta: str = "", variant: str = "default") -> None:
    """Render a crisp white metric card with solid border and semantic top rule."""
    cls = "ro-kpi-card"
    if variant in ("accent", "success", "warning"):
        cls += f" {variant}"
    delta_html = f'<div class="ro-kpi-delta">{html.escape(delta)}</div>' if delta else ""
    st.markdown(
        f"""
        <div class="{cls}">
            <div class="ro-kpi-label">{html.escape(label)}</div>
            <div class="ro-kpi-value">{html.escape(value)}</div>
            {delta_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_simulation_banner(text: str) -> None:
    """Render an explicit operational simulation / demo data disclosure banner."""
    st.markdown(
        f'<div class="ro-sim-banner">{html.escape(text)}</div>',
        unsafe_allow_html=True,
    )


def status_badge_html(status: str) -> str:
    """Return an HTML status pill for order or vehicle status."""
    s = str(status)
    if s in ("Delivered", "Active", "OPTIMAL"):
        cls = "ro-badge-success"
    elif s in ("Assigned", "In Transit") or "FEASIBLE" in s:
        cls = "ro-badge-teal"
    elif s in ("Pending", "Maintenance", "High"):
        cls = "ro-badge-warning"
    elif s in ("Failed", "Urgent", "INFEASIBLE", "Disabled"):
        cls = "ro-badge-danger"
    else:
        cls = "ro-badge-neutral"
    return f'<span class="ro-badge {cls}">{html.escape(s)}</span>'


def render_field_error(field_errors: dict[str, str], field_key: str) -> None:
    """Display a concise field-level validation error right under the invalid input."""
    msg = field_errors.get(field_key)
    if msg:
        st.markdown(
            f'<div style="color:{PALETTE["danger"]};font-size:0.78rem;font-weight:600;margin:-0.35rem 0 0.5rem 0;">'
            f'&#9888; {html.escape(msg)}</div>',
            unsafe_allow_html=True,
        )


def render_12h_time_input(label: str, default_24h: str, key_prefix: str) -> str:
    """
    Render a user-friendly 12-hour AM/PM selector (Hour, Minute, AM/PM) and return
    the canonical 24-hour 'HH:MM' string for backend storage and OR-Tools.
    Preserves user values in st.session_state across validation errors.
    """
    h12_def, min_def, period_def = split_24h_to_12h_parts(default_24h)
    hours_opts = [12, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]
    mins_opts = list(range(60))
    period_opts = ["AM", "PM"]

    h_key = f"{key_prefix}_h12"
    m_key = f"{key_prefix}_min"
    p_key = f"{key_prefix}_ampm"

    if h_key not in st.session_state:
        st.session_state[h_key] = h12_def
    if m_key not in st.session_state:
        st.session_state[m_key] = min_def
    if p_key not in st.session_state:
        st.session_state[p_key] = period_def

    st.markdown(
        f'<div style="font-size:0.84rem;font-weight:500;color:{PALETTE["text_main"]};margin-bottom:0.2rem;">'
        f'{html.escape(label)}</div>',
        unsafe_allow_html=True,
    )
    c_h, c_m, c_p = st.columns([1.0, 1.0, 1.0])
    with c_h:
        chosen_h = st.selectbox(
            f"{label} Hour",
            options=hours_opts,
            format_func=lambda v: f"{v:02d}",
            key=h_key,
            label_visibility="collapsed",
        )
    with c_m:
        chosen_m = st.selectbox(
            f"{label} Minute",
            options=mins_opts,
            format_func=lambda v: f"{v:02d}",
            key=m_key,
            label_visibility="collapsed",
        )
    with c_p:
        chosen_p = st.selectbox(
            f"{label} AM/PM",
            options=period_opts,
            key=p_key,
            label_visibility="collapsed",
        )
    return parts_12h_to_24h(int(chosen_h), int(chosen_m), str(chosen_p))


def render_map_legend(
    items: list[dict[str, str]],
    routes: list[dict[str, Any]] | None = None,
    selected_vehicle_id: str = "All",
    title: str = "Map Legend",
) -> None:
    """
    Render a clean, non-overlapping legend below a Folium map whose swatches
    match the exact marker and route colours drawn on the map.
    Each item dict has: {'color': hex_or_css, 'shape': 'circle'|'line'|'dashed'|'ring', 'label': str}
    """
    chips: list[str] = []
    for item in items:
        shape = item.get("shape", "circle")
        color = item.get("color", PALETTE["brand_primary"])
        lbl = html.escape(item["label"])
        if shape == "line":
            swatch = f'<span style="display:inline-block;width:18px;height:4px;background:{color};border-radius:2px;vertical-align:middle;"></span>'
        elif shape == "dashed":
            swatch = f'<span style="display:inline-block;width:18px;height:0;border-top:3px dashed {color};vertical-align:middle;"></span>'
        elif shape == "ring":
            swatch = f'<span style="display:inline-block;width:12px;height:12px;border-radius:50%;background:#FFFFFF;border:3px solid {color};vertical-align:middle;"></span>'
        else:
            swatch = f'<span style="display:inline-block;width:11px;height:11px;border-radius:50%;background:{color};vertical-align:middle;"></span>'
        chips.append(
            f'<span style="display:inline-flex;align-items:center;gap:6px;margin-right:14px;margin-bottom:4px;font-size:0.79rem;color:{PALETTE["text_main"]};">'
            f'{swatch}<span>{lbl}</span></span>'
        )

    route_chips: list[str] = []
    if routes:
        for r_idx, r in enumerate(routes):
            vid = r["vehicle_id"]
            if selected_vehicle_id != "All" and vid != selected_vehicle_id:
                continue
            r_color = VEHICLE_COLORS[r_idx % len(VEHICLE_COLORS)]
            driver = html.escape(r["driver_name"].split()[0])
            stops = int(r["stop_count"])
            route_chips.append(
                f'<span style="display:inline-flex;align-items:center;gap:6px;margin-right:14px;margin-bottom:4px;font-size:0.79rem;color:{PALETTE["text_main"]};">'
                f'<span style="display:inline-block;width:18px;height:4px;background:{r_color};border-radius:2px;vertical-align:middle;"></span>'
                f'<span><b>{html.escape(vid)}</b> ({driver}, {stops} stops)</span></span>'
            )

    routes_block = ""
    if route_chips:
        routes_block = (
            f'<div style="margin-top:6px;padding-top:6px;border-top:1px solid {PALETTE["border"]};'
            f'display:flex;flex-wrap:wrap;align-items:center;">'
            f'<span style="font-size:0.75rem;font-weight:700;color:{PALETTE["text_secondary"]};margin-right:10px;">VEHICLE ROUTES:</span>'
            f'{"".join(route_chips)}</div>'
        )

    st.markdown(
        f"""
        <div style="background:{PALETTE['card_bg']};border:1px solid {PALETTE['border']};border-radius:6px;
                    padding:0.65rem 0.9rem;margin-top:0.5rem;margin-bottom:0.65rem;">
            <div style="display:flex;flex-wrap:wrap;align-items:center;">
                <span style="font-size:0.75rem;font-weight:700;text-transform:uppercase;letter-spacing:0.05em;
                             color:{PALETTE['text_secondary']};margin-right:12px;">{html.escape(title)}:</span>
                {"".join(chips)}
            </div>
            {routes_block}
        </div>
        """,
        unsafe_allow_html=True,
    )
