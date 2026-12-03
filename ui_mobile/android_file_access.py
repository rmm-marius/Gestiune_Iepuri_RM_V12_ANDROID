from pathlib import Path
import ctypes
import os
import shutil
import sys
import tempfile
import time

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QFileDialog


TEMP_ROOT = Path(tempfile.gettempdir()) / "GestiuneIepuriRM"
TEMP_ROOT.mkdir(parents=True, exist_ok=True)

MIME_BY_SUFFIX = {
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pdf": "application/pdf",
    ".db": "application/octet-stream",
    ".sqlite": "application/octet-stream",
}

STATE_IDLE = 0
STATE_PENDING = 1
STATE_SUCCESS = 2
STATE_CANCELLED = 3
STATE_FAILED = 4

_LIBRARY = None


def is_android():
    return (
        sys.platform == "android"
        or "ANDROID_ARGUMENT" in os.environ
        or "ANDROID_PRIVATE" in os.environ
    )


def _mime_for_suffix(suffix):
    return MIME_BY_SUFFIX.get(
        str(suffix or "").lower(),
        "application/octet-stream",
    )


def _load_gateway():
    global _LIBRARY

    if _LIBRARY is not None:
        return _LIBRARY

    candidates = [
        "libdocument_gateway.so",
        str(Path(__file__).resolve().parent / "libdocument_gateway.so"),
    ]

    last_error = None

    for candidate in candidates:
        try:
            library = ctypes.CDLL(candidate)
            break
        except OSError as error:
            last_error = error
    else:
        raise RuntimeError(
            "Biblioteca Android libdocument_gateway.so nu a putut fi încărcată. "
            "Verifică integrarea CMake și APK-ul."
        ) from last_error

    library.dg_open_document.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
    library.dg_open_document.restype = ctypes.c_int

    library.dg_create_document.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
    ]
    library.dg_create_document.restype = ctypes.c_int

    library.dg_state.argtypes = []
    library.dg_state.restype = ctypes.c_int

    library.dg_bytes_copied.argtypes = []
    library.dg_bytes_copied.restype = ctypes.c_longlong

    for name in (
        "dg_local_path",
        "dg_uri",
        "dg_display_name",
        "dg_error",
    ):
        function = getattr(library, name)
        function.argtypes = []
        function.restype = ctypes.c_char_p

    library.dg_clear.argtypes = []
    library.dg_clear.restype = None

    _LIBRARY = library
    return library


def _decode(value):
    if not value:
        return ""
    return value.decode("utf-8", errors="replace")


def _wait_for_result(library, timeout_seconds=300):
    loop = QEventLoop()
    timer = QTimer()
    timer.setInterval(100)
    deadline = time.monotonic() + float(timeout_seconds)
    timed_out = {"value": False}

    def poll():
        state = int(library.dg_state())

        if state in (
            STATE_SUCCESS,
            STATE_CANCELLED,
            STATE_FAILED,
        ):
            loop.quit()
            return

        if time.monotonic() >= deadline:
            timed_out["value"] = True
            loop.quit()

    timer.timeout.connect(poll)
    timer.start()
    poll()
    loop.exec()
    timer.stop()

    if timed_out["value"]:
        library.dg_clear()
        raise TimeoutError(
            "Android DocumentsUI nu a finalizat operația în intervalul permis."
        )

    state = int(library.dg_state())

    if state == STATE_CANCELLED:
        library.dg_clear()
        return None

    if state == STATE_FAILED:
        error = _decode(library.dg_error())
        library.dg_clear()
        raise OSError(error or "Operația Android SAF a eșuat.")

    if state != STATE_SUCCESS:
        library.dg_clear()
        raise OSError(f"Stare Android SAF neașteptată: {state}")

    result = {
        "path": _decode(library.dg_local_path()),
        "uri": _decode(library.dg_uri()),
        "name": _decode(library.dg_display_name()),
        "bytes": int(library.dg_bytes_copied()),
    }
    library.dg_clear()
    return result


def _android_open_document(suffix):
    library = _load_gateway()
    mime_type = _mime_for_suffix(suffix)

    started = library.dg_open_document(
        mime_type.encode("utf-8"),
        str(suffix or "").encode("utf-8"),
    )

    if started != 1:
        error = _decode(library.dg_error())
        library.dg_clear()
        raise RuntimeError(
            error or "Nu am putut porni selectorul Android pentru deschidere."
        )

    result = _wait_for_result(library)

    if result is None:
        return ""

    local_path = Path(result["path"])

    if (
        result["bytes"] <= 0
        or not local_path.is_file()
        or local_path.stat().st_size != result["bytes"]
    ):
        raise OSError(
            "Fișierul Android nu a fost copiat complet în cache-ul aplicației."
        )

    return str(local_path)


def _android_save_document(source_path, suggested_name):
    source_path = Path(source_path)

    if not source_path.is_file():
        raise FileNotFoundError(str(source_path))

    source_size = source_path.stat().st_size

    if source_size <= 0:
        raise OSError("Fișierul local are 0 bytes.")

    library = _load_gateway()
    mime_type = _mime_for_suffix(source_path.suffix)

    started = library.dg_create_document(
        str(source_path).encode("utf-8"),
        mime_type.encode("utf-8"),
        str(suggested_name).encode("utf-8"),
    )

    if started != 1:
        error = _decode(library.dg_error())
        library.dg_clear()
        raise RuntimeError(
            error or "Nu am putut porni selectorul Android pentru salvare."
        )

    result = _wait_for_result(library)

    if result is None:
        return ""

    if result["bytes"] != source_size:
        raise OSError(
            "Android a scris incomplet documentul: "
            f"{result['bytes']}/{source_size} bytes."
        )

    return result["uri"] or result["name"]


def materialize_document(value, suffix):
    value = str(value or "")

    if not value:
        return ""

    if value.startswith("content://"):
        raise OSError(
            "URI-ul content:// trebuie procesat de gateway-ul C++ înainte de Python."
        )

    return value


def open_document(
    parent,
    title,
    file_filter,
    suffix,
    defer_content_copy=False,
):
    del defer_content_copy

    if is_android():
        return _android_open_document(suffix)

    value, _ = QFileDialog.getOpenFileName(
        parent,
        title,
        "",
        file_filter,
    )
    return str(value or "")


def save_document(
    parent,
    source_path,
    title,
    file_filter,
    suggested_name,
):
    source_path = Path(source_path)

    if not source_path.is_file():
        raise FileNotFoundError(str(source_path))

    if source_path.stat().st_size <= 0:
        raise OSError("Fișierul local are 0 bytes.")

    if is_android():
        return _android_save_document(
            source_path,
            suggested_name,
        )

    value, _ = QFileDialog.getSaveFileName(
        parent,
        title,
        suggested_name,
        file_filter,
    )

    if not value:
        return ""

    destination = Path(value)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source_path, destination)
    return str(destination)


def temp_file(name):
    TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    return TEMP_ROOT / name
