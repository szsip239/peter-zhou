#!/usr/bin/env python3
"""Stage, validate, and atomically promote related generated assets."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import tempfile
from typing import Callable, Union

from json_store import atomic_write_bytes, atomic_write_text, fsync_directory
from validate_record import ValidationError


AssetContent = Union[str, bytes]


def publish_directory(
    destination: Path,
    files: dict[str, AssetContent],
    validator: Callable[[Path], None],
) -> None:
    destination = destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(
        tempfile.mkdtemp(
            prefix=f".{destination.name}.incoming.",
            dir=destination.parent,
        )
    )
    backup = destination.with_name(f".{destination.name}.previous")
    promoted = False
    try:
        for relative_ref, content in files.items():
            relative = Path(relative_ref)
            if relative.is_absolute() or ".." in relative.parts:
                raise ValidationError("published asset refs must stay inside the staged directory")
            target = stage / relative
            if isinstance(content, bytes):
                atomic_write_bytes(target, content)
            else:
                atomic_write_text(target, content)
        validator(stage)
        if backup.exists():
            shutil.rmtree(backup)
        if destination.exists():
            os.replace(destination, backup)
        os.replace(stage, destination)
        promoted = True
        fsync_directory(destination.parent)
        if backup.exists():
            shutil.rmtree(backup)
    except Exception:
        if promoted and destination.exists():
            shutil.rmtree(destination)
        if backup.exists() and not destination.exists():
            os.replace(backup, destination)
        raise
    finally:
        if stage.exists():
            shutil.rmtree(stage)
        if backup.exists() and destination.exists():
            shutil.rmtree(backup)
