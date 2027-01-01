"""파일 입출력. JSONL을 한 줄씩 읽고, 고칠 때는 임시 파일을 만든 뒤 한 번에 교체한다."""

from __future__ import annotations

import errno
import json
import os
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, BinaryIO, Generic, Protocol, TypeVar

from .errors import ValidationError


class Record(Protocol):
    """JSONL 한 줄로 저장할 수 있는 것. to_dict()만 있으면 된다."""

    def to_dict(self) -> dict[str, Any]: ...


T = TypeVar("T", bound=Record)

STALE_TEMP_SECONDS = 60 * 60

CorruptHandler = Callable[[Path, int, str], None]
"""읽을 수 없는 줄을 만났을 때 부를 함수: (파일, 줄 번호, 이유)."""


@contextmanager
def atomic_writer(path: Path) -> Iterator[BinaryIO]:
    """같은 폴더의 임시 파일에 쓰고, 끝까지 성공했을 때만 os.replace로 교체한다.

    중간에 오류가 나거나 프로그램이 꺼져도 원본은 예전 내용 그대로다. 새 파일이 반쯤 쓰인
    상태로 보이는 순간이 없다. os.replace는 같은 디스크 안에서만 원자적이라 같은 폴더에 만든다.
    """
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with temp.open("wb") as file:
            yield file
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def remove_stale_temps(path: Path) -> None:
    """강제 종료로 남은 임시 파일을 치운다. 지금 쓰는 중일 수 있는 최근 파일은 건드리지 않는다."""
    for temp in path.parent.glob(f".{path.name}.*.tmp"):
        try:
            if time.time() - temp.stat().st_mtime > STALE_TEMP_SECONDS:
                temp.unlink()
        except OSError:
            continue  # 치우지 못해도 가계부를 쓰는 데는 지장이 없다


class JsonlFile(Generic[T]):
    """한 줄에 기록 하나씩 담는 JSONL 파일.

    읽을 수 없는 줄은 건너뛰되 on_corrupt로 알리고, 다시 쓸 때도 지우지 않고 그대로 남긴다.
    """

    def __init__(
        self,
        path: Path,
        decode: Callable[[dict[str, Any]], T],
        on_corrupt: CorruptHandler | None = None,
    ) -> None:
        self.path = path
        self._decode = decode
        self._on_corrupt = on_corrupt
        self._reported: set[int] = set()

    def ensure(self) -> bool:
        """파일이 없으면 빈 파일을 만든다. 새로 만들었으면 True."""
        if self.path.exists():
            return False
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.touch()
        return True

    def __iter__(self) -> Iterator[T]:
        for _, record in self.scan():
            yield record

    def scan(self) -> Iterator[tuple[int, T]]:
        """(줄이 시작하는 바이트 위치, 기록)을 하나씩 내보낸다. 메모리에는 늘 한 줄만 있다."""
        for offset, _, record in self._lines():
            if record is not None:
                yield offset, record

    def read_at(self, offsets: Iterable[int]) -> Iterator[T]:
        """scan()이 알려 준 위치의 기록만 골라, 받은 순서대로 읽는다."""
        with self.path.open("rb") as file:
            for offset in offsets:
                file.seek(offset)
                yield self._parse(file.readline())

    def append(self, record: T) -> None:
        """맨 끝에 한 줄을 더한다. 쓰다가 실패하면 쓰기 전 길이로 되돌린다."""
        line = self._separator() + self._dump(record)
        # 버퍼를 끄면 실패가 write에서 바로 드러나, 되돌린 뒤 남은 버퍼가 다시 쓰이지 않는다.
        with self.path.open("ab", buffering=0) as file:
            size = file.seek(0, os.SEEK_END)
            try:
                if file.write(line) != len(line):
                    raise OSError(errno.ENOSPC, "기록을 끝까지 쓰지 못했습니다", str(self.path))
                os.fsync(file.fileno())
            except OSError:
                file.truncate(size)
                raise

    def append_many(self, records: Iterable[T]) -> int:
        """여러 건을 전부 더하거나 하나도 더하지 않는다(원자적)."""
        count = 0
        with atomic_writer(self.path) as output:
            with self.path.open("rb") as source:
                while chunk := source.read(1024 * 1024):
                    output.write(chunk)
            output.write(self._separator())
            for record in records:
                output.write(self._dump(record))
                count += 1
        return count

    def rewrite(self, change: Callable[[T], T | None]) -> int:
        """모든 기록에 change를 적용해 원자적으로 교체하고, 바뀐 건수를 돌려준다.

        change가 받은 객체를 그대로 돌려주면 유지, 다른 객체면 수정, None이면 삭제다.
        """
        changed = 0
        with atomic_writer(self.path) as output:
            for _, line, record in self._lines():
                updated = change(record) if record is not None else None
                if record is None or updated is record:
                    output.write(line if line.endswith(b"\n") else line + b"\n")
                    continue
                changed += 1
                if updated is not None:
                    output.write(self._dump(updated))
        return changed

    def _lines(self) -> Iterator[tuple[int, bytes, T | None]]:
        """빈 줄을 뺀 모든 줄. 읽을 수 없는 줄은 기록 자리가 None이다."""
        offset = 0
        with self.path.open("rb") as file:
            for number, line in enumerate(file, start=1):
                if line.strip():
                    record: T | None = None
                    try:
                        record = self._parse(line)
                    except ValidationError as error:
                        self._report(number, error.message)
                    yield offset, line, record
                offset += len(line)

    def _parse(self, line: bytes) -> T:
        try:
            data = json.loads(line.decode("utf-8"))
        except (ValueError, RecursionError) as error:
            raise ValidationError("JSON 형식이 아닙니다.") from error
        if not isinstance(data, dict):
            raise ValidationError("JSON 객체가 아닙니다.")
        return self._decode(data)

    def _report(self, number: int, reason: str) -> None:
        if self._on_corrupt is not None and number not in self._reported:
            self._reported.add(number)
            self._on_corrupt(self.path, number, reason)

    def _separator(self) -> bytes:
        """마지막 줄이 줄바꿈 없이 끊겨 있으면, 새 기록이 거기 붙지 않게 줄을 바꾼다."""
        with self.path.open("rb") as file:
            if file.seek(0, os.SEEK_END) == 0:
                return b""
            file.seek(-1, os.SEEK_END)
            return b"" if file.read(1) == b"\n" else b"\n"

    @staticmethod
    def _dump(record: T) -> bytes:
        return json.dumps(record.to_dict(), ensure_ascii=False).encode("utf-8") + b"\n"
