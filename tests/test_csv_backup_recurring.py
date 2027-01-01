from __future__ import annotations

import zipfile
from datetime import datetime

from budget_app.service import BudgetService

from .helpers import CliTestCase


class CsvTest(CliTestCase):
    def write_csv(self, text: str, encoding: str = "utf-8") -> str:
        path = self.root / "in.csv"
        path.write_bytes(text.encode(encoding))
        return str(path)

    def test_import_skips_only_bad_rows(self) -> None:
        source = self.write_csv(
            "date,type,category,amount,memo,tags\n"
            '2024-01-15,expense,food,"15,000",점심,"meal,회사"\n'
            "2024-01-16,income,salary,3000000,,\n"
            "2024-13-01,expense,food,1,,\n"
            "2024-01-17,expense,nope,1,,\n"
            "2024-01-17,expense,food,-1,,\n"
            "2024-01-17,expense,food,1,메모,a,b\n"
            "2024-01-17,expense\n"
        )
        result = self.run_cli("import", "--from", source)
        self.assertEqual(result.code, 0)
        self.assertIn("imported=2, skipped=5", result.out)
        self.assertIn("4번째 줄", result.err)
        self.assertIn("#meal #회사", self.ok("list"))

    def test_import_accepts_bom_and_optional_columns_missing(self) -> None:
        source = self.write_csv("amount,date,type,category\r\n100,2024-01-15,expense,food\r\n", "utf-8-sig")
        self.assertIn("imported=1, skipped=0", self.ok("import", "--from", source))

    def test_unreadable_csv_imports_nothing(self) -> None:
        good = "date,type,category,amount,memo\n" + "2024-01-15,expense,food,1,\n" * 3000
        self.fails("import", "--from", self.write_csv(good + "2024-01-15,expense,food,1,점심\n", "cp949"))
        self.fails("import", "--from", self.write_csv("date,type\n2024-01-15,expense\n"))
        self.fails("import", "--from", self.write_csv(""))
        self.fails("import", "--from", str(self.root / "none.csv"))
        self.assertEqual(self.read("transactions.jsonl"), "")

    def test_export_then_import_keeps_values(self) -> None:
        self.add("2024-01-20", "expense", "food", 2000, '쉼표, "따옴표"', "a,b")
        self.add("2024-01-10", "income", "salary", 1000)
        self.add("2024-02-01", "expense", "food", 3000)
        out = self.root / "out.csv"
        self.assertIn("(2 records)", self.ok("export", "--out", str(out), "--month", "2024-01"))
        self.assertEqual(
            out.read_bytes().decode("utf-8"),
            "date,type,category,amount,memo,tags\n"
            "2024-01-10,income,salary,1000,,\n"
            '2024-01-20,expense,food,2000,"쉼표, ""따옴표""","a,b"\n',
        )
        self.data = self.root / "copy"
        self.assertIn("imported=2", self.ok("import", "--from", str(out)))
        self.assertIn('쉼표, "따옴표" #a #b', self.ok("list"))

    def test_formula_like_text_is_neutralized_and_restored(self) -> None:
        memos = ["=1+1", "+1 행사", "-할인", "@회사", "'=이미 따옴표", "＝1+1", "＋1", "－1", "＠회사"]
        plain = ["'평범한 따옴표", "a=b"]
        memos += plain
        for memo in memos:
            self.add("2024-01-20", "expense", "food", 1, memo, "=x")
        original = self.read("transactions.jsonl")
        out = self.root / "out.csv"
        self.ok("export", "--out", str(out), "--month", "2024-01")
        for line, memo in zip(out.read_text(encoding="utf-8").splitlines()[1:], memos):
            written = line.split(",")[4]
            self.assertEqual(written, memo if memo in plain else f"'{memo}")
            self.assertTrue(line.endswith(",'=x"))
        self.data = self.root / "copy"
        self.ok("import", "--from", str(out))
        self.assertEqual(self.read("transactions.jsonl"), original)

    def test_export_by_period(self) -> None:
        self.add("2024-01-20", "expense", "food", 2000)
        self.add("2024-02-01", "expense", "food", 3000)
        out = str(self.root / "out.csv")
        period = ("--from", "2024-01-21", "--to", "2024-02-01")
        self.assertIn("(1 records)", self.ok("export", "--out", out, *period))

    def test_export_needs_a_period_and_protects_data_files(self) -> None:
        self.add("2024-01-20", "expense", "food", 2000)
        before = self.read("transactions.jsonl")
        self.fails("export", "--out", str(self.root / "out.csv"), code=2)
        target = str(self.data / "transactions.jsonl")
        self.fails("export", "--out", target, "--month", "2024-01")
        self.fails("export", "--out", str(self.root), "--month", "2024-01")
        self.fails("export", "--out", str(self.root / "no" / "out.csv"), "--month", "2024-01")
        self.assertEqual(self.read("transactions.jsonl"), before)


