import csv
import io
import unittest
from contextlib import contextmanager
from unittest.mock import patch

import disun_core


def client_data(**overrides):
    data = {
        "name": "Solar client",
        "place": "Kochi",
        "phone": "",
        "consumer": "",
        "email": "",
        "address": "",
        "panel": "",
        "inverter": "",
        "notes": "",
        "stage": disun_core.STAGES[0],
        "mode": disun_core.MODES[0],
        "archived": False,
        "collectedDocuments": [],
        "capacity": 0,
        "contract": 0,
        "payments": [],
        "expenses": [],
    }
    data.update(overrides)
    return data


class FinancialTests(unittest.TestCase):
    def test_examples_use_received_less_supplier_rate_and_other_expenses(self):
        examples = [
            (180000, 150000, 120000, 80000, 10000, 20000),
            (180000, 150000, 120000, 120000, 10000, 20000),
            (180000, 180000, 120000, 120000, 10000, 50000),
            (180000, 50000, 120000, 10000, 10000, -80000),
            (180000, 0, 120000, 0, 0, -120000),
            (180000, 180000, 120000, 130000, 10000, 50000),
        ]
        for contract, received, rate, paid_to_disun, expenses, expected_net in examples:
            with self.subTest(received=received, rate=rate, paid_to_disun=paid_to_disun):
                result = disun_core.financial_totals({
                    "contract": contract * 100,
                    "disunRate": rate * 100,
                    "paidToDisun": paid_to_disun * 100,
                    "payments": [{"amount": received * 100}],
                    "expenses": [{"amount": expenses * 100}] if expenses else [],
                })
                self.assertEqual(result["net"], expected_net * 100)
                self.assertEqual(result["balanceToDisun"], (rate - paid_to_disun) * 100)
                self.assertEqual(result["outstanding"], max(0, contract - received) * 100)

    def test_csv_uses_the_same_financial_calculation(self):
        record = client_data(
            contract=18000000,
            disunRate=12000000,
            disunRateConfigured=True,
            paidToDisun=8000000,
            payments=[{"amount": 15000000, "label": "Payment", "date": "2026-01-01"}],
            expenses=[{"amount": 1000000, "label": "Travel", "date": "2026-01-01"}],
        )
        record.update({"updated": "2026-01-01T10:00:00", "archived": False})
        handler = disun_core.Handler.__new__(disun_core.Handler)
        handler.send = lambda status, data, mime, headers: data
        rows = list(csv.reader(io.StringIO(handler.export([record]).decode("utf-8-sig"))))
        self.assertIn("DiSun Rate (INR)", rows[0])
        self.assertEqual(rows[1][11:16], ["120000.00", "Configured", "80000.00", "40000.00", "10000.00"])
        self.assertEqual(rows[1][16], "20000.00")


class ClientCompatibilityTests(unittest.TestCase):
    def test_legacy_client_defaults_new_fields_without_marking_rate_configured(self):
        row = {
            "body": '{"name":"Legacy","payments":[],"expenses":[]}',
            "id": 7,
            "rev": 3,
            "created": "2025-01-01",
            "updated": "2025-01-02",
        }
        normalized = disun_core.client(row)
        self.assertEqual(normalized["disunRate"], 0)
        self.assertEqual(normalized["paidToDisun"], 0)
        self.assertFalse(normalized["disunRateConfigured"])

    def test_explicit_zero_rate_is_distinct_from_an_unconfigured_rate(self):
        normalized = disun_core.clean(client_data(disunRate=0, disunRateConfigured=True))
        self.assertEqual(normalized["disunRate"], 0)
        self.assertTrue(normalized["disunRateConfigured"])

    def test_omitted_supplier_fields_are_preserved_for_legacy_updates(self):
        existing = {"disunRate": 950000, "paidToDisun": 300000, "disunRateConfigured": True}
        updated = disun_core.clean(client_data(), existing=existing)
        self.assertEqual(updated["disunRate"], 950000)
        self.assertEqual(updated["paidToDisun"], 300000)
        self.assertTrue(updated["disunRateConfigured"])

    def test_supplier_amounts_require_bounded_nonnegative_integer_paise(self):
        for value in (-1, True, 1.5, "100", disun_core.MAX_MONEY + 1):
            with self.subTest(value=value), self.assertRaises(ValueError):
                disun_core.clean(client_data(disunRate=value))
        with self.assertRaises(ValueError):
            disun_core.clean(client_data(paidToDisun=-1))

    def test_transaction_totals_cannot_exceed_safe_money_bound(self):
        entry = {"label": "Payment", "amount": disun_core.MAX_MONEY, "date": "2026-01-01"}
        with self.assertRaisesRegex(ValueError, "total payments"):
            disun_core.clean(client_data(payments=[entry, entry]))


class DocumentValidationTests(unittest.TestCase):
    def test_valid_document_signatures_and_filename_sanitization(self):
        pdf = b"%PDF-1.7\nbody\n%%EOF"
        jpeg = b"\xff\xd8\xff" + b"image-data" + b"\xff\xd9"
        png = (
            b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" +
            (1).to_bytes(4, "big") + (1).to_bytes(4, "big") +
            bytes((8, 2, 0, 0, 0)) + b"\x00" * 4 +
            b"\x00\x00\x00\x00IEND" + b"\x00" * 4
        )
        webp = b"RIFF" + (12).to_bytes(4, "little") + b"WEBPVP8 " + b"\x00" * 4
        cases = [
            ("C:\\upload\\scan.PDF", pdf, "scan.PDF", "application/pdf"),
            ("scan.jpeg", jpeg, "scan.jpeg", "image/jpeg"),
            ("scan.png", png, "scan.png", "image/png"),
            ("scan.webp", webp, "scan.webp", "image/webp"),
        ]
        for filename, content, expected_name, expected_type in cases:
            with self.subTest(filename=filename):
                self.assertEqual(disun_core.validate_document(filename, content), (expected_name, expected_type))

    def test_rejects_malformed_unsupported_mismatched_and_oversized_files(self):
        invalid = [
            ("scan.svg", b"<svg></svg>"),
            ("scan.pdf", b"%PDF-1.7 without end marker"),
            ("scan.png", b"%PDF-1.7\n%%EOF"),
            ("scan.jpg", b""),
            ("scan.pdf", b"%PDF-" + b"x" * disun_core.MAX_DOCUMENT_BYTES),
        ]
        for filename, content in invalid:
            with self.subTest(filename=filename), self.assertRaises(ValueError):
                disun_core.validate_document(filename, content)

        with self.assertRaises(ValueError):
            disun_core.validate_document("bad\r\nname.pdf", b"%PDF-1.7\n%%EOF")


class MigrationTests(unittest.TestCase):
    def test_document_migration_is_repeatable_and_additive(self):
        class FakeDatabase:
            def __init__(self):
                self.statements = []

            def execute(self, statement):
                self.statements.append(statement)

        fake = FakeDatabase()

        @contextmanager
        def fake_database():
            yield fake

        with patch.object(disun_core, "database", fake_database):
            disun_core.migrate_documents()
            disun_core.migrate_documents()

        self.assertEqual(len(fake.statements), 10)
        self.assertTrue(all("IF NOT EXISTS" in statement for statement in fake.statements))
        self.assertTrue(all(statement.startswith("ALTER TABLE docs ADD COLUMN") or
                            statement.startswith("CREATE INDEX") for statement in fake.statements))


if __name__ == "__main__":
    unittest.main()
