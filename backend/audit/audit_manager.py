import os
from pathlib import Path
from backend.platform_paths import audit_path
from datetime import datetime

class AuditManager:
    def __init__(self, path=None):
        self.path = Path(path) if path else audit_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
    def log(self, message):
        with self.path.open('a', encoding='utf-8') as f:
            f.write(f'{datetime.now():%Y-%m-%d %H:%M:%S} | {message}\n')

