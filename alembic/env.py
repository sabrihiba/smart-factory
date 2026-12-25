"""Configuration Alembic pour le backend Zakaria uniquement."""

from __future__ import annotations

import os
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

from alembic import context
from backend.database import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _database_url() -> str:
    return os.getenv("DATABASE_URL") or config.get_main_option("sqlalchemy.url")


def _schema() -> str | None:
    value = os.getenv("DATABASE_SCHEMA", "").strip()
    return value or None


def run_migrations_offline() -> None:
    url = _database_url()
    schema = _schema()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        version_table_schema=schema if url.startswith("postgresql") else None,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    url = _database_url()
    schema = _schema()
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = url

    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        execution_options = {}
        if schema and not url.startswith("sqlite"):
            execution_options["schema_translate_map"] = {None: schema}
        context.configure(
            connection=connection.execution_options(**execution_options),
            target_metadata=target_metadata,
            version_table_schema=schema if not url.startswith("sqlite") else None,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
