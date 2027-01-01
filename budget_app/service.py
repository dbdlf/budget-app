"""업무 규칙. 저장소들을 묶어 가계부가 하는 일을 정의한다. input()과 print()는 쓰지 않는다."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

from . import csv_io
from .backup import create_backup
from .errors import ConflictError, NotFoundError, ValidationError
from .models import (
    Budget,
    MonthlySummary,
    RecurringRule,
    Transaction,
    TransactionDraft,
    TransactionFilter,
)
from .repositories import (
    BudgetStore,
    CategoryStore,
    RecurringStore,
    SequenceStore,
    TransactionRepository,
)
from .storage import CorruptHandler, remove_stale_temps
from .validators import (
    TxType,
    clean_text,
    parse_amount,
    parse_category_name,
    parse_date,
    parse_tags,
    parse_type,
)

DEFAULT_CATEGORIES = ("food", "transport", "rent", "shopping", "salary", "etc")

SkipHandler = Callable[[int, str], None]
"""CSV에서 건너뛴 행을 알리는 함수: (줄 번호, 이유)."""


@dataclass(frozen=True)
class InitResult:
    """시작할 때 새로 만든 것."""

    created_files: list[str]
    default_categories: bool


@dataclass(frozen=True)
class TransactionChanges:
    """수정할 값. None인 항목은 그대로 둔다."""

    date: str | None = None
    type: TxType | None = None
    category: str | None = None
    amount: int | None = None
    memo: str | None = None
    tags: tuple[str, ...] | None = None


@dataclass(frozen=True)
class ImportResult:
    imported: int
    skipped: int


@dataclass
class ApplyResult:
    """반복 내역을 한 달에 적용한 결과."""

    created: list[TransactionDraft] = field(default_factory=list)
    already_applied: list[RecurringRule] = field(default_factory=list)
    missing_category: list[RecurringRule] = field(default_factory=list)


class BudgetService:
    def __init__(self, data_dir: Path, on_corrupt: CorruptHandler | None = None) -> None:
        self.data_dir = data_dir
        self._sequences = SequenceStore(data_dir, on_corrupt)
        self._transactions = TransactionRepository(data_dir, self._sequences, on_corrupt)
        self._categories = CategoryStore(data_dir, on_corrupt)
        self._budgets = BudgetStore(data_dir, on_corrupt)
        self._recurring = RecurringStore(data_dir, self._sequences, on_corrupt)
        self._files = (
            self._transactions.file,
            self._categories.file,
            self._budgets.file,
            self._recurring.file,
            self._sequences.file,
        )

    def initialize(self) -> InitResult:
        """없는 파일을 만들고, 카테고리 파일이 비어 있으면 기본 카테고리를 넣는다."""
        for file in self._files:
            remove_stale_temps(file.path)
        created = [file.path.name for file in self._files if file.ensure()]
        needs_defaults = self._categories.file.path.stat().st_size == 0
        if needs_defaults:
            self._categories.add_many(DEFAULT_CATEGORIES)
        return InitResult(created, needs_defaults)

    # 거래

    def add_transaction(self, draft: TransactionDraft) -> Transaction:
        return self._transactions.add(replace(draft, category=self.require_category(draft.category)))

    def latest(self, limit: int) -> Iterator[Transaction]:
        return self._transactions.iter_sorted(TransactionFilter(), limit)

    def search(self, condition: TransactionFilter, limit: int | None = None) -> Iterator[Transaction]:
        return self._transactions.iter_sorted(self._checked(condition), limit)

    def update_transaction(self, tx_id: str, changes: TransactionChanges) -> Transaction:
        # 없는 id면 여기서 끝나므로 파일을 다시 쓰지 않는다.
        current = self._require_transaction(tx_id)
        category = changes.category
        updated = replace(
            current,
            date=current.date if changes.date is None else changes.date,
            type=current.type if changes.type is None else changes.type,
            category=current.category if category is None else self.require_category(category),
            amount=current.amount if changes.amount is None else changes.amount,
            memo=current.memo if changes.memo is None else changes.memo,
            tags=current.tags if changes.tags is None else changes.tags,
        )
        self._transactions.update(updated)
        return updated

    def delete_transaction(self, tx_id: str) -> Transaction:
        target = self._require_transaction(tx_id)
        self._transactions.delete(target.id)
        return target

    # 요약과 예산

    def summarize(self, month: str) -> MonthlySummary:
        """거래를 한 건씩 읽으며 더한다. 파일이 커져도 메모리는 카테고리 수만큼만 쓴다."""
        budget = self._budgets.get(month)
        summary = MonthlySummary(month, budget.amount if budget else None)
        for tx in self._transactions.iter_all():
            if tx.month == month:
                summary.add(tx)
        return summary

    def set_budget(self, budget: Budget) -> None:
        self._budgets.save(budget)

    def budgets(self) -> list[Budget]:
        return self._budgets.all()

    # 카테고리

    def categories(self) -> list[str]:
        return self._categories.names()

    def require_category(self, name: str) -> str:
        """등록된 표기를 돌려준다. 없으면 등록된 목록을 힌트로 알려 준다."""
        found = self._categories.resolve(clean_text(name))
        if found is None:
            raise NotFoundError(
                f"등록되지 않은 카테고리입니다: '{clean_text(name)}'",
                f"등록된 카테고리: {', '.join(self.categories())} (새로 만들기: category add)",
            )
        return found

    def add_category(self, name: str) -> str:
        new_name = parse_category_name(name)
        existing = self._categories.resolve(new_name)
        if existing is not None:
            raise ConflictError(
                f"이미 있는 카테고리입니다: {existing}", "category list로 목록을 확인하세요."
            )
        self._categories.add_many([new_name])
        return new_name

    def remove_category(self, name: str, replacement: str | None = None) -> int:
        """카테고리를 지우고, 대체 카테고리로 옮긴 거래·반복 내역 수를 돌려준다.

        사용 중인데 대체 카테고리가 없으면 막는다. 목록에서 지우는 일을 맨 마지막에 하므로,
        중간에 멈춰도 '목록에 없는 카테고리를 쓰는 거래'는 생기지 않고 다시 실행하면 이어진다.
        """
        target = self.require_category(name)
        new_name = None if replacement is None else self.require_category(replacement)
        if new_name == target:
            raise ValidationError(
                "지울 카테고리와 대체 카테고리가 같습니다.", "--replace-with에 다른 카테고리를 쓰세요."
            )
        moved = 0
        if new_name is not None:
            moved += self._transactions.replace_category(target, new_name)
            moved += self._recurring.replace_category(target, new_name)
        else:
            used = self._transactions.count_category(target)
            rules = self._recurring.count_category(target)
            if used or rules:
                raise ConflictError(
                    f"사용 중인 카테고리라 지울 수 없습니다: {target} (거래 {used}건, 반복 내역 {rules}건)",
                    f"옮길 곳을 정하세요: category remove --name {target} --replace-with <카테고리>",
                )
        self._categories.remove(target)
        return moved

    # 가져오기·내보내기·백업

    def import_csv(self, source: Path, on_skip: SkipHandler) -> ImportResult:
        """올바른 행만 한꺼번에 등록한다. 파일 자체를 읽다 실패하면 한 건도 등록하지 않는다."""
        registered = {name.casefold(): name for name in self.categories()}
        skipped = 0

        def drafts() -> Iterator[TransactionDraft]:
            nonlocal skipped
            for line, row in csv_io.read_rows(source):
                try:
                    yield self._draft_from_row(row, registered)
                except ValidationError as error:
                    skipped += 1
                    on_skip(line, error.message)

        imported = self._transactions.add_many(drafts())
        return ImportResult(imported, skipped)

    def export_csv(self, target: Path, condition: TransactionFilter) -> int:
        """조건에 맞는 거래를 오래된 것부터 CSV로 쓴다."""
        if target.is_dir():
            raise ValidationError(f"파일이 아니라 폴더입니다: {target}", "예: --out export.csv")
        if target.resolve() in {file.path.resolve() for file in self._files}:
            raise ConflictError(
                f"가계부 데이터 파일에는 내보낼 수 없습니다: {target}", "다른 파일 이름을 쓰세요."
            )
        found = self._transactions.iter_sorted(self._checked(condition), newest_first=False)
        return csv_io.write_transactions(target, found)

    def backup(self, now: datetime) -> Path:
        return create_backup(
            (file.path for file in self._files), self.data_dir / "backups", now
        )

    # 반복 내역

    def add_recurring(
        self,
        tx_type: TxType,
        day: int,
        amount: int,
        category: str,
        memo: str = "",
        tags: tuple[str, ...] = (),
    ) -> RecurringRule:
        registered = self.require_category(category)
        return self._recurring.add(
            lambda rule_id: RecurringRule(rule_id, tx_type, day, amount, registered, memo, tags)
        )

    def recurring_rules(self) -> list[RecurringRule]:
        return self._recurring.all()

    def remove_recurring(self, rule_id: str) -> None:
        if not self._recurring.remove(rule_id.strip().upper()):
            raise NotFoundError(
                f"없는 반복 내역입니다: '{clean_text(rule_id)}'", "recurring list로 id를 확인하세요."
            )

    def apply_recurring(self, month: str) -> ApplyResult:
        """반복 내역을 그 달 거래로 만든다. 이미 만든 것은 건너뛰어 여러 번 실행해도 안전하다."""
        applied = {tx.recurring_key for tx in self._transactions.iter_all() if tx.recurring_key}
        registered = set(self.categories())
        result = ApplyResult()
        for rule in self._recurring.all():
            if rule.key_for(month) in applied:
                result.already_applied.append(rule)
            elif rule.category not in registered:
                result.missing_category.append(rule)
            else:
                result.created.append(rule.draft_for(month))
        if result.created:
            self._transactions.add_many(result.created)
        return result

    # 내부

    def _require_transaction(self, tx_id: str) -> Transaction:
        found = self._transactions.find(tx_id.strip().upper())
        if found is None:
            raise NotFoundError(
                f"없는 데이터입니다: id='{clean_text(tx_id)}'", "list나 search로 id를 확인하세요."
            )
        return found

    def _checked(self, condition: TransactionFilter) -> TransactionFilter:
        """조건이 말이 되는지 보고, 카테고리를 등록된 표기로 맞춘다."""
        start, end = condition.date_from, condition.date_to
        if start is not None and end is not None and start > end:
            raise ValidationError(
                f"시작일이 종료일보다 늦습니다: {start} > {end}", "--from과 --to를 바꿔 보세요."
            )
        if condition.category is None:
            return condition
        return replace(condition, category=self.require_category(condition.category))

    @staticmethod
    def _draft_from_row(
        row: csv_io.CsvRow | None, registered: dict[str, str]
    ) -> TransactionDraft:
        if row is None:
            raise ValidationError("칸이 헤더보다 많습니다. 쉼표가 든 값은 큰따옴표로 감싸세요.")
        name = clean_text(row["category"])
        category = registered.get(name.casefold())
        draft_date, draft_type = parse_date(row["date"]), parse_type(row["type"])
        if category is None:
            raise ValidationError(f"등록되지 않은 카테고리입니다: '{name}'")
        return TransactionDraft(
            type=draft_type,
            date=draft_date,
            amount=parse_amount(row["amount"]),
            category=category,
            memo=clean_text(row["memo"]),
            tags=parse_tags(row["tags"]),
        )
