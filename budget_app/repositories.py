"""저장소 계층. 어떤 파일에 무엇을 어떻게 넣고 찾는지만 안다(업무 규칙과 화면은 모른다)."""

from __future__ import annotations

import heapq
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import replace
from pathlib import Path

from .models import (
    Budget,
    Category,
    RecurringRule,
    Sequence,
    Transaction,
    TransactionDraft,
    TransactionFilter,
)
from .storage import CorruptHandler, JsonlFile


def _id_number(record_id: str) -> int:
    """'TX-000012' → 12. 번호가 없으면 0."""
    match = re.search(r"(\d+)$", record_id, re.ASCII)
    return int(match.group(1)) if match else 0


class SequenceStore:
    """id 번호표. sequences.jsonl"""

    def __init__(self, data_dir: Path, on_corrupt: CorruptHandler | None = None) -> None:
        self.file = JsonlFile(data_dir / "sequences.jsonl", Sequence.from_dict, on_corrupt)

    def last(self, name: str) -> int:
        return max((item.last for item in self.file if item.name == name), default=0)

    def save(self, name: str, last: int) -> None:
        updated = Sequence(name, last)
        if not self.file.rewrite(lambda item: updated if item.name == name else item):
            self.file.append(updated)


class TransactionRepository:
    """거래 저장소. transactions.jsonl"""

    def __init__(
        self, data_dir: Path, sequences: SequenceStore, on_corrupt: CorruptHandler | None = None
    ) -> None:
        self.file = JsonlFile(data_dir / "transactions.jsonl", Transaction.from_dict, on_corrupt)
        self._sequences = sequences

    def iter_all(self) -> Iterator[Transaction]:
        """저장한 순서대로 한 건씩."""
        yield from self.file

    def iter_sorted(
        self, condition: TransactionFilter, limit: int | None = None, newest_first: bool = True
    ) -> Iterator[Transaction]:
        """조건에 맞는 거래를 날짜순으로 한 건씩.

        정렬하려면 전부 알아야 하지만 거래 전체가 필요하지는 않다. 1차로 훑으며 정렬 키와
        파일 위치만 모으고, 2차로 그 위치를 찾아가 한 건씩 읽는다. limit이 있으면 1차에서도
        상위 limit개만 들고 있는다. 같은 날짜는 id 번호로 순서를 정한다.
        """
        keys = (
            (tx.date, _id_number(tx.id), offset)
            for offset, tx in self.file.scan()
            if condition.matches(tx)
        )
        if limit is None:
            ordered = sorted(keys, reverse=newest_first)
        elif newest_first:
            ordered = heapq.nlargest(limit, keys)
        else:
            ordered = heapq.nsmallest(limit, keys)
        yield from self.file.read_at(offset for _, _, offset in ordered)

    def find(self, tx_id: str) -> Transaction | None:
        return next((tx for tx in self.file if tx.id == tx_id), None)

    def add(self, draft: TransactionDraft) -> Transaction:
        number = self._last_number() + 1
        # 번호표를 먼저 쓴다. 이 뒤에 실패하면 번호 하나가 비지만, 번호가 겹치지는 않는다.
        self._sequences.save("transaction", number)
        tx = Transaction.from_draft(f"TX-{number:06d}", draft)
        self.file.append(tx)
        return tx

    def add_many(self, drafts: Iterable[TransactionDraft]) -> int:
        """여러 건을 한꺼번에. 도중에 실패하면 한 건도 저장되지 않는다."""

        def numbered() -> Iterator[Transaction]:
            number = self._last_number()
            for draft in drafts:
                number += 1
                yield Transaction.from_draft(f"TX-{number:06d}", draft)
            self._sequences.save("transaction", number)

        return self.file.append_many(numbered())

    def update(self, updated: Transaction) -> bool:
        return self.file.rewrite(lambda tx: updated if tx.id == updated.id else tx) > 0

    def delete(self, tx_id: str) -> bool:
        return self.file.rewrite(lambda tx: None if tx.id == tx_id else tx) > 0

    def count_category(self, category: str) -> int:
        return sum(1 for tx in self.file if tx.category == category)

    def replace_category(self, old: str, new: str) -> int:
        return self.file.rewrite(
            lambda tx: replace(tx, category=new) if tx.category == old else tx
        )

    def _last_number(self) -> int:
        """번호표와 실제 파일 중 큰 쪽. 번호표만 지워지거나 백업을 되돌려도 겹치지 않는다."""
        used = max((_id_number(tx.id) for tx in self.file), default=0)
        return max(used, self._sequences.last("transaction"))


class CategoryStore:
    """카테고리 목록. categories.jsonl"""

    def __init__(self, data_dir: Path, on_corrupt: CorruptHandler | None = None) -> None:
        self.file = JsonlFile(data_dir / "categories.jsonl", Category.from_dict, on_corrupt)

    def names(self) -> list[str]:
        return [category.name for category in self.file]

    def resolve(self, name: str) -> str | None:
        """등록된 표기를 찾는다. 대소문자는 가리지 않는다(FOOD → food)."""
        wanted = name.casefold()
        return next((item for item in self.names() if item.casefold() == wanted), None)

    def add_many(self, names: Iterable[str]) -> None:
        self.file.append_many(Category(name) for name in names)

    def remove(self, name: str) -> bool:
        return self.file.rewrite(lambda item: None if item.name == name else item) > 0


class BudgetStore:
    """월 예산. budgets.jsonl"""

    def __init__(self, data_dir: Path, on_corrupt: CorruptHandler | None = None) -> None:
        self.file = JsonlFile(data_dir / "budgets.jsonl", Budget.from_dict, on_corrupt)

    def all(self) -> list[Budget]:
        return sorted(self.file, key=lambda budget: budget.month)

    def get(self, month: str) -> Budget | None:
        return next((budget for budget in self.file if budget.month == month), None)

    def save(self, budget: Budget) -> None:
        """같은 달 예산이 있으면 바꾸고, 없으면 더한다."""
        if not self.file.rewrite(lambda item: budget if item.month == budget.month else item):
            self.file.append(budget)


class RecurringStore:
    """반복 내역 규칙. recurring.jsonl"""

    def __init__(
        self, data_dir: Path, sequences: SequenceStore, on_corrupt: CorruptHandler | None = None
    ) -> None:
        self.file = JsonlFile(data_dir / "recurring.jsonl", RecurringRule.from_dict, on_corrupt)
        self._sequences = sequences

    def all(self) -> list[RecurringRule]:
        return list(self.file)

    def add(self, build: Callable[[str], RecurringRule]) -> RecurringRule:
        """새 id를 정해 build(id)로 규칙을 만들고 저장한다."""
        used = max((_id_number(rule.id) for rule in self.file), default=0)
        number = max(used, self._sequences.last("recurring")) + 1
        self._sequences.save("recurring", number)
        rule = build(f"RC-{number:04d}")
        self.file.append(rule)
        return rule

    def remove(self, rule_id: str) -> bool:
        return self.file.rewrite(lambda rule: None if rule.id == rule_id else rule) > 0

    def count_category(self, category: str) -> int:
        return sum(1 for rule in self.file if rule.category == category)

    def replace_category(self, old: str, new: str) -> int:
        return self.file.rewrite(
            lambda rule: replace(rule, category=new) if rule.category == old else rule
        )
