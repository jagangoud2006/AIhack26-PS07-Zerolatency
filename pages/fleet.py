"""Fleet management module: vehicle CRUD, capacity utilisation bars, and enable/disable controls."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from database.db import DatabaseManager
from src.config import DEFAULT_DEPOT, VEHICLE_STATUSES, VEHICLE_TYPES
from src.fleet_manager import FleetManager
from src.ui_components import render_page_header


def render(db: DatabaseManager) -> None:
    render_page_header(
        "RouteOpt AI / Fleet Management",
        "Delivery Fleet & Capacity Controls",
        "Configure vehicle capacities, driver assignments, shift windows, and operational availability.",
    )

    fleet_mgr = FleetManager(db)
    vehicles = fleet_mgr.list_vehicles()

    total_cap = sum(float(v["max_capacity"]) for v in vehicles if v["is_enabled"] == 1)
    total_load = sum(float(v["current_load"]) for v in vehicles if v["is_enabled"] == 1)
    enabled_cnt = sum(1 for v in vehicles if v["is_enabled"] == 1)

    m1, m2, m3 = st.columns(3)
    m1.metric("Enabled Vehicles", f"{enabled_cnt} / {len(vehicles)}")
    m2.metric("Active Fleet Capacity", f"{total_cap:,.0f} kg")
    m3.metric("Current Assigned Load", f"{total_load:,.1f} kg")

    tab_fleet, tab_add, tab_edit = st.tabs(["Active Fleet & Utilisation", "Add Vehicle", "Edit / Remove Vehicle"])

    with tab_fleet:
        if not vehicles:
            st.info("No vehicles configured in fleet.")
        else:
            for v in vehicles:
                cap = float(v["max_capacity"])
                load = float(v["current_load"])
                util = min(1.0, load / cap) if cap > 0 else 0.0

                with st.container(border=True):
                    c1, c2, c3, c4 = st.columns([1.8, 1.5, 2.2, 1.0])
                    with c1:
                        st.markdown(f"**{v['vehicle_id']}** · `{v['registration_number']}`")
                        st.caption(f"{v['vehicle_type']} | Driver: {v['driver_name']} ({v['driver_contact']})")
                    with c2:
                        st.markdown(f"**Shift:** {v['shift_start']} – {v['shift_end']}")
                        st.caption(f"Status: {v['status']} | Depot: {v['start_location_name']}")
                    with c3:
                        st.markdown(f"**Load:** {load:.1f} / {cap:.0f} kg ({util * 100:.1f}%)")
                        st.progress(util)
                    with c4:
                        is_en = bool(v["is_enabled"])
                        btn_label = "Disable" if is_en else "Enable"
                        if st.button(btn_label, key=f"toggle_{v['vehicle_id']}", type="secondary", use_container_width=True):
                            fleet_mgr.toggle_vehicle(v["vehicle_id"], not is_en)
                            st.rerun()

            st.subheader("Fleet Registry Table")
            df = pd.DataFrame(vehicles)[
                [
                    "vehicle_id",
                    "registration_number",
                    "vehicle_type",
                    "max_capacity",
                    "current_load",
                    "driver_name",
                    "driver_contact",
                    "shift_start",
                    "shift_end",
                    "status",
                ]
            ]
            st.dataframe(df, use_container_width=True, hide_index=True)

    with tab_add:
        with st.form("add_vehicle_form", clear_on_submit=True):
            st.subheader("Register New Delivery Vehicle")
            c1, c2, c3 = st.columns(3)
            with c1:
                v_id = st.text_input("Vehicle ID", value=fleet_mgr.next_vehicle_id())
                v_reg = st.text_input("Registration Number", placeholder="AP-21-TC-9901")
                v_type = st.selectbox("Vehicle Type", VEHICLE_TYPES)
            with c2:
                v_cap = st.number_input("Max Capacity (kg)", min_value=10.0, value=250.0, step=10.0)
                d_name = st.text_input("Driver Name", placeholder="Kiran Kumar")
                d_phone = st.text_input("Driver Contact", placeholder="+91-98480-99001")
            with c3:
                s_start = st.text_input("Shift Start (HH:MM)", value="08:00")
                s_end = st.text_input("Shift End (HH:MM)", value="18:30")
                v_stat = st.selectbox("Operational Status", VEHICLE_STATUSES, index=0)

            if st.form_submit_button("Add Vehicle", type="primary"):
                try:
                    fleet_mgr.create_vehicle(
                        {
                            "vehicle_id": v_id,
                            "registration_number": v_reg,
                            "vehicle_type": v_type,
                            "max_capacity": v_cap,
                            "current_load": 0.0,
                            "driver_name": d_name,
                            "driver_contact": d_phone,
                            "start_location_name": DEFAULT_DEPOT["name"],
                            "start_lat": DEFAULT_DEPOT["latitude"],
                            "start_lon": DEFAULT_DEPOT["longitude"],
                            "shift_start": s_start,
                            "shift_end": s_end,
                            "status": v_stat,
                        }
                    )
                    st.success(f"Vehicle {v_id} added to fleet.")
                    st.rerun()
                except ValueError as exc:
                    st.error(f"Validation error: {exc}")

    with tab_edit:
        if not vehicles:
            st.info("No vehicles to edit.")
        else:
            v_map = {f"{v['vehicle_id']} ({v['registration_number']} — {v['driver_name']})": v for v in vehicles}
            chosen = st.selectbox("Select Vehicle", list(v_map.keys()))
            tv = v_map[chosen]

            with st.form("edit_vehicle_form"):
                ec1, ec2, ec3 = st.columns(3)
                with ec1:
                    e_reg = st.text_input("Registration Number", value=tv["registration_number"])
                    e_type = st.selectbox(
                        "Vehicle Type",
                        VEHICLE_TYPES,
                        index=VEHICLE_TYPES.index(tv["vehicle_type"]) if tv["vehicle_type"] in VEHICLE_TYPES else 0,
                    )
                    e_cap = st.number_input("Max Capacity (kg)", min_value=10.0, value=float(tv["max_capacity"]), step=10.0)
                with ec2:
                    e_drv = st.text_input("Driver Name", value=tv["driver_name"])
                    e_cnt = st.text_input("Driver Contact", value=tv["driver_contact"])
                    e_stat = st.selectbox("Operational Status", VEHICLE_STATUSES, index=VEHICLE_STATUSES.index(tv["status"]))
                with ec3:
                    e_ss = st.text_input("Shift Start (HH:MM)", value=tv["shift_start"])
                    e_se = st.text_input("Shift End (HH:MM)", value=tv["shift_end"])

                b1, b2 = st.columns(2)
                with b1:
                    save_v = st.form_submit_button("Update Vehicle", type="primary")
                with b2:
                    del_v = st.form_submit_button("Remove Vehicle", type="secondary")

                if save_v:
                    try:
                        fleet_mgr.update_vehicle(
                            tv["vehicle_id"],
                            {
                                "registration_number": e_reg,
                                "vehicle_type": e_type,
                                "max_capacity": e_cap,
                                "driver_name": e_drv,
                                "driver_contact": e_cnt,
                                "status": e_stat,
                                "shift_start": e_ss,
                                "shift_end": e_se,
                            },
                        )
                        st.success(f"Updated {tv['vehicle_id']}.")
                        st.rerun()
                    except ValueError as exc:
                        st.error(f"Validation error: {exc}")

                if del_v:
                    fleet_mgr.delete_vehicle(tv["vehicle_id"])
                    st.warning(f"Removed vehicle {tv['vehicle_id']}.")
                    st.rerun()

