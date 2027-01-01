from __future__ import annotations

import json

from .helpers import CliTestCase


class AddTest(CliTestCase):
    def test_first_run_creates_files_and_default_categories(self) -> None:
        result = self.run_cli("list")
        self.assertEqual(result.code, 0)
        self.assertIn("저장된 거래가 없습니다", result.out)
        self.assertIn("food", result.err)
        for name in ("transactions", "categories", "budgets", "recurring", "sequences"):
            self.assertTrue((self.data / f"{name}.jsonl").exists(), name)

    def test_saves_all_fields(self) -> None:
        tx_id = self.add("2024-01-15", "expense", "food", 15000, "점심", "meal, #회사, MEAL")
        self.assertEqual(tx_id, "TX-000001")
        self.assertEqual(
            json.loads(self.read("transactions.jsonl")),
            {
                "id": "TX-000001",
                "type": "expense",
                "date": "2024-01-15",
                "amount": 15000,
                "category": "food",
                "memo": "점심",
                "tags": ["meal", "회사"],
            },
        )

    def test_asks_again_after_each_invalid_value(self) -> None:
        answers = (
            "2024-13-40\n2024-02-30\n20240115\n2024-01-15\n"  # 날짜
            "exp\nEXPENSE\n"  # 타입
            "nope\nn\nFood\n"  # 카테고리: 없는 이름 → 등록 안 함 → 다시 입력
            "-5\n0\nabc\n1,5\n9999999999999\n15,000\n"  # 금액
            "\n\n"
        )
        result = self.run_cli("add", answers=answers)
        self.assertEqual(result.code, 0, result.err)
        self.assertEqual(result.err.count("[오류]"), 10)
        saved = json.loads(self.read("transactions.jsonl"))
        self.assertEqual((saved["category"], saved["amount"]), ("food", 15000))

    def test_can_register_category_while_adding(self) -> None:
        self.ok("add", answers="2024-01-15\nexpense\n카페\ny\n4500\n\n\n")
        self.assertIn("- 카페", self.ok("category", "list"))

    def test_closed_input_saves_nothing(self) -> None:
        self.fails("add", answers="2024-01-15\nexpense\n")
        self.assertEqual(self.read("transactions.jsonl"), "")

    def test_memo_control_characters_do_not_break_the_table(self) -> None:
        self.add("2024-01-15", "expense", "food", 1, "a\tb\x1b[31mc")
        self.assertIn("a b [31mc", self.ok("list"))


class ListAndSearchTest(CliTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.add("2024-01-12", "expense", "transport", 20000, "택시")  # TX-000001
        self.add("2024-01-15", "expense", "food", 15000, "Lunch 점심", "meal")  # TX-000002
        self.add("2024-01-14", "income", "salary", 3000000)  # TX-000003
        self.add("2024-01-15", "expense", "food", 9000, "저녁", "meal,친구")  # TX-000004

    def test_list_is_newest_first_by_date_then_id(self) -> None:
        self.assertEqual(
            self.ids(self.ok("list")), ["TX-000004", "TX-000002", "TX-000003", "TX-000001"]
        )

    def test_list_limit(self) -> None:
        self.assertEqual(self.ids(self.ok("list", "--limit", "2")), ["TX-000004", "TX-000002"])
        for wrong in ("0", "-1", "abc"):
            self.fails("list", "--limit", wrong)

    def test_single_dash_options_work_too(self) -> None:
        self.assertEqual(self.ids(self.ok("list", "-limit", "1")), ["TX-000004"])
        self.assertEqual(self.ids(self.ok("search", "-from=2024-01-15", "-tag", "친구")), ["TX-000004"])

    def test_each_search_condition(self) -> None:
        cases = {
            ("--from", "2024-01-14"): ["TX-000004", "TX-000002", "TX-000003"],
            ("--to", "2024-01-14"): ["TX-000003", "TX-000001"],
            ("--from", "2024-01-14", "--to", "2024-01-14"): ["TX-000003"],
            ("--category", "FOOD"): ["TX-000004", "TX-000002"],
            ("--type", "income"): ["TX-000003"],
            ("-q", "lunch"): ["TX-000002"],
            ("--tag", "친구"): ["TX-000004"],
            ("--category", "food", "-q", "저녁", "--tag", "meal"): ["TX-000004"],
            ("--category", "food", "--limit", "1"): ["TX-000004"],
        }
        for options, expected in cases.items():
            with self.subTest(options=options):
                self.assertEqual(self.ids(self.ok("search", *options)), expected)

    def test_search_without_match(self) -> None:
        self.assertIn("조건에 맞는 거래가 없습니다", self.ok("search", "-q", "없는말"))

    def test_search_rejects_bad_conditions(self) -> None:
        self.fails("search", "--from", "2024-02-01", "--to", "2024-01-01")
        self.fails("search", "--from", "2024/01/01")
        self.fails("search", "--type", "etc")
        self.fails("search", "--category", "nope")


class UpdateAndDeleteTest(CliTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.add("2024-01-12", "expense", "transport", 20000, "택시", "야근")
        self.add("2024-01-15", "expense", "food", 15000, "점심")

    def test_update_changes_only_given_fields(self) -> None:
        self.ok("update", "--id", "tx-000001", "--amount", "18000", "--memo", "버스")
        saved = json.loads(self.read("transactions.jsonl").splitlines()[0])
        self.assertEqual((saved["amount"], saved["memo"]), (18000, "버스"))
        self.assertEqual((saved["date"], saved["tags"]), ("2024-01-12", ["야근"]))

    def test_update_can_clear_memo_and_tags(self) -> None:
        self.ok("update", "--id", "TX-000001", "--memo=", "--tags=")
        saved = json.loads(self.read("transactions.jsonl").splitlines()[0])
        self.assertEqual((saved["memo"], saved["tags"]), ("", []))

    def test_rejected_update_leaves_file_untouched(self) -> None:
        before = self.read("transactions.jsonl")
        self.fails("update", "--id", "TX-000001", code=2)
        self.fails("update", "--id", "TX-000099", "--amount", "1")
        self.fails("update", "--id", "TX-000001", "--amount", "-5")
        self.fails("update", "--id", "TX-000001", "--category", "nope")
        self.assertEqual(self.read("transactions.jsonl"), before)

    def test_delete(self) -> None:
        self.ok("delete", "--id", "TX-000001")
        self.assertEqual(self.ids(self.ok("list")), ["TX-000002"])
        self.assertIn("없는 데이터", self.fails("delete", "--id", "TX-000001"))

    def test_deleted_id_is_never_reused(self) -> None:
        self.ok("delete", "--id", "TX-000002")
        self.assertEqual(self.add("2024-01-16", "expense", "food", 1), "TX-000003")

    def test_ids_stay_unique_when_sequence_file_is_lost(self) -> None:
        (self.data / "sequences.jsonl").unlink()
        self.assertEqual(self.add("2024-01-16", "expense", "food", 1), "TX-000003")
