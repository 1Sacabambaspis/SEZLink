"""Database engine and session handling. Works on SQLite (default) and PostgreSQL."""
from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.schema import CreateColumn, CreateIndex
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import StaticPool

from .config import get_settings


class Base(DeclarativeBase):
    pass


def make_engine(url: str | None = None):
    url = url or get_settings().database_url
    if url.startswith("sqlite"):
        kwargs: dict = {"connect_args": {"check_same_thread": False}}
        if url in ("sqlite://", "sqlite:///:memory:"):
            kwargs["poolclass"] = StaticPool
        engine = create_engine(url, **kwargs)

        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_connection, _record):  # SQLite does not enforce foreign keys unless asked.
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine
    return create_engine(url, pool_pre_ping=True)


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def is_postgres() -> bool:
    return engine.dialect.name == "postgresql"


def ensure_schema(bind_engine=None) -> list[str]:
    """Add columns that were introduced after a database was first created.

    `Base.metadata.create_all` only creates missing tables, so a database set up that way (the default SQLite one)
    would keep its old columns and the new ones would be missing. Alembic migrations cover managed deployments;
    this covers everything else. Returns the columns it added."""
    eng = bind_engine or engine
    insp = inspect(eng)
    existing = set(insp.get_table_names())
    added: list[str] = []
    with eng.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if table.name not in existing:
                continue  # created by create_all with every column
            present = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in present:
                    continue
                ddl = str(CreateColumn(col).compile(dialect=eng.dialect)).strip()
                fks = list(col.foreign_keys)
                if fks and eng.dialect.name == "sqlite":
                    fk = fks[0]
                    ddl += f" REFERENCES {fk.column.table.name} ({fk.column.name})"
                    if fk.ondelete == "SET NULL":
                        ddl += " ON DELETE SET NULL"
                conn.exec_driver_sql(f"ALTER TABLE {table.name} ADD COLUMN {ddl}")
                for fk in fks if eng.dialect.name != "sqlite" else []:
                    on_delete = " ON DELETE SET NULL" if fk.ondelete == "SET NULL" else ""
                    conn.exec_driver_sql(
                        f"ALTER TABLE {table.name} ADD CONSTRAINT fk_{table.name}_{col.name} "
                        f"FOREIGN KEY ({col.name}) REFERENCES {fk.column.table.name} ({fk.column.name}){on_delete}"
                    )
                added.append(f"{table.name}.{col.name}")
            present_indexes = {i["name"] for i in insp.get_indexes(table.name)}
            for index in table.indexes:
                if index.name not in present_indexes:
                    conn.exec_driver_sql(str(CreateIndex(index).compile(dialect=eng.dialect)))
    # Rows that existed before provenance was recorded belong to whichever dataset they came from.
    if any(name.startswith(("sme_capabilities", "certifications", "sme_indicators", "sme_machinery")) and name.endswith(".origin") for name in added):
        with eng.begin() as conn:
            for tbl in ("sme_capabilities", "certifications", "sme_indicators", "sme_machinery"):
                conn.exec_driver_sql(
                    f"UPDATE {tbl} SET origin = 'demo_seed' WHERE sme_id IN (SELECT id FROM smes WHERE is_demo = 1)"
                )
    if "evidence_records.origin" in added:
        with eng.begin() as conn:
            conn.exec_driver_sql(
                "UPDATE evidence_records SET origin = 'demo_seed' WHERE sme_id IN (SELECT id FROM smes WHERE is_demo = 1)"
            )
    return added
