"""저장이 중간에 실패하거나 파일이 깨졌을 때 데이터가 지켜지는지 본다."""

from __future__ import annotations

import errno
import inspect
import os
import time
from unittest import mock

from budget_app import storage
from budget_app.decorators import handle_errors, log_execution, measure_time
from budget_app.formatter import display_width, pad
from budget_app.models import TransactionFilter
from budget_app.repositories import SequenceStore, TransactionRepository

from .helpers import CliTestCase


class AtomicityTest(CliTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.add("2024-01-12", "expense", "transport", 20000)
        self.add("2024-01-15", "expense", "food", 15000)
        self.before = self.read("transactions.jsonl")

    def assert_untouched(self) -> None:
        self.assertEqual(self.read("transactions.jsonl"), self.before)
        self.assertEqual(list(self.data.glob(".*.tmp")), [])

    def test_failed_replace_keeps_original(self) -> None:
        with mock.patch.object(storage.os, "replace", side_effect=PermissionError(13, "x", "f")):
            self.fails("delete", "--id", "TX-000001")
            self.fails("update", "--id", "TX-000001", "--amount", "1")
        self.assert_untouched()

    def test_interrupt_while_writing_keeps_original(self) -> None:
        with mock.patch.object(storage.os, "fsync", side_effect=KeyboardInterrupt):
            self.fails("delete", "--id", "TX-000001", code=130)
        self.assert_untouched()

    def test_only_old_temp_files_are_removed_at_start(self) -> None:
        old = self.data / ".transactions.jsonl.1.tmp"
        recent = self.data / ".transactions.jsonl.2.tmp"
        for path in (old, recent):
            path.write_bytes(b"x")
        two_hours_ago = time.time() - 2 * 60 * 60
        os.utime(old, (two_hours_ago, two_hours_ago))
        self.ok("list")
        self.assertEqual((old.exists(), recent.exists()), (False, True))

    def test_failed_append_is_rolled_back(self) -> None:
        file = TransactionRepository(self.data, SequenceStore(self.data)).file
        tx = next(iter(file))
        with mock.patch.object(storage.os, "fsync", side_effect=OSError(errno.ENOSPC, "full")):
            with self.assertRaises(OSError):
                file.append(tx)
        self.assert_untouched()


class CorruptFileTest(CliTestCase):
    def test_broken_lines_are_reported_skipped_and_preserved(self) -> None:
        self.add("2024-01-12", "expense", "transport", 20000)
        path = self.data / "transactions.jsonl"
        broken = b'{"id": "TX-000002", "amo\n\xff\xfe\n[1]\n{"id": "TX-9", "amount": "x"}\n'
        path.write_bytes(path.read_bytes() + broken)
        self.add("2024-01-15", "expense", "food", 15000)
        result = self.run_cli("list")
        self.assertEqual(len(self.ids(result.out)), 2)
        self.assertEqual(result.err.count("[경고]"), 4)
        self.ok("delete", "--id", "TX-000001")
        self.assertIn(broken, path.read_bytes())

    def test_append_after_line_without_newline(self) -> None:
        self.add("2024-01-12", "expense", "transport", 20000)
        path = self.data / "transactions.jsonl"
        path.write_bytes(path.read_bytes().rstrip(b"\n"))
        self.add("2024-01-15", "expense", "food", 15000)
        self.assertEqual(len(self.ids(self.ok("list"))), 2)


class StreamingTest(CliTestCase):
    def test_rows_are_read_one_at_a_time(self) -> None:
        for day in range(1, 6):
            self.add(f"2024-01-{day:02d}", "expense", "food", day)
        repository = TransactionRepository(self.data, SequenceStore(self.data))
        rows = repository.iter_all()
        self.assertTrue(inspect.isgenerator(rows))
        with mock.patch.object(repository.file, "_parse", wraps=repository.file._parse) as parse:
            next(rows)
            self.assertEqual(parse.call_count, 1)
        rows.close()

    def test_sorted_rows_reread_only_the_selected_ones(self) -> None:
        for day in range(1, 6):
            self.add(f"2024-01-{day:02d}", "expense", "food", day)
        repository = TransactionRepository(self.data, SequenceStore(self.data))
        with mock.patch.object(repository.file, "_parse", wraps=repository.file._parse) as parse:
            latest = list(repository.iter_sorted(TransactionFilter(), limit=2))
            self.assertEqual(parse.call_count, 5 + 2)
        self.assertEqual([tx.amount for tx in latest], [5, 4])


class DecoratorTest(CliTestCase):
    def test_commands_are_logged_without_contents(self) -> None:
        self.add("2024-01-12", "expense", "food", 20000, "비밀메모")
        self.fails("delete", "--id", "TX-000099")
        log = self.read("app.log")
        self.assertIn("add 시작", log)
        self.assertIn("add 소요", log)
        self.assertIn("delete 실패 (NotFoundError)", log)
        self.assertNotIn("비밀메모", log)

    def test_unexpected_error_shows_no_traceback(self) -> None:
        with mock.patch("budget_app.service.BudgetService.latest", side_effect=RuntimeError("boom")):
            self.assertIn("RuntimeError", self.fails("list"))

    def test_decorators_keep_name_and_result(self) -> None:
        @handle_errors
        @log_execution
        @measure_time
        def sample() -> int:
            return 7

        self.assertEqual((sample.__name__, sample()), ("sample", 7))


class FormatTest(CliTestCase):
    def test_korean_takes_two_cells(self) -> None:
        self.assertEqual(display_width("점심a"), 5)
        self.assertEqual(pad("점심", 6), "점심  ")
        self.assertEqual(pad("12", 4, "right"), "  12")
        self.assertEqual(pad("넘치는글", 2), "넘치는글")

    def test_table_columns_line_up_with_korean_categories(self) -> None:
        self.ok("category", "add", "--name", "아주긴카테고리이름")
        self.add("2024-01-12", "expense", "아주긴카테고리이름", 20000)
        self.add("2024-01-13", "expense", "food", 5)
        rows = [line for line in self.ok("list").splitlines() if " | " in line]
        positions = {display_width(row[: row.rindex(" |")]) for row in rows}
        self.assertEqual(len(positions), 1, rows)
