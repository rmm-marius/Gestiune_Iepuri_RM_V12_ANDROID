from datetime import datetime
import shutil
import sys
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker

from backend.platform_paths import (
    backup_dir,
    data_dir,
    database_path,
)


APP_VERSION = "12.0"
SCHEMA_VERSION = 4
APP_NAME = "GestiuneCrescatorieIepuri"

SOURCE_ROOT = Path(__file__).resolve().parents[2]

DATA_DIR = data_dir()
DB_PATH = database_path()
BACKUP_DIR = backup_dir()


def _seed():
    packaged_root = Path(
        getattr(
            sys,
            "_MEIPASS",
            SOURCE_ROOT,
        )
    )

    roots = [
        packaged_root,
        SOURCE_ROOT,
    ]

    for root in roots:
        candidate = (
            root
            / "data"
            / "rabbit_gestione.db"
        )

        if (
            candidate.exists()
            and candidate.resolve()
            != DB_PATH.resolve()
        ):
            return candidate

    return None


DB_PATH.parent.mkdir(
    parents=True,
    exist_ok=True,
)

BACKUP_DIR.mkdir(
    parents=True,
    exist_ok=True,
)


if not DB_PATH.exists():
    seed_path = _seed()

    if seed_path is not None:
        shutil.copy2(
            seed_path,
            DB_PATH,
        )


database_url = "sqlite:///{}".format(
    DB_PATH
)

engine = create_engine(
    database_url,
    echo=False,
    future=True,
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False,
)

Base = declarative_base()


def _cols(
    connection,
    table_name,
):
    statement = text(
        "PRAGMA table_info({})".format(
            table_name
        )
    )

    rows = connection.execute(
        statement
    )

    return {
        row[1]
        for row in rows
    }


def init_database():
    from backend.database.models import (
        FinancialRecord,
        HealthRecord,
        HerdEvent,
        Rabbit,
        ReproductionRecord,
        WeightRecord,
    )

    model_references = (
        Rabbit,
        ReproductionRecord,
        HealthRecord,
        WeightRecord,
        FinancialRecord,
        HerdEvent,
    )

    if not model_references:
        raise RuntimeError(
            "Modelele bazei de date "
            "nu au fost încărcate."
        )

    Base.metadata.create_all(
        bind=engine
    )

    with engine.connect() as check_connection:
        integrity = check_connection.execute(
            text(
                "PRAGMA integrity_check"
            )
        ).scalar()

        if str(integrity).lower() != "ok":
            raise RuntimeError(
                "Baza de date nu trece "
                "verificarea de integritate: "
                "{}".format(integrity)
            )

    if DB_PATH.exists():
        timestamp = datetime.now().strftime(
            "%Y%m%d_%H%M%S"
        )

        backup_name = (
            "rabbit_gestione_"
            "pre_migration_v{}_{}.db"
        ).format(
            SCHEMA_VERSION,
            timestamp,
        )

        version_backup = (
            BACKUP_DIR
            / backup_name
        )

        shutil.copy2(
            DB_PATH,
            version_backup,
        )

    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE IF NOT EXISTS "
                "app_schema ("
                "id INTEGER PRIMARY KEY "
                "CHECK(id=1), "
                "version INTEGER NOT NULL, "
                "app_version VARCHAR NOT NULL, "
                "updated_at VARCHAR NOT NULL"
                ")"
            )
        )

        rabbit_columns = _cols(
            connection,
            "rabbits",
        )

        rabbit_additions = {
            "cage_code": "VARCHAR",
            "tattoo": "VARCHAR",
            "breed": "VARCHAR",
            "color": "VARCHAR",
            "weight_kg": "FLOAT",
            "acquired_date": "VARCHAR",
            "retired_date": "VARCHAR",
            "death_date": "VARCHAR",
            "notes": "VARCHAR",
            "origin_litter_id": "VARCHAR",
            "father_name_external": "VARCHAR",
            "mother_name_external": "VARCHAR",
        }

        for column_name, column_type in (
            rabbit_additions.items()
        ):
            if column_name not in rabbit_columns:
                statement = (
                    "ALTER TABLE rabbits "
                    "ADD COLUMN {} {}"
                ).format(
                    column_name,
                    column_type,
                )

                connection.execute(
                    text(statement)
                )

        connection.execute(
            text(
                "CREATE INDEX IF NOT EXISTS "
                "ix_rabbits_father_id "
                "ON rabbits(father_id)"
            )
        )

        connection.execute(
            text(
                "CREATE INDEX IF NOT EXISTS "
                "ix_rabbits_mother_id "
                "ON rabbits(mother_id)"
            )
        )

        health_columns = _cols(
            connection,
            "health_records",
        )

        if (
            "event_status"
            not in health_columns
        ):
            connection.execute(
                text(
                    "ALTER TABLE "
                    "health_records "
                    "ADD COLUMN event_status "
                    "VARCHAR NOT NULL "
                    "DEFAULT 'EFECTUAT'"
                )
            )

        connection.execute(
            text(
                "UPDATE rabbits "
                "SET status='ARCHIVED' "
                "WHERE UPPER(TRIM(status)) "
                "IN ('RETIRED','RETRAS')"
            )
        )

        reproduction_columns = _cols(
            connection,
            "reproduction_records",
        )

        reproduction_additions = {
            "notes": "VARCHAR",
            "origin_litter_id": "VARCHAR",
            "weaning_date": "VARCHAR",
            "mortality": "INTEGER",
            "transferred_males": "INTEGER",
            "transferred_females": "INTEGER",
        }

        for column_name, column_type in (
            reproduction_additions.items()
        ):
            if (
                column_name
                not in reproduction_columns
            ):
                statement = (
                    "ALTER TABLE "
                    "reproduction_records "
                    "ADD COLUMN {} {}"
                ).format(
                    column_name,
                    column_type,
                )

                connection.execute(
                    text(statement)
                )

        schema_statement = text(
            "INSERT INTO app_schema("
            "id, "
            "version, "
            "app_version, "
            "updated_at"
            ") "
            "VALUES("
            "1, "
            ":version, "
            ":app_version, "
            "datetime('now')"
            ") "
            "ON CONFLICT(id) "
            "DO UPDATE SET "
            "version=:version, "
            "app_version=:app_version, "
            "updated_at=datetime('now')"
        )

        connection.execute(
            schema_statement,
            {
                "version": SCHEMA_VERSION,
                "app_version": APP_VERSION,
            },
        )
