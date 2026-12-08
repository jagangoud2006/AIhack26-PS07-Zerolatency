"""Fleet & Warehouse Management module with capacity explanation, 12h shifts, and preserved forms."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from database.db import DatabaseManager
from src.config import PALETTE, VEHICLE_STATUSES, VEHICLE_TYPES
from src.driver_manager import DRIVER_STATUSES, DriverManager, validate_driver_fields
from src.fleet_manager import (
    FleetManager,
    compute_fleet_capacity_summary,
    compute_vehicle_capacity_summary,
    validate_vehicle_fields,
)
from src.time_utils import format_time_12h, split_24h_to_12h_parts
from src.ui_components import (
    render_12h_time_input,
    render_field_error,
    render_kpi_card,
    render_page_header,
)
from src.warehouse_manager import WarehouseManager, validate_warehouse_fields


def _init_add_vehicle_state(fleet_mgr: FleetManager, force_reset: bool = False) -> None:
    defaults = {
        "add_veh_id": fleet_mgr.next_vehicle_id(),
        "add_veh_reg": "",
        "add_veh_type": "Mini Van",
        "add_veh_custom_type": "",
        "add_veh_cap": 250.0,
        "add_veh_load": 0.0,
        "add_veh_drv": "",
        "add_veh_phone": "",
        "add_veh_stat": "Active",
    }
    if force_reset:
        for k, v in defaults.items():
            st.session_state[k] = v
        st.session_state["add_veh_ss_h12"] = 8
        st.session_state["add_veh_ss_min"] = 0
        st.session_state["add_veh_ss_ampm"] = "AM"
        st.session_state["add_veh_se_h12"] = 6
        st.session_state["add_veh_se_min"] = 30
        st.session_state["add_veh_se_ampm"] = "PM"
        st.session_state["add_veh_errors"] = {}
    else:
        for k, v in defaults.items():
            if k not in st.session_state:
                st.session_state[k] = v


def _init_add_warehouse_state(wh_mgr: WarehouseManager, force_reset: bool = False) -> None:
    defaults = {
        "add_wh_id": wh_mgr.next_warehouse_id(),
        "add_wh_name": "",
        "add_wh_addr": "",
        "add_wh_lat": 15.828100,
        "add_wh_lon": 78.037300,
        "add_wh_default": False,
    }
    if force_reset:
        for k, v in defaults.items():
            st.session_state[k] = v
        st.session_state["add_wh_errors"] = {}
    else:
        for k, v in defaults.items():
            if k not in st.session_state:
                st.session_state[k] = v


def _init_add_driver_state(drv_mgr: DriverManager, force_reset: bool = False) -> None:
    defaults = {
        "add_drv_id": drv_mgr.next_driver_id(),
        "add_drv_name": "",
        "add_drv_phone": "",
        "add_drv_license": "",
        "add_drv_stat": "Active",
        "add_drv_avail": True,
    }
    if force_reset:
        for k, v in defaults.items():
            st.session_state[k] = v
        st.session_state["add_drv_errors"] = {}
    else:
        for k, v in defaults.items():
            if k not in st.session_state:
                st.session_state[k] = v


def render(db: DatabaseManager) -> None:
    render_page_header(
        "RouteOpt AI / Fleet & Warehouses",
        "Fleet Vehicles, Drivers & Warehouses",
        "Manage delivery vehicles, drivers, capacity utilisation, shifts, and starting warehouses.",
    )

    fleet_mgr = FleetManager(db)
    drv_mgr = DriverManager(db)
    wh_mgr = WarehouseManager(db)

    vehicles = fleet_mgr.list_vehicles()
    drivers = drv_mgr.list_drivers()
    warehouses = wh_mgr.list_warehouses()
    fleet_cap = compute_fleet_capacity_summary(vehicles)

    # Apply any queued form resets BEFORE widgets are instantiated in this run
    if st.session_state.pop("add_veh_pending_reset", False):
        _init_add_vehicle_state(fleet_mgr, force_reset=True)
    if st.session_state.pop("add_wh_pending_reset", False):
        _init_add_warehouse_state(wh_mgr, force_reset=True)
    if st.session_state.pop("add_drv_pending_reset", False):
        _init_add_driver_state(drv_mgr, force_reset=True)

    _init_add_vehicle_state(fleet_mgr)
    _init_add_warehouse_state(wh_mgr)
    _init_add_driver_state(drv_mgr)

    # Active Fleet Capacity KPIs
    m1, m2, m3, m4 = st.columns(4)
    with m1:
        render_kpi_card(
            "Enabled Vehicles",
            f"{fleet_cap['enabled_count']} / {fleet_cap['total_count']}",
            "Available for route optimisation",
        )
    with m2:
        render_kpi_card(
            "Active Fleet Capacity",
            f"{fleet_cap['total_max_capacity_kg']:,.0f} kg",
            "Sum of enabled vehicle limits",
        )
    with m3:
        render_kpi_card(
            "Assigned Fleet Load",
            f"{fleet_cap['total_assigned_load_kg']:,.1f} kg",
            f"Remaining: {fleet_cap['total_remaining_capacity_kg']:,.1f} kg",
        )
    with m4:
        render_kpi_card(
            "Fleet Capacity Utilisation",
            f"{fleet_cap['fleet_utilisation_pct']:.1f}%",
            "Assigned Load ÷ Active Capacity",
            variant="accent",
        )

    st.markdown("<div style='height:0.6rem'></div>", unsafe_allow_html=True)

    tab_fleet, tab_add, tab_edit, tab_drv, tab_wh = st.tabs(
        ["View Vehicles & Capacity", "Add New Vehicle", "Edit / Remove Vehicle", "Manage Drivers", "Manage Warehouses"]
    )

    with tab_fleet:
        with st.expander("How Capacity Utilisation Is Calculated", expanded=False):
            st.markdown(
                """
                **Capacity utilisation** shows how much of a vehicle's maximum carrying capacity has been allocated to assigned deliveries:

                `Capacity Utilisation (%) = (Assigned Load ÷ Maximum Capacity) × 100`

                - **0% – 60%**: Low utilisation (plenty of spare room)
                - **60% – 85%**: Moderate utilisation (healthy balanced load)
                - **85% – 100%**: High utilisation (near full capacity)
                - **Above 100%**: Over capacity — invalid and blocked by the solver

                *Note: Fleet capacity utilisation is calculated strictly across enabled active vehicles, while individual vehicle utilisation is shown per vehicle below.*
                """
            )

        if not vehicles:
            st.info("No vehicles configured in fleet.")
        else:
            for v in vehicles:
                cap_info = compute_vehicle_capacity_summary(v)
                util_ratio = max(0.0, min(1.0, cap_info["utilisation_pct"] / 100.0))
                shift_disp = f"{format_time_12h(v['shift_start'])} – {format_time_12h(v['shift_end'])}"

                with st.container(border=True):
                    c1, c2, c3, c4 = st.columns([1.7, 1.5, 2.3, 0.9])
                    with c1:
                        st.markdown(f"**{v['vehicle_id']}** · `{v['registration_number']}`")
                        st.caption(f"{v['vehicle_type']} | Driver: {v['driver_name']} ({v['driver_contact']})")
                    with c2:
                        st.markdown(f"**Shift:** {shift_disp}")
                        st.caption(f"Status: **{v['status']}** | Warehouse: {v['start_location_name']}")
                    with c3:
                        st.markdown(
                            f"**Max:** {cap_info['max_capacity_kg']:.0f} kg · "
                            f"**Assigned:** {cap_info['assigned_load_kg']:.1f} kg · "
                            f"**Remaining:** {cap_info['remaining_capacity_kg']:.1f} kg"
                        )
                        st.progress(util_ratio)
                        st.caption(
                            f"Utilisation: **{cap_info['utilisation_pct']:.1f}%** ({cap_info['band_label']})"
                        )
                    with c4:
                        is_en = bool(v["is_enabled"])
                        btn_label = "Disable" if is_en else "Enable"
                        if st.button(btn_label, key=f"toggle_{v['vehicle_id']}", type="secondary", use_container_width=True):
                            fleet_mgr.toggle_vehicle(v["vehicle_id"], not is_en)
                            st.rerun()

            with st.expander("View Vehicle Details & Fleet Registry Table", expanded=False):
                df = pd.DataFrame(vehicles)
                df["shift_window"] = df.apply(
                    lambda r: f"{format_time_12h(r['shift_start'])} – {format_time_12h(r['shift_end'])}", axis=1
                )
                df["remaining_kg"] = (df["max_capacity"] - df["current_load"]).round(1)
                df["utilisation_pct"] = ((df["current_load"] / df["max_capacity"]) * 100.0).round(1)
                view_df = df[
                    [
                        "vehicle_id",
                        "registration_number",
                        "vehicle_type",
                        "max_capacity",
                        "current_load",
                        "remaining_kg",
                        "utilisation_pct",
                        "driver_name",
                        "driver_contact",
                        "start_location_name",
                        "shift_window",
                        "status",
                    ]
                ].rename(
                    columns={
                        "vehicle_id": "Vehicle ID",
                        "registration_number": "Reg. No.",
                        "vehicle_type": "Type",
                        "max_capacity": "Max (kg)",
                        "current_load": "Assigned (kg)",
                        "remaining_kg": "Remaining (kg)",
                        "utilisation_pct": "Util %",
                        "driver_name": "Driver",
                        "driver_contact": "Contact",
                        "start_location_name": "Warehouse",
                        "shift_window": "Shift Window",
                        "status": "Status",
                    }
                )
                st.dataframe(view_df, use_container_width=True, hide_index=True)

    with tab_add:
        st.subheader("Register New Delivery Vehicle")
        st.caption("All valid entries are preserved if any field fails validation.")
        v_errs: dict[str, str] = st.session_state.get("add_veh_errors", {})
        if v_errs:
            st.error("Please fix the highlighted vehicle field(s). Valid inputs were preserved.")

        wh_options = {f"{w['id']} — {w['name']}": w for w in warehouses}
        wh_labels = list(wh_options.keys())

        c1, c2, c3 = st.columns(3)
        drv_options = {"-- Enter / Create New Driver --": None}
        for d in drivers:
            drv_options[f"{d['driver_id']} · {d['name']} ({d['status']})"] = d

        with c1:
            v_id = st.text_input("Vehicle ID", key="add_veh_id")
            render_field_error(v_errs, "vehicle_id")
            v_reg = st.text_input("Registration Number", placeholder="AP-21-TC-9901", key="add_veh_reg")
            render_field_error(v_errs, "registration_number")
            v_type_sel = st.selectbox("Vehicle Type", VEHICLE_TYPES, key="add_veh_type")
            if v_type_sel == "Other":
                v_type_final = st.text_input("Custom Vehicle Type", placeholder="e.g., Refrigerated Van", key="add_veh_custom_type")
            else:
                v_type_final = v_type_sel
            render_field_error(v_errs, "vehicle_type")
        with c2:
            v_cap = st.number_input("Maximum Capacity (kg)", step=10.0, key="add_veh_cap")
            render_field_error(v_errs, "max_capacity")
            v_load = st.number_input("Current Assigned Load (kg)", step=5.0, key="add_veh_load")
            render_field_error(v_errs, "current_load")
            sel_drv_lbl = st.selectbox("Link Existing Driver (Optional)", list(drv_options.keys()), key="add_veh_drv_sel")
            linked_drv = drv_options[sel_drv_lbl]
        with c3:
            if linked_drv is None:
                d_name = st.text_input("Driver Name", placeholder="Kiran Kumar", key="add_veh_drv")
                render_field_error(v_errs, "driver_name")
                d_phone = st.text_input("Driver Contact", placeholder="+91-98480-99001", key="add_veh_phone")
                render_field_error(v_errs, "driver_contact")
            else:
                d_name = linked_drv["name"]
                d_phone = linked_drv["phone"]
                st.text_input("Driver Name", value=d_name, disabled=True)
                st.text_input("Driver Contact", value=d_phone, disabled=True)
            wh_sel_lbl = st.selectbox("Assigned Warehouse", wh_labels, key="add_veh_wh")
            chosen_wh = wh_options[wh_sel_lbl]
            render_field_error(v_errs, "warehouse_id")
            v_stat = st.selectbox("Operational Status", VEHICLE_STATUSES, key="add_veh_stat")

        sc1, sc2 = st.columns(2)
        with sc1:
            s_start_24h = render_12h_time_input("Shift Start Time", "08:00", "add_veh_ss")
            render_field_error(v_errs, "shift_start")
        with sc2:
            s_end_24h = render_12h_time_input("Shift End Time", "18:30", "add_veh_se")
            render_field_error(v_errs, "shift_end")

        b_add_v, b_res_v = st.columns([1.2, 0.8])
        with b_add_v:
            clicked_add_v = st.button("Add Vehicle", type="primary", use_container_width=True)
        with b_res_v:
            clicked_res_v = st.button("Reset Vehicle Form", type="secondary", use_container_width=True)

        if clicked_res_v:
            st.session_state["add_veh_pending_reset"] = True
            st.rerun()

        if clicked_add_v:
            v_payload = {
                "vehicle_id": v_id,
                "registration_number": v_reg,
                "vehicle_type": v_type_final,
                "max_capacity": v_cap,
                "current_load": v_load,
                "driver_id": linked_drv["driver_id"] if linked_drv else None,
                "driver_name": d_name,
                "driver_contact": d_phone,
                "warehouse_id": chosen_wh["id"],
                "start_location_name": chosen_wh["name"],
                "start_lat": chosen_wh["latitude"],
                "start_lon": chosen_wh["longitude"],
                "shift_start": s_start_24h,
                "shift_end": s_end_24h,
                "status": v_stat,
            }
            ok, f_errs, _ = validate_vehicle_fields(v_payload)
            if ok and fleet_mgr.get_vehicle(v_id.strip()) is not None:
                ok = False
                f_errs["vehicle_id"] = f"Vehicle ID '{v_id.strip()}' already exists."
            if ok:
                dup_reg = db.fetch_one(
                    "SELECT vehicle_id FROM vehicles WHERE registration_number = ?",
                    (v_reg.strip().upper(),),
                )
                if dup_reg:
                    ok = False
                    f_errs["registration_number"] = f"Registration number already assigned to {dup_reg['vehicle_id']}."

            if not ok:
                st.session_state["add_veh_errors"] = f_errs
                st.rerun()
            else:
                created_v = fleet_mgr.create_vehicle(v_payload)
                st.session_state["add_veh_pending_reset"] = True
                st.session_state["add_veh_last_ok"] = created_v["vehicle_id"]
                st.rerun()

        if st.session_state.get("add_veh_last_ok"):
            vid_ok = st.session_state.pop("add_veh_last_ok")
            st.success(f"Vehicle {vid_ok} registered and available for dispatch.")

    with tab_edit:
        if not vehicles:
            st.info("No vehicles to edit.")
        else:
            v_map = {f"{v['vehicle_id']} ({v['registration_number']} — {v['driver_name']})": v for v in vehicles}
            chosen = st.selectbox("Select Vehicle", list(v_map.keys()))
            tv = v_map[chosen]
            vid_key = tv["vehicle_id"]

            wh_options = {f"{w['id']} — {w['name']}": w for w in warehouses}
            wh_labels = list(wh_options.keys())
            cur_wh_id = tv.get("warehouse_id") or (warehouses[0]["id"] if warehouses else "WH-KNL-01")
            default_wh_idx = next((i for i, w in enumerate(warehouses) if w["id"] == cur_wh_id), 0)

            if st.session_state.get("edit_veh_loaded_id") != vid_key:
                st.session_state["edit_veh_loaded_id"] = vid_key
                st.session_state["edit_veh_reg"] = tv["registration_number"]
                st.session_state["edit_veh_type"] = tv["vehicle_type"] if tv["vehicle_type"] in VEHICLE_TYPES else "Other"
                st.session_state["edit_veh_custom_type"] = "" if tv["vehicle_type"] in VEHICLE_TYPES else tv["vehicle_type"]
                st.session_state["edit_veh_cap"] = float(tv["max_capacity"])
                st.session_state["edit_veh_load"] = float(tv["current_load"])
                st.session_state["edit_veh_drv"] = tv["driver_name"]
                st.session_state["edit_veh_phone"] = tv["driver_contact"]
                st.session_state["edit_veh_stat"] = tv["status"]
                st.session_state["edit_veh_wh"] = wh_labels[default_wh_idx]
                st.session_state["edit_veh_errors"] = {}
                for prefix, val in [("edit_veh_ss", tv["shift_start"]), ("edit_veh_se", tv["shift_end"])]:
                    h12, m, p = split_24h_to_12h_parts(val)
                    st.session_state[f"{prefix}_h12"] = h12
                    st.session_state[f"{prefix}_min"] = m
                    st.session_state[f"{prefix}_ampm"] = p

            ev_errs: dict[str, str] = st.session_state.get("edit_veh_errors", {})
            if ev_errs:
                st.error("Please fix the highlighted vehicle field(s). Valid changes were preserved.")

            ec1, ec2, ec3 = st.columns(3)
            with ec1:
                e_reg = st.text_input("Registration Number", key="edit_veh_reg")
                render_field_error(ev_errs, "registration_number")
                e_type_sel = st.selectbox("Vehicle Type", VEHICLE_TYPES, key="edit_veh_type")
                if e_type_sel == "Other":
                    e_type_final = st.text_input("Custom Vehicle Type", key="edit_veh_custom_type")
                else:
                    e_type_final = e_type_sel
                render_field_error(ev_errs, "vehicle_type")
                e_cap = st.number_input("Maximum Capacity (kg)", step=10.0, key="edit_veh_cap")
                render_field_error(ev_errs, "max_capacity")
            with ec2:
                e_load = st.number_input("Current Assigned Load (kg)", step=5.0, key="edit_veh_load")
                render_field_error(ev_errs, "current_load")
                e_drv = st.text_input("Driver Name", key="edit_veh_drv")
                render_field_error(ev_errs, "driver_name")
                e_cnt = st.text_input("Driver Contact", key="edit_veh_phone")
                render_field_error(ev_errs, "driver_contact")
            with ec3:
                e_wh_lbl = st.selectbox("Assigned Warehouse", wh_labels, key="edit_veh_wh")
                e_wh = wh_options[e_wh_lbl]
                render_field_error(ev_errs, "warehouse_id")
                e_stat = st.selectbox("Operational Status", VEHICLE_STATUSES, key="edit_veh_stat")

            es1, es2 = st.columns(2)
            with es1:
                e_ss_24h = render_12h_time_input("Shift Start Time", tv["shift_start"], "edit_veh_ss")
                render_field_error(ev_errs, "shift_start")
            with es2:
                e_se_24h = render_12h_time_input("Shift End Time", tv["shift_end"], "edit_veh_se")
                render_field_error(ev_errs, "shift_end")

            b1, b2 = st.columns(2)
            with b1:
                save_v = st.button("Update Vehicle", type="primary", use_container_width=True)
            with b2:
                del_v = st.button("Remove Vehicle", type="secondary", use_container_width=True)

            if save_v:
                upd_v = {
                    "vehicle_id": vid_key,
                    "registration_number": e_reg,
                    "vehicle_type": e_type_final,
                    "max_capacity": e_cap,
                    "current_load": e_load,
                    "driver_name": e_drv,
                    "driver_contact": e_cnt,
                    "warehouse_id": e_wh["id"],
                    "start_location_name": e_wh["name"],
                    "start_lat": e_wh["latitude"],
                    "start_lon": e_wh["longitude"],
                    "shift_start": e_ss_24h,
                    "shift_end": e_se_24h,
                    "status": e_stat,
                }
                ok, f_errs, _ = validate_vehicle_fields(upd_v)
                if ok:
                    dup_reg = db.fetch_one(
                        "SELECT vehicle_id FROM vehicles WHERE registration_number = ? AND vehicle_id != ?",
                        (e_reg.strip().upper(), vid_key),
                    )
                    if dup_reg:
                        ok = False
                        f_errs["registration_number"] = f"Registration number already assigned to {dup_reg['vehicle_id']}."

                if not ok:
                    st.session_state["edit_veh_errors"] = f_errs
                    st.error("Please fix the highlighted vehicle field(s). Valid changes were preserved.")
                    st.rerun()
                else:
                    fleet_mgr.update_vehicle(vid_key, upd_v)
                    st.session_state["edit_veh_errors"] = {}
                    st.session_state["edit_veh_last_ok"] = vid_key
                    st.rerun()

            if del_v:
                try:
                    fleet_mgr.delete_vehicle(vid_key)
                    st.session_state.pop("edit_veh_loaded_id", None)
                    st.warning(f"Removed vehicle {vid_key}.")
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

            if st.session_state.get("edit_veh_last_ok") == vid_key:
                st.session_state.pop("edit_veh_last_ok")
                st.success(f"Updated vehicle {vid_key}.")

    with tab_drv:
        st.subheader("Registered Delivery Drivers")
        busy_info = drv_mgr.get_active_busy_assignments()
        if drivers:
            drv_rows = []
            for d in drivers:
                is_busy = d["driver_id"] in busy_info["busy_driver_ids"]
                drv_rows.append(
                    {
                        "Driver ID": d["driver_id"],
                        "Full Name": d["name"],
                        "Phone": d["phone"],
                        "License": d.get("license_number", ""),
                        "Warehouse": d.get("warehouse_id", "WH-KNL-01"),
                        "Status": d["status"],
                        "Availability": "On Active Route" if is_busy else ("Available" if d["is_available"] else "Unavailable"),
                    }
                )
            st.dataframe(pd.DataFrame(drv_rows), use_container_width=True, hide_index=True)
        else:
            st.info("No drivers registered yet.")

        d_col1, d_col2 = st.columns(2, gap="large")
        wh_opt_drv = {f"{w['id']} — {w['name']}": w["id"] for w in warehouses}
        wh_lbls_drv = list(wh_opt_drv.keys())

        with d_col1:
            with st.container(border=True):
                st.markdown("#### Add New Driver")
                ad_errs: dict[str, str] = st.session_state.get("add_drv_errors", {})
                if ad_errs:
                    st.error("Fix highlighted driver field(s). Valid inputs were preserved.")

                ad_id = st.text_input("Driver ID", key="add_drv_id")
                render_field_error(ad_errs, "driver_id")
                ad_name = st.text_input("Full Name", placeholder="e.g., Karthikeya Reddy", key="add_drv_name")
                render_field_error(ad_errs, "name")
                ad_phone = st.text_input("Phone Number", placeholder="+91-98480-55501", key="add_drv_phone")
                render_field_error(ad_errs, "phone")
                ad_lic = st.text_input("Driving License Number", placeholder="AP21-2026009", key="add_drv_license")
                ad_wh_lbl = st.selectbox("Assigned Warehouse", wh_lbls_drv, key="add_drv_wh")
                ad_wh_id = wh_opt_drv[ad_wh_lbl]
                dc1, dc2 = st.columns(2)
                with dc1:
                    ad_stat = st.selectbox("Driver Status", DRIVER_STATUSES, key="add_drv_stat")
                with dc2:
                    st.markdown("<div style='height:1.75rem'></div>", unsafe_allow_html=True)
                    ad_avail = st.checkbox("Available for Assignment", key="add_drv_avail")

                db1, db2 = st.columns(2)
                with db1:
                    if st.button("Add Driver", type="primary", use_container_width=True):
                        d_payload = {
                            "driver_id": ad_id,
                            "name": ad_name,
                            "phone": ad_phone,
                            "license_number": ad_lic,
                            "warehouse_id": ad_wh_id,
                            "status": ad_stat,
                            "is_available": ad_avail,
                        }
                        ok, f_errs, _ = validate_driver_fields(d_payload)
                        if ok and drv_mgr.get_driver(ad_id.strip().upper()) is not None:
                            ok = False
                            f_errs["driver_id"] = f"Driver ID '{ad_id.strip().upper()}' already exists."
                        if not ok:
                            st.session_state["add_drv_errors"] = f_errs
                            st.rerun()
                        else:
                            created_d = drv_mgr.create_driver(d_payload)
                            st.session_state["add_drv_pending_reset"] = True
                            st.session_state["add_drv_last_ok"] = created_d["driver_id"]
                            st.rerun()
                with db2:
                    if st.button("Reset Driver Form", type="secondary", use_container_width=True):
                        st.session_state["add_drv_pending_reset"] = True
                        st.rerun()

                if st.session_state.get("add_drv_last_ok"):
                    st.success(f"Driver {st.session_state.pop('add_drv_last_ok')} added and ready for Route Optimisation.")

        with d_col2:
            with st.container(border=True):
                st.markdown("#### Edit / Manage Driver")
                if not drivers:
                    st.info("No drivers available to edit.")
                else:
                    d_edit_map = {f"{d['driver_id']} — {d['name']}": d for d in drivers}
                    sel_d_lbl = st.selectbox("Select Driver", list(d_edit_map.keys()), key="sel_edit_drv")
                    td = d_edit_map[sel_d_lbl]
                    d_id_key = td["driver_id"]

                    if st.session_state.get("edit_drv_loaded_id") != d_id_key:
                        st.session_state["edit_drv_loaded_id"] = d_id_key
                        st.session_state["edit_drv_name"] = td["name"]
                        st.session_state["edit_drv_phone"] = td["phone"]
                        st.session_state["edit_drv_license"] = td.get("license_number", "")
                        st.session_state["edit_drv_stat"] = td["status"]
                        st.session_state["edit_drv_avail"] = bool(td["is_available"])
                        match_wh = next(
                            (lbl for lbl, wid in wh_opt_drv.items() if wid == td.get("warehouse_id")),
                            wh_lbls_drv[0],
                        )
                        st.session_state["edit_drv_wh"] = match_wh
                        st.session_state["edit_drv_errors"] = {}

                    ed_errs: dict[str, str] = st.session_state.get("edit_drv_errors", {})
                    if ed_errs:
                        st.error("Fix highlighted driver field(s). Valid inputs were preserved.")

                    ed_name = st.text_input("Full Name", key="edit_drv_name")
                    render_field_error(ed_errs, "name")
                    ed_phone = st.text_input("Phone Number", key="edit_drv_phone")
                    render_field_error(ed_errs, "phone")
                    ed_lic = st.text_input("Driving License", key="edit_drv_license")
                    ed_wh_lbl = st.selectbox("Assigned Warehouse", wh_lbls_drv, key="edit_drv_wh")
                    ed_wh_id = wh_opt_drv[ed_wh_lbl]
                    edc1, edc2 = st.columns(2)
                    with edc1:
                        ed_stat = st.selectbox("Driver Status", DRIVER_STATUSES, key="edit_drv_stat")
                    with edc2:
                        st.markdown("<div style='height:1.75rem'></div>", unsafe_allow_html=True)
                        ed_avail = st.checkbox("Available for Assignment", key="edit_drv_avail")

                    edb1, edb2 = st.columns(2)
                    with edb1:
                        if st.button("Save Driver Changes", type="primary", use_container_width=True):
                            upd_d = {
                                "driver_id": d_id_key,
                                "name": ed_name,
                                "phone": ed_phone,
                                "license_number": ed_lic,
                                "warehouse_id": ed_wh_id,
                                "status": ed_stat,
                                "is_available": ed_avail,
                            }
                            ok, f_errs, _ = validate_driver_fields(upd_d)
                            if not ok:
                                st.session_state["edit_drv_errors"] = f_errs
                                st.rerun()
                            else:
                                drv_mgr.update_driver(d_id_key, upd_d)
                                st.session_state["edit_drv_errors"] = {}
                                st.session_state["edit_drv_last_ok"] = d_id_key
                                st.rerun()
                    with edb2:
                        if st.button("Remove Driver", type="secondary", use_container_width=True):
                            try:
                                drv_mgr.delete_driver(d_id_key)
                                st.session_state.pop("edit_drv_loaded_id", None)
                                st.warning(f"Removed driver {d_id_key}.")
                                st.rerun()
                            except ValueError as exc:
                                st.error(str(exc))

                    if st.session_state.get("edit_drv_last_ok") == d_id_key:
                        st.session_state.pop("edit_drv_last_ok")
                        st.success(f"Updated driver {d_id_key}.")

    with tab_wh:
        st.subheader("Registered Warehouses / Depots")
        if warehouses:
            wh_df = pd.DataFrame(warehouses)
            wh_df["Default"] = wh_df["is_default"].apply(lambda v: "Default Depot" if v else "")
            st.dataframe(
                wh_df[["id", "name", "address", "latitude", "longitude", "Default"]].rename(
                    columns={
                        "id": "Warehouse ID",
                        "name": "Name",
                        "address": "Address",
                        "latitude": "Latitude",
                        "longitude": "Longitude",
                    }
                ),
                use_container_width=True,
                hide_index=True,
            )

        wh_col1, wh_col2 = st.columns(2, gap="large")
        with wh_col1:
            with st.container(border=True):
                st.markdown("#### Add New Warehouse")
                aw_errs: dict[str, str] = st.session_state.get("add_wh_errors", {})
                if aw_errs:
                    st.error("Fix highlighted warehouse field(s). Valid inputs were preserved.")
                aw_id = st.text_input("Warehouse ID", key="add_wh_id")
                render_field_error(aw_errs, "id")
                aw_name = st.text_input("Warehouse Name", placeholder="e.g., Kallur North Hub", key="add_wh_name")
                render_field_error(aw_errs, "name")
                aw_addr = st.text_input("Address", placeholder="Kallur Industrial Estate, Kurnool, AP", key="add_wh_addr")
                render_field_error(aw_errs, "address")
                wc1, wc2 = st.columns(2)
                with wc1:
                    aw_lat = st.number_input("Latitude", format="%.6f", key="add_wh_lat")
                    render_field_error(aw_errs, "latitude")
                with wc2:
                    aw_lon = st.number_input("Longitude", format="%.6f", key="add_wh_lon")
                    render_field_error(aw_errs, "longitude")
                aw_def = st.checkbox("Set as Default Warehouse", key="add_wh_default")

                wb1, wb2 = st.columns(2)
                with wb1:
                    if st.button("Add Warehouse", type="primary", use_container_width=True):
                        wh_payload = {
                            "id": aw_id,
                            "name": aw_name,
                            "address": aw_addr,
                            "latitude": aw_lat,
                            "longitude": aw_lon,
                            "is_default": aw_def,
                        }
                        ok, f_errs, _ = validate_warehouse_fields(wh_payload)
                        if ok and wh_mgr.get_warehouse(aw_id.strip().upper()) is not None:
                            ok = False
                            f_errs["id"] = f"Warehouse ID '{aw_id.strip().upper()}' already exists."
                        if not ok:
                            st.session_state["add_wh_errors"] = f_errs
                            st.rerun()
                        else:
                            created_wh = wh_mgr.create_warehouse(wh_payload)
                            st.session_state["add_wh_pending_reset"] = True
                            st.session_state["add_wh_last_ok"] = created_wh["id"]
                            st.rerun()
                with wb2:
                    if st.button("Reset Warehouse Form", type="secondary", use_container_width=True):
                        st.session_state["add_wh_pending_reset"] = True
                        st.rerun()

                if st.session_state.get("add_wh_last_ok"):
                    st.success(f"Warehouse {st.session_state.pop('add_wh_last_ok')} added.")

        with wh_col2:
            with st.container(border=True):
                st.markdown("#### Edit / Set Default Warehouse")
                wh_edit_map = {f"{w['id']} — {w['name']}": w for w in warehouses}
                sel_wh_lbl = st.selectbox("Select Warehouse", list(wh_edit_map.keys()), key="sel_edit_wh")
                twh = wh_edit_map[sel_wh_lbl]
                wh_id_key = twh["id"]

                if st.session_state.get("edit_wh_loaded_id") != wh_id_key:
                    st.session_state["edit_wh_loaded_id"] = wh_id_key
                    st.session_state["edit_wh_name"] = twh["name"]
                    st.session_state["edit_wh_addr"] = twh["address"]
                    st.session_state["edit_wh_lat"] = float(twh["latitude"])
                    st.session_state["edit_wh_lon"] = float(twh["longitude"])
                    st.session_state["edit_wh_default"] = bool(twh["is_default"])
                    st.session_state["edit_wh_errors"] = {}

                ew_errs: dict[str, str] = st.session_state.get("edit_wh_errors", {})
                if ew_errs:
                    st.error("Fix highlighted warehouse field(s). Valid inputs were preserved.")
                ew_name = st.text_input("Warehouse Name", key="edit_wh_name")
                render_field_error(ew_errs, "name")
                ew_addr = st.text_input("Address", key="edit_wh_addr")
                render_field_error(ew_errs, "address")
                ewc1, ewc2 = st.columns(2)
                with ewc1:
                    ew_lat = st.number_input("Latitude", format="%.6f", key="edit_wh_lat")
                    render_field_error(ew_errs, "latitude")
                with ewc2:
                    ew_lon = st.number_input("Longitude", format="%.6f", key="edit_wh_lon")
                    render_field_error(ew_errs, "longitude")
                ew_def = st.checkbox("Default Starting Warehouse", key="edit_wh_default")

                eb1, eb2 = st.columns(2)
                with eb1:
                    if st.button("Save Warehouse Changes", type="primary", use_container_width=True):
                        upd_wh = {
                            "id": wh_id_key,
                            "name": ew_name,
                            "address": ew_addr,
                            "latitude": ew_lat,
                            "longitude": ew_lon,
                            "is_default": ew_def,
                        }
                        ok, f_errs, _ = validate_warehouse_fields(upd_wh)
                        if not ok:
                            st.session_state["edit_wh_errors"] = f_errs
                            st.error("Fix highlighted field(s). Valid inputs were preserved.")
                            st.rerun()
                        else:
                            wh_mgr.update_warehouse(wh_id_key, upd_wh)
                            st.session_state["edit_wh_errors"] = {}
                            st.session_state["edit_wh_last_ok"] = wh_id_key
                            st.rerun()
                with eb2:
                    if st.button("Delete Warehouse", type="secondary", use_container_width=True):
                        try:
                            wh_mgr.delete_warehouse(wh_id_key)
                            st.session_state.pop("edit_wh_loaded_id", None)
                            st.warning(f"Deleted warehouse {wh_id_key}.")
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))

                if st.session_state.get("edit_wh_last_ok") == wh_id_key:
                    st.session_state.pop("edit_wh_last_ok")
                    st.success(f"Updated warehouse {wh_id_key}.")
