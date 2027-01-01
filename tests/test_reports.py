from __future__ import annotations

from .helpers import CliTestCase


class SummaryAndBudgetTest(CliTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.add("2024-01-01", "income", "salary", 3000000)
        self.add("2024-01-05", "expense", "rent", 150000)
        self.add("2024-01-15", "expense", "food", 45000)
        self.add("2024-01-31", "expense", "transport", 20000)
        self.add("2024-02-01", "expense", "food", 999)

    def test_totals_and_top(self) -> None:
        out = self.ok("summary", "--month", "2024-01", "--top", "2")
        self.assertIn("총 수입: 3,000,000원", out)
        self.assertIn("총 지출: 215,000원", out)
        self.assertIn("잔액: 2,785,000원", out)
        self.assertIn("1) rent", out)
        self.assertIn("2) food", out)
        self.assertNotIn("transport", out)
        self.assertNotIn("예산", out)

    def test_month_without_data(self) -> None:
        self.assertIn("데이터 없음", self.ok("summary", "--month", "2024-03"))

    def test_budget_usage(self) -> None:
        self.ok("budget", "set", "--month", "2024-01", "--amount", "500000")
        out = self.ok("summary", "--month", "2024-01")
        self.assertIn("예산: 500,000원 (사용률 43.0%)", out)
        self.assertNotIn("[경고]", out)

    def test_over_budget_warning_after_replacing_budget(self) -> None:
        self.ok("budget", "set", "--month", "2024-01", "--amount", "500000")
        self.ok("budget", "set", "--month", "2024-01", "--amount", "200000")
        self.assertIn("15,000원 초과", self.ok("summary", "--month", "2024-01"))
        self.assertEqual(self.ok("budget", "list").count("2024-01"), 1)

    def test_rejects_bad_values(self) -> None:
        self.fails("summary", "--month", "2024-13")
        self.fails("summary", "--month", "2024-01", "--top", "0")
        self.fails("summary", code=2)
        self.fails("budget", "set", "--month", "2024-01", "--amount", "0")


class CategoryTest(CliTestCase):
    def test_add_list_remove(self) -> None:
        self.ok("category", "add", answers="cafe\n")
        self.assertIn("- cafe", self.ok("category", "list"))
        self.fails("category", "add", "--name", "CAFE")
        self.fails("category", "add", "--name", " ")
        self.ok("category", "remove", "--name", "cafe")
        self.assertNotIn("cafe", self.ok("category", "list"))
        self.fails("category", "remove", "--name", "cafe")

    def test_used_category_needs_replacement(self) -> None:
        self.add("2024-01-15", "expense", "food", 1000)
        self.ok("recurring", "add", answers="expense\n1\nfood\n500\n\n\n")
        self.assertIn("거래 1건, 반복 내역 1건", self.fails("category", "remove", "--name", "food"))
        self.fails("category", "remove", "--name", "food", "--replace-with", "nope")
        self.fails("category", "remove", "--name", "food", "--replace-with", "food")
        self.assertIn(
            "2건 옮김", self.ok("category", "remove", "--name", "food", "--replace-with", "etc")
        )
        self.assertIn("etc", self.read("transactions.jsonl"))
        self.assertIn("etc", self.read("recurring.jsonl"))
        self.assertNotIn("food", self.ok("category", "list"))


class UsageTest(CliTestCase):
    COMMANDS = (
        ["add"], ["list"], ["search"], ["summary"], ["update"], ["delete"], ["import"], ["export"],
        ["backup"], ["budget"], ["budget", "set"], ["budget", "list"], ["category"],
        ["category", "add"], ["category", "list"], ["category", "remove"], ["recurring"],
        ["recurring", "add"], ["recurring", "list"], ["recurring", "remove"], ["recurring", "apply"],
    )

    def test_every_command_has_help_and_help_creates_no_files(self) -> None:
        for command in self.COMMANDS:
            for flag in ("--help", "-help"):
                with self.subTest(command=command, flag=flag):
                    out = self.ok(*command, flag)
                    self.assertEqual(out.count("사용법:"), 1)
        self.assertFalse(self.data.exists())

    def test_usage_errors_exit_with_2(self) -> None:
        for args in ([], ["nope"], ["list", "--nope"], ["delete"], ["delete", "--id"], ["budget"]):
            with self.subTest(args=args):
                self.fails(*args, code=2)

    def test_data_dir_after_command(self) -> None:
        other = self.root / "other"
        self.ok("list", "--data-dir", str(other))
        self.assertTrue((other / "transactions.jsonl").exists())
        self.assertFalse(self.data.exists())

    def test_data_dir_that_is_a_file(self) -> None:
        self.data.write_text("x", encoding="utf-8")
        self.fails("list")
