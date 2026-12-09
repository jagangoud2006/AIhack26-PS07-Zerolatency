"""Road-network distance, reachability, and travel-time matrix builder with strict cache validation."""

from __future__ import annotations

import hashlib
import json
import math
import tempfile
import time
from pathlib import Path
from typing import Any

import networkx as nx

from src.config import ROAD_NETWORK_DIR
from src.road_network import (
    get_road_network,
    haversine_meters,
    is_valid_coordinate,
    snap_coordinates_to_graph,
)

CACHE_VERSION = 3
DISTANCE_METHODOLOGY = "access_offset_haversine_plus_osm_shortest_path_v2"
UNREACHABLE_DISTANCE_M = 999_999_999
UNREACHABLE_TIME_MIN = 999_999


def _location_identifier(loc: dict[str, Any], idx: int) -> str:
    if idx == 0:
        return str(loc.get("id") or loc.get("order_id") or "DEPOT")
    return str(loc.get("order_id") or loc.get("id") or f"LOC-{idx}")


def _build_cache_metadata(
    locations: list[dict[str, Any]],
    graph_filename: str,
    graph_fingerprint: str,
    speed_kmh: float,
    max_snap_distance_m: float,
) -> dict[str, Any]:
    ordered_ids = [_location_identifier(loc, idx) for idx, loc in enumerate(locations)]
    ordered_coords = [
        [round(float(loc["latitude"]), 6), round(float(loc["longitude"]), 6)]
        if is_valid_coordinate(loc.get("latitude"), loc.get("longitude"))
        else [None, None]
        for loc in locations
    ]
    return {
        "cache_version": CACHE_VERSION,
        "graph_filename": graph_filename,
        "graph_fingerprint": graph_fingerprint,
        "speed_kmh": round(float(speed_kmh), 3),
        "max_snap_distance_m": round(float(max_snap_distance_m), 1),
        "distance_methodology": DISTANCE_METHODOLOGY,
        "num_locations": len(locations),
        "ordered_ids": ordered_ids,
        "ordered_coords": ordered_coords,
    }


def _matrix_cache_key(meta: dict[str, Any]) -> str:
    payload = json.dumps(meta, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]


def validate_cached_matrix(cached: dict[str, Any], expected_meta: dict[str, Any]) -> bool:
    """Strictly validate cached matrix metadata, dimensions, types, and non-negativity."""
    if not isinstance(cached, dict):
        return False
    meta = cached.get("cache_meta")
    if meta != expected_meta:
        return False

    n = int(expected_meta["num_locations"])
    dist_m = cached.get("distance_matrix_m")
    time_m = cached.get("time_matrix_min")
    reach = cached.get("reachability_matrix")

    if not (isinstance(dist_m, list) and isinstance(time_m, list) and isinstance(reach, list)):
        return False
    if len(dist_m) != n or len(time_m) != n or len(reach) != n:
        return False

    for i in range(n):
        if not (isinstance(dist_m[i], list) and isinstance(time_m[i], list) and isinstance(reach[i], list)):
            return False
        if len(dist_m[i]) != n or len(time_m[i]) != n or len(reach[i]) != n:
            return False
        for j in range(n):
            d_val = dist_m[i][j]
            t_val = time_m[i][j]
            r_val = reach[i][j]
            if not isinstance(r_val, bool):
                return False
            if not isinstance(d_val, int) or d_val < 0:
                return False
            if not isinstance(t_val, int) or t_val < 0:
                return False
    return True


