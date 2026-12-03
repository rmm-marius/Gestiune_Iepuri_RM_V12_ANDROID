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

GATEWAY_NAME = "libdocument_gateway.so"

MIME_BY_SUFFIX = {
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pdf": "application/pdf",
    ".db": "application/octet-stream",
    ".sqlite": "application/octet-stream",
}

_STATE_IDLE = 0
_STATE_PENDING = 1
_STATE_SUCCESS = 2
_STATE_CANCELLED = 3
_STATE_FAILED = 4

_gateway = None


def is_android():
    return (
        sys.platform == "android"
        or "ANDROID_ARGUMENT" in os.environ
        or "ANDROID_PRIVATE" in os.environ
    )


def is_content_uri(value):
    return str(value or "").startswith("content://")


def mime_for_suffix(suffix):
    return MIME_BY_SUFFIX.get(
        str(suffix or "").lower(),
        "application/octet-stream",
    )


def _decode(value):
    if not value:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _gateway_candidates():
    candidates = []

    android_argument = os.environ.get("ANDROID_ARGUMENT")
    android_private = os.environ.get("ANDROID_PRIVATE")

    for root in (android_argument, android_private):
        if root:
            base = Path(root)
            candidates.extend(
                [
                    base / GATEWAY_NAME,
                    base / "lib" / GATEWAY_NAME,
                    base / "lib" / "arm64-v8a" / GATEWAY_NAME,
                ]
            )

    candidates.extend(
        [
            Path(GATEWAY_NAME),
            Path("/data/data") / GATEWAY_NAME,
        ]
    )

    unique = []
    seen = set()
    for candidate in candidates:
        value = str(candidate)
        if value not in seen:
            seen.add(value)
            unique.append(candidate)
    return unique


def _configure_gateway(library):
    library.dg_open_document.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
    ]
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
    library.dg_bytes_copied.restype = ctypes.c_int64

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

    return library


def _get_gateway():
    global _gateway

    if _gateway is not None:
        return _gateway

    errors = []

    # Android's dynamic linker can resolve an APK-packaged shared library by
    # SONAME. This is the preferred path.
    try:
        _gateway = _configure_gateway(
            ctypes.CDLL(GATEWAY_NAME, mode=ctypes.RTLD_GLOBAL)
        )
        return _gateway
    except OSError as error:
        errors.append(f"{GATEWAY_NAME}: {error}")

    for candidate in _gateway_candidates():
        try:
            if candidate.is_file():
                _gateway = _configure_gateway(
                    ctypes.CDLL(
                        str(candidate),
                        mode=ctypes.RTLD_GLOBAL,
                    )
                )
                return _gateway
        except OSError as error:
            errors.append(f"{candidate}: {error}")

    raise RuntimeError(
        "Native Qt document gateway nu a putut fi încărcat. "
        "Verifică dacă libdocument_gateway.so este inclus în "
        "lib/arm64-v8a din APK.\n"
        + "\n".join(errors[-5:])
    )


def _gateway_result(gateway):
    return {
        "state": int(gateway.dg_state()),
        "bytes": int(gateway.dg_bytes_copied()),
        "path": _decode(gateway.dg_local_path()),
        "uri": _decode(gateway.dg_uri()),
        "name": _decode(gateway.dg_display_name()),
        "error": _decode(gateway.dg_error()),
    }


def _wait_for_gateway(gateway, timeout_seconds=300):
    deadline = time.monotonic() + float(timeout_seconds)
    loop = QEventLoop()
    timer = QTimer()
    timer.setInterval(100)

    state = {"timed_out": False}

    def poll():
        current = int(gateway.dg_state())
        if current in (
            _STATE_SUCCESS,
            _STATE_CANCELLED,
            _STATE_FAILED,
        ):
            loop.quit()
            return

        if time.monotonic() >= deadline:
            state["timed_out"] = True
            loop.quit()

    timer.timeout.connect(poll)
    timer.start()
    poll()
    loop.exec()
    timer.stop()

    if state["timed_out"]:
        gateway.dg_clear()
        raise TimeoutError(
            "Android DocumentsUI nu a finalizat operația în intervalul permis."
        )

    result = _gateway_result(gateway)
    gateway.dg_clear()

    if result["state"] == _STATE_CANCELLED:
        return None

    if result["state"] == _STATE_FAILED:
        raise OSError(
            result["error"]
            or "Native Qt document gateway a raportat o eroare necunoscută."
        )

    if result["state"] != _STATE_SUCCESS:
        raise OSError(
            f"Stare neașteptată returnată de document gateway: {result['state']}"
        )

    return result


