from pathlib import Path
import shutil
import tempfile
import uuid

from PySide6.QtCore import QFile, QIODevice
from PySide6.QtWidgets import QFileDialog


TEMP_ROOT = Path(tempfile.gettempdir()) / "GestiuneIepuriRM"
TEMP_ROOT.mkdir(parents=True, exist_ok=True)


def is_content_uri(value):
    return str(value or "").startswith("content://")


def _write_all(device, data):
    total = 0
    size = len(data)

    while total < size:
        chunk = data.mid(total) if hasattr(data, "mid") else data[total:]
        written = device.write(chunk)

        if written is None or int(written) <= 0:
            raise OSError(
                device.errorString()
                or "Android document provider returned a zero-byte write."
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

                chunk_size = len(data)
                total_read += chunk_size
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

    destination = (
        TEMP_ROOT
        / f"open_{uuid.uuid4().hex}{suffix}"
    )

    written = copy_qt(
        value,
        destination,
    )

    if written <= 0 or not destination.is_file():
        raise OSError(
            "Documentul Android nu a putut fi copiat în spațiul privat al aplicației."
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

    return materialize_document(
        value,
        suffix,
    )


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

    value, _ = QFileDialog.getSaveFileName(
        parent,
        title,
        suggested_name,
        file_filter,
    )

    value = str(value or "")

    if not value:
        return ""

    if is_content_uri(value):
        written = copy_qt(
            source_path,
            value,
        )

        if written != source_size:
            raise OSError(
                "Documentul Android nu a fost scris complet: "
                f"{written}/{source_size} bytes."
            )
    else:
        destination = Path(value)
        destination.parent.mkdir(
            parents=True,
            exist_ok=True,
        )
        shutil.copy2(
            source_path,
            destination,
        )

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
