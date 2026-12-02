from pathlib import Path
import os,sys,tempfile
def _private_root():
    base=os.environ.get('ANDROID_PRIVATE') or os.environ.get('HOME') or str(Path.home())
    p=Path(base)/'GestiuneIepuriRM';p.mkdir(parents=True,exist_ok=True);return p
def data_dir(): return _private_root()
def database_path(): return data_dir()/'rabbit_gestione.db'
def backup_dir():
    p=data_dir()/'internal_backups';p.mkdir(parents=True,exist_ok=True);return p
def export_dir():
    p=Path(tempfile.gettempdir())/'GestiuneIepuriRM'/'exports';p.mkdir(parents=True,exist_ok=True);return p
def import_dir():
    p=Path(tempfile.gettempdir())/'GestiuneIepuriRM'/'imports';p.mkdir(parents=True,exist_ok=True);return p
def log_dir():
    p=data_dir()/'logs';p.mkdir(parents=True,exist_ok=True);return p
def audit_path(): return log_dir()/'audit.log'
