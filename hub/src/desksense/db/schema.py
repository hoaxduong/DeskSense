"""Database schema (SQLAlchemy Core). The single source for Alembic autogenerate.

Changing anything here requires a migration: `make db-revision m="..."`, then review the
generated file. tests/test_db.py fails if this module and the migrations drift apart.

Conventions:
- Timestamps are INTEGER milliseconds since the Unix epoch, UTC (`*_ms` columns).
  Compact, index-friendly, timezone-proof. In the sqlite3 CLI:
  `datetime(ts_ms / 1000, 'unixepoch', 'localtime')`.
- Enum-like values are stored as their string value; the domain enums validate them on load,
  so adding a new kind needs no migration.
- Constraint names follow NAMING_CONVENTION so batch migrations can refer to them.
"""

from __future__ import annotations

from sqlalchemy import (
    JSON,
    BigInteger,
    Column,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
)

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

metadata = MetaData(naming_convention=NAMING_CONVENTION)

# ESP32 sensor nodes, last known status.
devices = Table(
    "devices",
    metadata,
    Column("device_id", String(64), primary_key=True),
    Column("state", String(16), nullable=False, server_default="unknown"),
    Column("fw", String(32)),
    Column("rssi", Integer),
    Column("sensors", JSON, nullable=False, server_default="{}"),
    Column("last_seen_ms", BigInteger),
)

# Time series of validated sensor readings (NULL = missing/invalid value).
telemetry = Table(
    "telemetry",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column(
        "device_id",
        String(64),
        ForeignKey("devices.device_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("ts_ms", BigInteger, nullable=False),
    Column("co2_ppm", Float),
    Column("pm25_ugm3", Float),
    Column("lux", Float),
    Column("temp_c", Float),
    Column("rh", Float),
    Index(None, "ts_ms"),
    Index(None, "device_id", "ts_ms"),
)

# Every reminder ever shown and how it ended (active/done/snoozed/dismissed/cleared).
reminders = Table(
    "reminders",
    metadata,
    Column("id", String(32), primary_key=True),
    Column("kind", String(32), nullable=False),
    Column("priority", Integer, nullable=False),
    Column("reason", Text, nullable=False),
    Column("status", String(16), nullable=False),
    Column("created_ms", BigInteger, nullable=False),
    Column("resolved_ms", BigInteger),
    Index(None, "created_ms"),
    Index(None, "status"),
)

# Append-only presence changes (source: manual now, vision later). Basis for daily stats.
presence_log = Table(
    "presence_log",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("state", String(16), nullable=False),
    Column("source", String(16), nullable=False),
    Column("since_ms", BigInteger, nullable=False),
    Index(None, "since_ms"),
)

# Small key/value documents for runtime state that must survive restarts
# (arbiter cooldowns, presence, last hydration...).
hub_state = Table(
    "hub_state",
    metadata,
    Column("key", String(64), primary_key=True),
    Column("value", JSON, nullable=False),
    Column("updated_ms", BigInteger, nullable=False),
)
