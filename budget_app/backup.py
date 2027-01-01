"""백업. 데이터 파일을 타임스탬프가 붙은 zip 하나로 묶는다."""

from __future__ import annotations

import zipfile
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from .storage import atomic_writer


def create_backup(files: Iterable[Path], backup_dir: Path, now: datetime) -> Path:
    """backup_20240115_103000.zip을 만든다. 같은 초에 또 만들면 뒤에 _2, _3을 붙인다."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    stem = f"backup_{now:%Y%m%d_%H%M%S}"
    target = backup_dir / f"{stem}.zip"
    number = 2
    while target.exists():
        target = backup_dir / f"{stem}_{number}.zip"
        number += 1
    with atomic_writer(target) as output:
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            for file in files:
                archive.write(file, file.name)
    return target
