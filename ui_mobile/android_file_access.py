from pathlib import Path
import os
import shutil
import sys
import tempfile
import time
import uuid

from PySide6.QtCore import QCoreApplication, QEventLoop, QFile, QIODevice, QTimer
from PySide6.QtWidgets import QFileDialog


TEMP_ROOT = Path(tempfile.gettempdir()) / "GestiuneIepuriRM"
TEMP_ROOT.mkdir(parents=True, exist_ok=True)

ANDROID_BRIDGE_CLASS = (
    "org.qtproject.example.gestiuneiepuri.AndroidDocumentBridge"
)

MIME_BY_SUFFIX = {
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pdf": "application/pdf",
    ".db": "application/octet-stream",
    ".sqlite": "application/octet-stream",
}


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


def _get_bridge():
    try:
        from jnius import autoclass
    except Exception as error:
        raise RuntimeError(
            "Bridge-ul Android SAF necesită pyjnius în APK. "
            "Adaugă pyjnius în requirements-ul python-for-android."
        ) from error

    try:
        bridge = autoclass(ANDROID_BRIDGE_CLASS)
    except Exception as error:
        raise RuntimeError(
            "AndroidDocumentBridge.java nu este disponibil în APK "
            f"sub numele {ANDROID_BRIDGE_CLASS}."
        ) from error

    if not bridge.isBridgeAvailable():
        raise RuntimeError(
            "Activitatea AndroidDocumentBridge nu este activă. "
            "AndroidManifest.xml trebuie să folosească această activitate."
        )

    return bridge


def _wait_for_bridge(bridge, timeout_seconds=300):
    deadline = time.monotonic() + float(timeout_seconds)
    loop = QEventLoop()
    timer = QTimer()
    timer.setInterval(100)

    state = {
        "timed_out": False,
    }

    def poll():
        if bridge.isCompleted():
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
        bridge.clearResult()
        raise TimeoutError(
            "Android DocumentsUI nu a finalizat operația în intervalul permis."
        )

    if bridge.wasCancelled():
        bridge.clearResult()
        return None

    error_text = str(bridge.getErrorMessage() or "")

    if error_text:
        bridge.clearResult()
        raise OSError(error_text)

    result = {
        "path": str(bridge.getResultPath() or ""),
        "uri": str(bridge.getResultUri() or ""),
        "name": str(bridge.getResultName() or ""),
        "bytes": int(bridge.getBytesCopied() or 0),
    }

    bridge.clearResult()
    return result


def _android_open_document(suffix, timeout_seconds=300):
    bridge = _get_bridge()
    mime_type = mime_for_suffix(suffix)

    if not bridge.requestOpenDocument(
        mime_type,
        str(suffix or ""),
    ):
        raise RuntimeError(
            "AndroidDocumentBridge nu a putut porni ACTION_OPEN_DOCUMENT."
        )

    result = _wait_for_bridge(
        bridge,
        timeout_seconds=timeout_seconds,
    )

    if result is None:
        return ""

    local_path = Path(result["path"])
    copied_bytes = result["bytes"]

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

    bridge = _get_bridge()
    mime_type = mime_for_suffix(suffix)

    if not bridge.requestCreateDocument(
        str(source_path),
        mime_type,
        str(suggested_name),
    ):
        raise RuntimeError(
            "AndroidDocumentBridge nu a putut porni ACTION_CREATE_DOCUMENT."
        )

    result = _wait_for_bridge(
        bridge,
        timeout_seconds=timeout_seconds,
    )

    if result is None:
        return ""

    if result["bytes"] != source_size:
        raise OSError(
            "Android a scris incomplet documentul: "
            f"{result['bytes']}/{source_size} bytes."
        )

    return result["uri"] or result["path"]


def _write_all(device, data):
    total = 0
    size = len(data)

    while total < size:
        chunk = data.mid(total) if hasattr(data, "mid") else data[total:]
        written = device.write(chunk)

        if written is None or int(written) <= 0:
            raise OSError(
                device.errorString()
                or "Document provider returned a zero-byte write."
            )

        total += int(written)

    return total


def copy_qt(source, destination):
    source_file = QFile(str(source))
    destination_file = QFile(str(destination))

    if not source_file.open(QIODevice.OpenModeFlag.ReadOnly):
        raise OSError(
            source_file.errorString()
            or f"Nu pot deschide sursa: {source}"
        )

    total_read = 0
    total_written = 0

    try:
        if not destination_file.open(
            QIODevice.OpenModeFlag.WriteOnly
            | QIODevice.OpenModeFlag.Truncate
        ):
            raise OSError(
                destination_file.errorString()
                or f"Nu pot deschide destinația: {destination}"
            )

        try:
            while True:
                data = source_file.read(256 * 1024)

                if not data:
                    break

                total_read += len(data)
                total_written += _write_all(
                    destination_file,
                    data,
                )

            if not destination_file.flush():
                raise OSError(
                    destination_file.errorString()
                    or "Nu am putut finaliza scrierea documentului."
                )

        finally:
            destination_file.close()

    finally:
        source_file.close()

    if total_read <= 0:
        raise OSError(
            "Fișierul sursă are 0 bytes. Operația a fost oprită."
        )

    if total_written != total_read:
        raise OSError(
            "Copiere incompletă: "
            f"citiți {total_read} bytes, scriși {total_written} bytes."
        )

    return total_written


def materialize_document(value, suffix):
    value = str(value or "")

    if not value:
        return ""

    if not is_content_uri(value):
        return value

    TEMP_ROOT.mkdir(
        parents=True,
        exist_ok=True,
    )

    destination = TEMP_ROOT / f"open_{uuid.uuid4().hex}{suffix}"
    written = copy_qt(value, destination)

    if written <= 0 or not destination.is_file():
        raise OSError(
            "Documentul Android nu a putut fi copiat în spațiul privat."
        )

    if destination.stat().st_size != written:
        raise OSError(
            "Dimensiunea documentului copiat nu corespunde cu datele citite."
        )

    return str(destination)


def open_document(
    parent,
    title,
    file_filter,
    suffix,
    defer_content_copy=False,
):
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

    if defer_content_copy and is_content_uri(value):
        return value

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

    suffix = source_path.suffix

    if is_android():
        return _android_save_document(
            source_path,
            suggested_name,
            suffix,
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