class BackupTest(CliTestCase):
    def test_backup_contains_every_data_file(self) -> None:
        self.add("2024-01-20", "expense", "food", 2000)
        self.assertRegex(self.ok("backup"), r"backup_\d{8}_\d{6}\.zip")
        (archive_path,) = (self.data / "backups").iterdir()
        with zipfile.ZipFile(archive_path) as archive:
            self.assertEqual(len(archive.namelist()), 5)
            self.assertEqual(
                archive.read("transactions.jsonl"), (self.data / "transactions.jsonl").read_bytes()
            )

    def test_backups_in_the_same_second_do_not_overwrite(self) -> None:
        service = BudgetService(self.data)
        service.initialize()
        now = datetime(2024, 1, 15, 10, 30)
        self.assertEqual(service.backup(now).name, "backup_20240115_103000.zip")
        self.assertEqual(service.backup(now).name, "backup_20240115_103000_2.zip")


class RecurringTest(CliTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.ok("recurring", "add", answers="income\n32\n25\nsalary\n3000000\n월급\n\n")
        self.ok("recurring", "add", answers="expense\n31\nrent\n500000\n월세\n고정\n")

    def test_apply_creates_once_and_uses_last_day_of_short_month(self) -> None:
        self.assertIn("created=2, skipped=0", self.ok("recurring", "apply", "--month", "2024-02"))
        out = self.ok("list")
        self.assertIn("2024-02-29", out)
        self.assertIn("2024-02-25", out)
        self.assertIn("created=0, skipped=2", self.ok("recurring", "apply", "--month", "2024-02"))
        self.assertIn("created=2", self.ok("recurring", "apply", "--month", "2024-03"))
        self.assertEqual(len(self.ids(self.ok("list"))), 4)

    def test_edited_transaction_is_not_created_again(self) -> None:
        self.ok("recurring", "apply", "--month", "2024-02")
        self.ok("update", "--id", "TX-000001", "--date", "2024-03-02", "--amount", "1")
        self.assertIn("created=0", self.ok("recurring", "apply", "--month", "2024-02"))

    def test_list_and_remove(self) -> None:
        self.assertIn("매달 25일", self.ok("recurring", "list"))
        self.ok("recurring", "remove", "--id", "rc-0002")
        self.fails("recurring", "remove", "--id", "RC-0002")
        self.assertNotIn("RC-0002", self.ok("recurring", "list"))
        # 지운 번호를 다시 쓰면 이미 만든 거래와 섞이므로 새 번호가 나와야 한다.
        self.assertIn("RC-0003", self.ok("recurring", "add", answers="expense\n1\nrent\n1\n\n\n"))

    def test_missing_category_is_reported(self) -> None:
        self.ok("category", "add", "--name", "tmp")
        path = self.data / "recurring.jsonl"
        text = path.read_text(encoding="utf-8").replace('"rent"', '"gone"')
        path.write_text(text, encoding="utf-8")
        result = self.run_cli("recurring", "apply", "--month", "2024-02")
        self.assertIn("created=1, skipped=1", result.out)
        self.assertIn("RC-0002", result.err)
