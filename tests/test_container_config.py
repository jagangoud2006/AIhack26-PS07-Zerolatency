"""Tests for Docker-compatible environment path overrides, SQLite WAL persistence, and seed graph copy."""

from __future__ import annotations

import importlib

from database.db import DatabaseManager
import src.config as cfg
import src.road_network as rn


def test_env_path_overrides_and_seed_graph_copy(tmp_path, monkeypatch):
    storage_db = tmp_path / "storage" / "db" / "custom.db"
    storage_road = tmp_path / "storage" / "road_network"
    storage_outputs = tmp_path / "storage" / "outputs"

    monkeypatch.setenv("ROUTEOPT_DATABASE_PATH", str(storage_db))
    monkeypatch.setenv("ROUTEOPT_ROAD_NETWORK_DIR", str(storage_road))
    monkeypatch.setenv("ROUTEOPT_OUTPUTS_DIR", str(storage_outputs))

    try:
        importlib.reload(cfg)
        importlib.reload(rn)

        assert cfg.DATABASE_PATH == storage_db
        assert cfg.ROAD_NETWORK_DIR == storage_road
        assert cfg.OUTPUTS_DIR == storage_outputs

        # Seed graph should be copied safely to mounted ROAD_NETWORK_DIR if packaged seed exists
        graph_path = rn.get_default_graph_path("kurnool_drive.graphml")
        assert graph_path.parent == storage_road
        assert graph_path.exists()

        # SQLite WAL mode and non-destructive re-init
        db = DatabaseManager(storage_db)
        with db.connection() as conn:
            mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
            assert str(mode).lower() == "wal"

        db.set_config("custom_persistence_check", "ok")
        db_reopened = DatabaseManager(storage_db)
        assert db_reopened.get_config()["custom_persistence_check"] == "ok"
    finally:
        monkeypatch.delenv("ROUTEOPT_DATABASE_PATH", raising=False)
        monkeypatch.delenv("ROUTEOPT_ROAD_NETWORK_DIR", raising=False)
        monkeypatch.delenv("ROUTEOPT_OUTPUTS_DIR", raising=False)
        importlib.reload(cfg)
        importlib.reload(rn)


def test_streamlit_cloud_config_and_temp_cache_fallback(tmp_path, monkeypatch):
    import tempfile
    import tomllib
    from pathlib import Path
    import src.distance_matrix as dm
    from src.data_loader import generate_kurnool_orders, seed_database_if_empty

    toml_path = Path(__file__).resolve().parent.parent / ".streamlit" / "config.toml"
    parsed = tomllib.loads(toml_path.read_text(encoding="utf-8"))
    server_cfg = parsed.get("server", {})
    assert server_cfg.get("headless") is True
    assert "port" not in server_cfg
    assert "address" not in server_cfg

    # Fresh DB bootstrap must create schema + seed once without overwriting existing data
    fresh_db_path = tmp_path / "fresh_cloud.db"
    db = DatabaseManager(fresh_db_path, auto_init=False)
    first_seed = seed_database_if_empty(db, order_count=100)
    assert first_seed == {"orders_seeded": 100, "vehicles_seeded": 8}
    second_seed = seed_database_if_empty(db, order_count=100)
    assert second_seed == {"orders_seeded": 0, "vehicles_seeded": 0}

    # Distance matrix cache fallback cleanly serves from temp dir if ROAD_NETWORK_DIR cannot be written
    unwritable_dir = tmp_path / "not_a_dir"
    unwritable_dir.write_text("file blocking mkdir", encoding="utf-8")
    temp_dir = tmp_path / "temp_cache"
    monkeypatch.setattr(dm, "ROAD_NETWORK_DIR", unwritable_dir)
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(temp_dir))

    orders = generate_kurnool_orders(count=5, seed=2026)
    res1 = dm.build_distance_and_time_matrix(cfg.DEFAULT_DEPOT, orders, use_disk_cache=True)
    assert res1["cache_hit"] is False
    res2 = dm.build_distance_and_time_matrix(cfg.DEFAULT_DEPOT, orders, use_disk_cache=True)
    assert res2["cache_hit"] is True