def build_distance_and_time_matrix(
    depot: dict[str, Any],
    orders: list[dict[str, Any]],
    speed_kmh: float = 28.0,
    graph_filename: str = "kurnool_drive.graphml",
    use_disk_cache: bool = True,
    max_snap_distance_m: float = 5000.0,
) -> dict[str, Any]:
    """
    Build N x N integer distance (meters), travel-time (minutes), and boolean reachability
    matrices for [depot] + orders.

    Customer-to-customer road distance includes straight-line access offsets to/from the
    nearest snapped road-network nodes:
        estimated_distance = origin_snap_m + osm_shortest_path_m + dest_snap_m
    (avoiding double-counting when two distinct locations share the same snapped road node).
    """
    if speed_kmh <= 0:
        raise ValueError("Average road speed must be greater than 0 km/h.")

    t0 = time.perf_counter()
    locations = [depot] + orders
    n = len(locations)

    graph, graph_meta = get_road_network(filename=graph_filename, download_if_missing=False)
    graph_fingerprint = graph_meta.get("fingerprint", "missing")

    expected_meta = _build_cache_metadata(
        locations=locations,
        graph_filename=graph_filename,
        graph_fingerprint=graph_fingerprint,
        speed_kmh=speed_kmh,
        max_snap_distance_m=max_snap_distance_m,
    )
    cache_key = _matrix_cache_key(expected_meta)
    cache_filename = f"matrix_{cache_key}.json"
    cache_dirs = [ROAD_NETWORK_DIR, Path(tempfile.gettempdir()) / "routeopt_road_cache"]

    if use_disk_cache and graph is not None:
        for cdir in cache_dirs:
            cache_file = cdir / cache_filename
            if cache_file.exists():
                try:
                    cached = json.loads(cache_file.read_text(encoding="utf-8"))
                    if validate_cached_matrix(cached, expected_meta):
                        cached["cache_hit"] = True
                        cached["matrix_build_sec"] = round(time.perf_counter() - t0, 4)
                        return cached
                except (OSError, ValueError):
                    pass

    dist_matrix: list[list[int]] = [[0] * n for _ in range(n)]
    time_matrix: list[list[int]] = [[0] * n for _ in range(n)]
    reachability_matrix: list[list[bool]] = [[False] * n for _ in range(n)]
    snapped_nodes: list[int | None] = [None] * n
    original_coords: list[tuple[float, float] | None] = [None] * n
    snapped_coords: list[tuple[float, float] | None] = [None] * n
    snap_distances_m: list[float] = [0.0] * n
    unreachable_order_ids: list[str] = []
    unreachable_pairs: list[tuple[int, int]] = []

    if graph is not None:
        snap_info = snap_coordinates_to_graph(graph, locations, max_snap_distance_m=max_snap_distance_m)
        snapped_nodes = list(snap_info["node_ids"])
        original_coords = list(snap_info["original_coords"])
        snapped_coords = list(snap_info["snapped_coords"])
        snap_distances_m = [
            float(d) if d != float("inf") else -1.0 for d in snap_info["snap_distances_m"]
        ]
        invalid_set = set(snap_info["invalid_indices"])

        unique_nodes = {
            snapped_nodes[i] for i in range(n) if i not in invalid_set and snapped_nodes[i] is not None
        }
        dijkstra_cache: dict[int, dict[int, float]] = {
            u: nx.single_source_dijkstra_path_length(graph, u, weight="length")
            for u in unique_nodes
        }

        for i in range(n):
            u = snapped_nodes[i]
            lengths_from_u = dijkstra_cache.get(u, {}) if (u is not None and i not in invalid_set) else {}

            for j in range(n):
                if i == j:
                    valid_self = i not in invalid_set and u is not None
                    reachability_matrix[i][j] = valid_self
                    dist_matrix[i][j] = 0 if valid_self else UNREACHABLE_DISTANCE_M
                    time_matrix[i][j] = 0 if valid_self else UNREACHABLE_TIME_MIN
                    continue

                if i in invalid_set or j in invalid_set or u is None or snapped_nodes[j] is None:
                    reachability_matrix[i][j] = False
                    dist_matrix[i][j] = UNREACHABLE_DISTANCE_M
                    time_matrix[i][j] = UNREACHABLE_TIME_MIN
                    unreachable_pairs.append((i, j))
                    continue

                v = snapped_nodes[j]
                if v == u:
                    # Two distinct stops sharing the same snapped node: avoid double-counting node round-trip.
                    lat1, lon1 = original_coords[i]  # type: ignore[misc]
                    lat2, lon2 = original_coords[j]  # type: ignore[misc]
                    est_m = haversine_meters(lat1, lon1, lat2, lon2)
                    dist_m = max(1, int(round(est_m)))
                    reachability_matrix[i][j] = True
                    dist_matrix[i][j] = dist_m
                    travel_min = (dist_m / 1000.0) / speed_kmh * 60.0
                    time_matrix[i][j] = max(1, int(math.ceil(travel_min)))
                elif v in lengths_from_u:
                    road_m = float(lengths_from_u[v])
                    total_m = snap_distances_m[i] + road_m + snap_distances_m[j]
                    dist_m = max(1, int(round(total_m)))
                    reachability_matrix[i][j] = True
                    dist_matrix[i][j] = dist_m
                    travel_min = (dist_m / 1000.0) / speed_kmh * 60.0
                    time_matrix[i][j] = max(1, int(math.ceil(travel_min)))
                else:
                    reachability_matrix[i][j] = False
                    dist_matrix[i][j] = UNREACHABLE_DISTANCE_M
                    time_matrix[i][j] = UNREACHABLE_TIME_MIN
                    unreachable_pairs.append((i, j))

        # Order j is unreachable if depot->j or j->depot is unreachable (or coordinate invalid)
        for j in range(1, n):
            if j in invalid_set or not reachability_matrix[0][j] or not reachability_matrix[j][0]:
                oid = _location_identifier(locations[j], j)
                if oid not in unreachable_order_ids:
                    unreachable_order_ids.append(oid)

        distance_mode = "road_network"
    else:
        # Honest fallback when OSMnx road network cache is unavailable
        for i in range(n):
            valid_i = is_valid_coordinate(locations[i].get("latitude"), locations[i].get("longitude"))
            if valid_i:
                original_coords[i] = (float(locations[i]["latitude"]), float(locations[i]["longitude"]))
            else:
                snap_distances_m[i] = -1.0

            for j in range(n):
                valid_j = is_valid_coordinate(locations[j].get("latitude"), locations[j].get("longitude"))
                if i == j:
                    reachability_matrix[i][j] = valid_i
                    dist_matrix[i][j] = 0 if valid_i else UNREACHABLE_DISTANCE_M
                    time_matrix[i][j] = 0 if valid_i else UNREACHABLE_TIME_MIN
                    continue

                if not (valid_i and valid_j):
                    reachability_matrix[i][j] = False
                    dist_matrix[i][j] = UNREACHABLE_DISTANCE_M
                    time_matrix[i][j] = UNREACHABLE_TIME_MIN
                    unreachable_pairs.append((i, j))
                    continue

                d_m = max(
                    1,
                    int(
                        round(
                            haversine_meters(
                                float(locations[i]["latitude"]),
                                float(locations[i]["longitude"]),
                                float(locations[j]["latitude"]),
                                float(locations[j]["longitude"]),
                            )
                        )
                    ),
                )
                reachability_matrix[i][j] = True
                dist_matrix[i][j] = d_m
                travel_min = (d_m / 1000.0) / speed_kmh * 60.0
                time_matrix[i][j] = max(1, int(math.ceil(travel_min)))

        for j in range(1, n):
            if not reachability_matrix[0][j] or not reachability_matrix[j][0]:
                unreachable_order_ids.append(_location_identifier(locations[j], j))

        distance_mode = "haversine_fallback"

    result = {
        "cache_meta": expected_meta,
        "distance_matrix_m": dist_matrix,
        "time_matrix_min": time_matrix,
        "reachability_matrix": reachability_matrix,
        "snapped_nodes": snapped_nodes,
        "original_coords": original_coords,
        "snapped_coords": snapped_coords,
        "snap_distances_m": snap_distances_m,
        "unreachable_pairs": unreachable_pairs,
        "unreachable_order_ids": unreachable_order_ids,
        "distance_mode": distance_mode,
        "distance_methodology": (
            "OSM road shortest path + straight-line origin/destination node access approximation"
            if distance_mode == "road_network"
            else "Straight-line Haversine fallback (road network unavailable)"
        ),
        "graph_meta": graph_meta,
        "cache_hit": False,
        "matrix_build_sec": round(time.perf_counter() - t0, 4),
    }

    if use_disk_cache and graph is not None:
        payload = json.dumps(result)
        for cdir in cache_dirs:
            try:
                cdir.mkdir(parents=True, exist_ok=True)
                (cdir / cache_filename).write_text(payload, encoding="utf-8")
                break
            except OSError:
                continue

    return result
