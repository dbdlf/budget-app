"""가져오기·내보내기용 CSV. 열 이름과 순서는 이 파일에서만 정한다."""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable, Iterator
from pathlib import Path

from .errors import ValidationError
from .models import Transaction
from .storage import atomic_writer

COLUMNS = ("date", "type", "category", "amount", "memo", "tags")
REQUIRED_COLUMNS = COLUMNS[:4]

CsvRow = dict[str, str]

# 엑셀이 수식으로 실행하는 시작 글자. 한국어·일본어 환경에서는 전각 기호도 수식이 될 수 있다. 이미 작은따옴표가 붙은 값도 함께 잡아야 원래대로 되돌릴 수 있다.
_FORMULA_RE = re.compile(r"'*\s*[=+\-@＝＋－＠]")


def _escape_formula(value: str) -> str:
    """'=1+1' 같은 글이 엑셀에서 수식으로 실행되지 않게 앞에 작은따옴표를 붙인다."""
    return f"'{value}" if _FORMULA_RE.match(value) else value


def _unescape_formula(value: str) -> str:
    """_escape_formula가 붙인 작은따옴표 하나를 뗀다. 그 밖의 작은따옴표는 그대로 둔다."""
    return value[1:] if value.startswith("'") and _FORMULA_RE.match(value) else value


def read_rows(path: Path) -> Iterator[tuple[int, CsvRow | None]]:
    """(줄 번호, 행)을 하나씩 내보낸다. 칸 수가 헤더보다 많은 행은 None으로 알린다.

    utf-8-sig로 열어 엑셀이 붙이는 BOM이 있어도, 없어도 읽는다.
    """
    try:
        with path.open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            header = [name.strip().lower() for name in reader.fieldnames or []]
            missing = [name for name in REQUIRED_COLUMNS if name not in header]
            if missing:
                raise ValidationError(
                    f"CSV 헤더에 필수 열이 없습니다: {', '.join(missing)}",
                    f"첫 줄을 이렇게 쓰세요: {','.join(COLUMNS)}",
                )
            reader.fieldnames = header
            for row in reader:
                # DictReader는 남는 칸을 None 키에 모으고, 모자란 칸은 None 값으로 채운다.
                if None in row:
                    yield reader.line_num, None
                else:
                    values = {name: row.get(name) or "" for name in COLUMNS}
                    for name in ("category", "memo", "tags"):
                        values[name] = _unescape_formula(values[name])
                    yield reader.line_num, values
    except UnicodeDecodeError as error:
        raise ValidationError(
            f"UTF-8로 읽을 수 없는 CSV입니다: {path}",
            "엑셀이면 'CSV UTF-8(쉼표로 분리)' 형식으로 다시 저장하세요.",
        ) from error
    except csv.Error as error:
        raise ValidationError(
            f"CSV 형식이 깨져 있습니다: {error}", "따옴표가 짝이 맞는지 확인하세요."
        ) from error


def write_transactions(path: Path, transactions: Iterable[Transaction]) -> int:
    """거래를 한 건씩 CSV로 쓴다. 끝까지 성공했을 때만 파일이 생기거나 바뀐다."""
    count = 0
    with atomic_writer(path) as binary:
        text = io.TextIOWrapper(binary, encoding="utf-8", newline="")
        writer = csv.writer(text, lineterminator="\n")
        writer.writerow(COLUMNS)
        for tx in transactions:
            category, memo, tags = map(_escape_formula, (tx.category, tx.memo, ",".join(tx.tags)))
            writer.writerow((tx.date, tx.type, category, tx.amount, memo, tags))
            count += 1
        # detach하지 않으면 TextIOWrapper가 정리될 때 atomic_writer의 파일까지 닫는다.
        text.detach()
    return count
