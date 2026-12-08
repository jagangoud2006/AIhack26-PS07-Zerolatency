"""OpenStreetMap road-network loading, caching, node snapping, and shortest-path geometry."""

from __future__ import annotations

import logging
import math
from functools import lru_cache
from pathlib import Path
from typing import Any

import networkx as nx
import osmnx as ox

from src.config import KURNOOL_BOUNDS, ROAD_NETWORK_DIR

logger = logging.getLogger(__name__)


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle Haversine distance in meters (used ONLY as fallback)."""
    r_earth_m = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * r_earth_m * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def get_default_graph_path(filename: str = "kurnool_drive.graphml") -> Path:
    """Return path to the cached GraphML file."""
    ROAD_NETWORK_DIR.mkdir(parents=True, exist_ok=True)
    return ROAD_NETWORK_DIR / filename


def download_and_cache_road_network(
    center_lat: float = KURNOOL_BOUNDS["center_lat"],
    center_lon: float = KURNOOL_BOUNDS["center_lon"],
    radius_m: int = 8000,
    filename: str = "kurnool_drive.graphml",
) -> nx.MultiDiGraph:
    """Download drivable OSM road graph around Kurnool and cache as GraphML."""
    ox.settings.use_cache = True
    ox.settings.requests_timeout = 120
    graph = ox.graph_from_point(
        (center_lat, center_lon),
        dist=radius_m,
        network_type="drive",
        simplify=True,
    )
    graph = ox.truncate.largest_component(graph, strongly=True)
    target = get_default_graph_path(filename)
    ox.save_graphml(graph, str(target))
    load_cached_road_network.cache_clear()
    logger.info("Cached OSMnx road network (%d nodes, %d edges) to %s", graph.number_of_nodes(), graph.number_of_edges(), target)
    return graph


@lru_cache(maxsize=2)
def load_cached_road_network(filename: str = "kurnool_drive.graphml") -> nx.MultiDiGraph | None:
    """Load cached GraphML road network from disk if present."""
    path = get_default_graph_path(filename)
    if not path.exists():
        return None
    graph = ox.load_graphml(str(path))
    return graph


def get_road_network(
    filename: str = "kurnool_drive.graphml",
    download_if_missing: bool = False,
) -> tuple[nx.MultiDiGraph | None, dict[str, Any]]:
    """Return cached road graph and metadata; optionally download if missing."""
    path = get_default_graph_path(filename)
    graph = load_cached_road_network(filename)
    if graph is None and download_if_missing:
        try:
            graph = download_and_cache_road_network(filename=filename)
        except Exception as exc:
            logger.warning("Failed to download OSM road network: %s", exc)
            return None, {
                "available": False,
                "source": "haversine_fallback",
                "error": str(exc),
                "cache_path": str(path),
            }

    if graph is None:
        return None, {
            "available": False,
            "source": "haversine_fallback",
            "error": f"Cached road network not found at {path}",
            "cache_path": str(path),
        }

    return graph, {
        "available": True,
        "source": "osm_road_network",
        "nodes": graph.number_of_nodes(),
        "edges": graph.number_of_edges(),
        "cache_path": str(path),
        "cache_size_mb": round(path.stat().st_size / (1024 * 1024), 2) if path.exists() else 0.0,
    }


def snap_coordinates_to_graph(
    graph: nx.MultiDiGraph,
    locations: list[dict[str, Any]],
    max_snap_distance_m: float = 5000.0,
) -> dict[str, Any]:
    """Snap a list of depot/order dicts with latitude & longitude to nearest road nodes."""
    if not locations:
        return {"node_ids": [], "snap_distances_m": [], "invalid_indices": []}

    lats = [float(loc["latitude"]) for loc in locations]
    lons = [float(loc["longitude"]) for loc in locations]

    # Note: osmnx.nearest_nodes takes X=longitudes, Y=latitudes
    node_ids_arr, dists_arr = ox.nearest_nodes(graph, X=lons, Y=lats, return_dist=True)

    # Note: when unprojected WGS84 graph is used, osmnx returns Euclidean degree distance unless projected;
    # compute accurate Haversine snap distance in meters between input point and snapped node.
    node_ids = [int(n) for n in node_ids_arr]
    snap_distances_m: list[float] = []
    invalid_indices: list[int] = []

    for idx, (nid, loc) in enumerate(zip(node_ids, locations)):
        node_data = graph.nodes[nid]
        d_m = haversine_meters(
            float(loc["latitude"]),
            float(loc["longitude"]),
            float(node_data["y"]),
            float(node_data["x"]),
        )
        snap_distances_m.append(round(d_m, 1))
        if d_m > max_snap_distance_m:
            invalid_indices.append(idx)

    return {
        "node_ids": node_ids,
        "snap_distances_m": snap_distances_m,
        "invalid_indices": invalid_indices,
    }


def get_road_polyline(
    graph: nx.MultiDiGraph | None,
    orig_lat: float,
    orig_lon: float,
    dest_lat: float,
    dest_lon: float,
    orig_node: int | None = None,
    dest_node: int | None = None,
) -> list[tuple[float, float]]:
    """
    Compute actual road-following [(lat, lon), ...] polyline between two points using NetworkX.
    Falls back to straight segment only when road graph or path is unavailable.
    """
    if graph is None:
        return [(orig_lat, orig_lon), (dest_lat, dest_lon)]

    try:
        u = orig_node if orig_node is not None else int(ox.nearest_nodes(graph, X=orig_lon, Y=orig_lat))
        v = dest_node if dest_node is not None else int(ox.nearest_nodes(graph, X=dest_lon, Y=dest_lat))
        if u == v:
            return [(orig_lat, orig_lon), (dest_lat, dest_lon)]

        node_path = nx.shortest_path(graph, u, v, weight="length")
        coords: list[tuple[float, float]] = [(orig_lat, orig_lon)]

        for a, b in zip(node_path[:-1], node_path[1:]):
            edge_dict = graph.get_edge_data(a, b)
            if not edge_dict:
                continue
            # Pick shortest parallel edge
            best_edge = min(edge_dict.values(), key=lambda d: float(d.get("length", 1e9)))
            geom = best_edge.get("geometry")
            if geom is not None:
                # Shapely LineString has (lon, lat) coordinates
                for lon, lat in geom.coords:
                    coords.append((float(lat), float(lon)))
            else:
                coords.append((float(graph.nodes[a]["y"]), float(graph.nodes[a]["x"])))
                coords.append((float(graph.nodes[b]["y"]), float(graph.nodes[b]["x"])))

        coords.append((dest_lat, dest_lon))
        return coords
    except (nx.NetworkXNoPath, nx.NodeNotFound, KeyError, ValueError):
        return [(orig_lat, orig_lon), (dest_lat, dest_lon)]

