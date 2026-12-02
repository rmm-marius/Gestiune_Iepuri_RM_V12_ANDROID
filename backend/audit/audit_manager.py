from datetime import datetime
from pathlib import Path

from backend.platform_paths import audit_path


class AuditManager:
    def __init__(self, path=None):
        if path is None:
            self.path = audit_path()
        else:
            self.path = Path(path)

        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

    def log(self, message):
        timestamp = datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        )

        line = "{} | {}\n".format(
            timestamp,
            str(message),
        )

        with self.path.open(
            "a",
            encoding="utf-8",
        ) as file_handle:
            file_handle.write(line)
