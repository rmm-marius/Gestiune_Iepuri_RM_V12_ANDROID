from pathlib import Path
import datetime
import os
import sys
import traceback


APP_VERSION = "14.0"
LOG_NAME = "startup_crash_v14.txt"


def log_crash(exc):
    timestamp = datetime.datetime.now().isoformat()

    traceback_text = "".join(
        traceback.format_exception(
            type(exc),
            exc,
            exc.__traceback__,
        )
    )

    text = (
        f"\n=== V14 STARTUP CRASH {timestamp} ===\n"
        f"{traceback_text}\n"
    )

    roots = []

    android_private = os.environ.get("ANDROID_PRIVATE")

    if android_private:
        roots.append(Path(android_private))

    roots.append(Path.cwd())

    for root in roots:
        try:
            root.mkdir(
                parents=True,
                exist_ok=True,
            )

            path = root / LOG_NAME

            path.write_text(
                text,
                encoding="utf-8",
            )

            return path, text

        except Exception:
            continue

    return Path(LOG_NAME), text


def show_startup_error(text, path):
    try:
        from PySide6.QtWidgets import (
            QApplication,
            QLabel,
            QPlainTextEdit,
            QVBoxLayout,
            QWidget,
        )

        app = QApplication.instance()

        created_app = app is None

        if created_app:
            app = QApplication(sys.argv)

        window = QWidget()
        window.setWindowTitle(
            "Gestiune Iepuri RM - eroare startup"
        )

        layout = QVBoxLayout(window)

        heading = QLabel(
            "Aplicația nu a putut porni."
        )
        layout.addWidget(heading)

        box = QPlainTextEdit()
        box.setReadOnly(True)
        box.setPlainText(
            text
            + "\nLog: "
            + str(path)
        )

        layout.addWidget(box)

        window.resize(430, 820)
        window.show()

        if created_app:
            app.exec()

    except Exception:
        pass


def main():
    try:
        import app_runtime

        exit_code = app_runtime.run_app()

        if exit_code is None:
            return 0

        return int(exit_code)

    except KeyboardInterrupt:
        return 0

    except Exception as exc:
        path, text = log_crash(exc)

        print(
            text,
            file=sys.stderr,
        )

        print(
            f"Startup crash log: {path}",
            file=sys.stderr,
        )

        show_startup_error(
            text,
            path,
        )

        return 1


if __name__ == "__main__":
    sys.exit(main())