def _android_open_document(suffix, timeout_seconds=300):
    gateway = _get_gateway()
    gateway.dg_clear()

    launched = gateway.dg_open_document(
        mime_for_suffix(suffix).encode("utf-8"),
        str(suffix or "").encode("utf-8"),
    )

    if int(launched) != 1:
        result = _gateway_result(gateway)
        gateway.dg_clear()
        raise RuntimeError(
            result["error"]
            or "Native Qt gateway nu a putut porni ACTION_OPEN_DOCUMENT."
        )

    result = _wait_for_gateway(
        gateway,
        timeout_seconds=timeout_seconds,
    )

    if result is None:
        return ""

    local_path = Path(result["path"])
    copied_bytes = int(result["bytes"])

    if (
        copied_bytes <= 0
        or not local_path.is_file()
        or local_path.stat().st_size != copied_bytes
    ):
        raise OSError(
            "Documentul Android nu a fost copiat complet în spațiul privat "
            "al aplicației."
        )

    return str(local_path)


def _android_save_document(
    source_path,
    suggested_name,
    suffix,
    timeout_seconds=300,
):
    source_path = Path(source_path)

    if not source_path.is_file():
        raise OSError(
            f"Fișierul local de export nu există: {source_path}"
        )

    source_size = source_path.stat().st_size
    if source_size <= 0:
        raise OSError(
            "Fișierul local de export are 0 bytes. Salvarea este oprită."
        )

    gateway = _get_gateway()
    gateway.dg_clear()

    launched = gateway.dg_create_document(
        str(source_path).encode("utf-8"),
        mime_for_suffix(suffix).encode("utf-8"),
        str(suggested_name).encode("utf-8"),
    )

    if int(launched) != 1:
        result = _gateway_result(gateway)
        gateway.dg_clear()
        raise RuntimeError(
            result["error"]
            or "Native Qt gateway nu a putut porni ACTION_CREATE_DOCUMENT."
        )

    result = _wait_for_gateway(
        gateway,
        timeout_seconds=timeout_seconds,
    )

    if result is None:
        return ""

    if int(result["bytes"]) != source_size:
        raise OSError(
            "Android a scris incomplet documentul: "
            f"{result['bytes']}/{source_size} bytes."
        )

    return result["uri"] or result["path"]


def materialize_document(value, suffix):
    value = str(value or "")
    if not value:
        return ""

    if is_content_uri(value):
        raise OSError(
            "Aplicația a primit un URI Android nematerializat. "
            "Native Qt Gateway trebuie să returneze o cale locală."
        )

    path = Path(value)
    if not path.is_file():
        raise OSError(
            f"Fișierul selectat nu este disponibil local: {value}"
        )

    return str(path)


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

    value = str(value or "")
    if not value:
        return ""

    return materialize_document(value, suffix)


def save_document(
    parent,
    source_path,
    title,
    file_filter,
    suggested_name,
):
    source_path = Path(source_path)

    if not source_path.is_file():
        raise OSError(
            f"Fișierul de export nu există: {source_path}"
        )

    source_size = source_path.stat().st_size
    if source_size <= 0:
        raise OSError(
            "Fișierul generat are 0 bytes. Salvarea a fost oprită."
        )

    if is_android():
        return _android_save_document(
            source_path,
            suggested_name,
            source_path.suffix,
        )

    value, _ = QFileDialog.getSaveFileName(
        parent,
        title,
        suggested_name,
        file_filter,
    )

    value = str(value or "")
    if not value:
        return ""

    destination = Path(value)
    destination.parent.mkdir(
        parents=True,
        exist_ok=True,
    )
    shutil.copy2(source_path, destination)

    if (
        not destination.is_file()
        or destination.stat().st_size != source_size
    ):
        raise OSError(
            "Fișierul exportat nu a fost copiat complet."
        )

    return value


def temp_file(name):
    TEMP_ROOT.mkdir(
        parents=True,
        exist_ok=True,
    )
    return TEMP_ROOT / name
