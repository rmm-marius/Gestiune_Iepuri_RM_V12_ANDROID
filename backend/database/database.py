from datetime import datetime
import os, shutil, sys
from pathlib import Path
from backend.platform_paths import data_dir, backup_dir, database_path
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker
APP_VERSION='12.0'; SCHEMA_VERSION=4; APP_NAME='GestiuneCrescatorieIepuri'
SOURCE_ROOT=Path(__file__).resolve().parents[2]
DATA_DIR=data_dir(); DB_PATH=database_path()
BACKUP_DIR=backup_dir()
def _seed():
 for root in [Path(getattr(sys,'_MEIPASS',SOURCE_ROOT)),SOURCE_ROOT]:
  p=root/'data'/'rabbit_gestione.db'
  if p.exists() and p.resolve()!=DB_PATH.resolve(): return p
if not DB_PATH.exists():
 seed=_seed()
 if seed: shutil.copy2(seed,DB_PATH)
engine=create_engine(f'sqlite:///{DB_PATH}',echo=False,future=True)
SessionLocal=sessionmaker(bind=engine,autoflush=False,expire_on_commit=False); Base=declarative_base()
def _cols(conn,table): return {r[1] for r in conn.execute(text(f'PRAGMA table_info({table})'))}
def init_database():
 from backend.database.models import Rabbit,ReproductionRecord,HealthRecord,WeightRecord,FinancialRecord,HerdEvent
 Base.metadata.create_all(bind=engine)
 # Validate SQLite before any migration. A corrupt database must never be modified.
 with engine.connect() as check_conn:
  integrity=check_conn.execute(text('PRAGMA integrity_check')).scalar()
  if str(integrity).lower()!='ok': raise RuntimeError(f'Baza de date nu trece verificarea de integritate: {integrity}')
 # Safety copy before migration/version update.
 if DB_PATH.exists():
  version_backup=BACKUP_DIR/f'rabbit_gestione_pre_migration_v{SCHEMA_VERSION}_{datetime.now().strftime("%Y%m%d_%H%M%S")}.db'
  shutil.copy2(DB_PATH,version_backup)
 with engine.begin() as conn:
  conn.execute(text('CREATE TABLE IF NOT EXISTS app_schema (id INTEGER PRIMARY KEY CHECK(id=1),version INTEGER NOT NULL,app_version VARCHAR NOT NULL,updated_at VARCHAR NOT NULL)'))
  cols=_cols(conn,'rabbits')
  additions={'cage_code':'VARCHAR','tattoo':'VARCHAR','breed':'VARCHAR','color':'VARCHAR','weight_kg':'FLOAT','acquired_date':'VARCHAR','retired_date':'VARCHAR','death_date':'VARCHAR','notes':'VARCHAR','origin_litter_id':'VARCHAR','father_name_external':'VARCHAR','mother_name_external':'VARCHAR'}
  for name,typ in additions.items():
   if name not in cols: conn.execute(text(f'ALTER TABLE rabbits ADD COLUMN {name} {typ}'))
  conn.execute(text('CREATE INDEX IF NOT EXISTS ix_rabbits_father_id ON rabbits(father_id)')); conn.execute(text('CREATE INDEX IF NOT EXISTS ix_rabbits_mother_id ON rabbits(mother_id)'))
  hcols=_cols(conn,'health_records')
  if 'event_status' not in hcols: conn.execute(text("ALTER TABLE health_records ADD COLUMN event_status VARCHAR NOT NULL DEFAULT 'EFECTUAT'"))
  # RETIRED a fost eliminat; inregistrarile vechi devin ARCHIVED.
  conn.execute(text("UPDATE rabbits SET status='ARCHIVED' WHERE UPPER(TRIM(status)) IN ('RETIRED','RETRAS')"))
  rcols=_cols(conn,'reproduction_records'); radd={'notes':'VARCHAR','origin_litter_id':'VARCHAR','weaning_date':'VARCHAR','mortality':'INTEGER','transferred_males':'INTEGER','transferred_females':'INTEGER'}
  for name,typ in radd.items():
   if name not in rcols: conn.execute(text(f'ALTER TABLE reproduction_records ADD COLUMN {name} {typ}'))
  conn.execute(text("INSERT INTO app_schema(id,version,app_version,updated_at) VALUES(1,:v,:a,datetime('now')) ON CONFLICT(id) DO UPDATE SET version=:v,app_version=:a,updated_at=datetime('now')"),{'v':SCHEMA_VERSION,'a':APP_VERSION})

