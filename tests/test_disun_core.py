import csv
import io
import os
import unittest
from io import BytesIO
from unittest.mock import MagicMock, patch

import disun_core
from PIL import Image
from pypdf import PdfWriter


def client_data(**overrides):
    data = {
        "name": "Solar client",
        "place": "Kochi",
        "phone": "",
        "consumer": "",
        "email": "",
        "address": "",
        "localBody": "",
        "buildingNo": "",
        "wardNo": "",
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


def genuine_image(format_name):
    output = BytesIO()
    Image.new("RGB", (16, 16), (30, 120, 220)).save(output, format=format_name)
    return output.getvalue()


def genuine_pdf():
    output = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.write(output)
    return output.getvalue()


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

    def test_expected_profit_and_profit_match_approved_examples(self):
        examples = [
            (180000, 150000, 120000, 10000, 20000, 50000),
            (180000, 180000, 120000, 10000, 50000, 50000),
            (180000, 0, 120000, 10000, -130000, 50000),
            (180000, 150000, 120000, 20000, 10000, 40000),
            (120000, 120000, 120000, 10000, -10000, -10000),
            (130000, 130000, 120000, 10000, 0, 0),
        ]
        for contract, received, rate, expenses, profit, expected in examples:
            with self.subTest(contract=contract, received=received, expenses=expenses):
                result = disun_core.financial_totals({
                    "contract": contract * 100 + 25,
                    "disunRate": rate * 100 + 10,
                    "paidToDisun": 0,
                    "payments": [{"amount": received * 100 + 5}],
                    "expenses": [{"amount": expenses * 100 + 2}] if expenses else [],
                })
                self.assertEqual(result["net"], profit * 100 - 7)
                self.assertEqual(result["expectedFinalProfit"], expected * 100 + 13)
                changed_payments = disun_core.financial_totals({
                    "contract": contract * 100 + 25,
                    "disunRate": rate * 100 + 10,
                    "paidToDisun": 0,
                    "payments": [{"amount": (received + 1) * 100 + 5}],
                    "expenses": [{"amount": expenses * 100 + 2}] if expenses else [],
                })
                self.assertEqual(changed_payments["expectedFinalProfit"], result["expectedFinalProfit"])
                self.assertEqual(changed_payments["net"], result["net"] + 100)
                result_with_supplier_payment = disun_core.financial_totals({
                    "contract": contract * 100 + 25,
                    "disunRate": rate * 100 + 10,
                    "paidToDisun": 99999999,
                    "payments": [{"amount": received * 100 + 5}],
                    "expenses": [{"amount": expenses * 100 + 2}] if expenses else [],
                })
                self.assertEqual(result_with_supplier_payment["net"], result["net"])
                self.assertEqual(result_with_supplier_payment["expectedFinalProfit"], result["expectedFinalProfit"])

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
        self.assertIn("Profit / loss (INR)", rows[0])
        self.assertIn("Expected final profit (INR)", rows[0])
        self.assertEqual(rows[1][16:18], ["20000.00", "50000.00"])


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
        self.assertEqual(normalized["localBody"], "")
        self.assertEqual(normalized["buildingNo"], "")
        self.assertEqual(normalized["wardNo"], "")

    def test_optional_location_fields_preserve_text_identifiers(self):
        normalized = disun_core.clean(client_data(
            localBody="North Paravur Municipality",
            buildingNo="A/009",
            wardNo="007",
        ))
        self.assertEqual(normalized["localBody"], "North Paravur Municipality")
        self.assertEqual(normalized["buildingNo"], "A/009")
        self.assertEqual(normalized["wardNo"], "007")

    def test_active_checklist_has_exact_sections_items_and_order(self):
        expected = [
            ("Basic Documents", [
                "Aadhaar card", "PAN card", "Latest electricity bill",
                "Land Tax", "Geo Location", "Bank Passbook",
            ]),
            ("Bank Documents", ["Proposal", "Signed agreement", "Vender Papers", "Plant Completed"]),
            ("KSEB Submission", ["Anexure 1", "Anexure 2", "Anexure 3", "Completion Certificate"]),
            ("Photos", [
                "Plant Photos", "photo_solar_panels", "photo_inverter", "photo_earthing",
                "photo_lightning_protection", "photo_meter_mcb_dbs",
            ]),
        ]
        self.assertEqual(disun_core.DOCUMENT_SECTIONS, expected)
        self.assertEqual(len(disun_core.DOCUMENTS), 20)
        self.assertEqual(disun_core.DOCUMENTS, [
            key for _, section in expected for key in section
        ])
        self.assertEqual(len(set(disun_core.DOCUMENTS)), 20)

    def test_inactive_checklist_states_remain_preserved(self):
        historical = [
            "Property/ownership proof", "Bank details", "Photo",
            "Panels Sl.No", "Inverter Spec", "Loan Completion",
        ]
        normalized = disun_core.clean(client_data(collectedDocuments=historical))
        self.assertEqual(normalized["collectedDocuments"], historical)
        self.assertTrue(set(historical).isdisjoint(disun_core.DOCUMENTS))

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
        pdf = genuine_pdf()
        jpeg = genuine_image("JPEG")
        png = genuine_image("PNG")
        webp = genuine_image("WEBP")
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
            ("scan.png", genuine_pdf()),
            ("scan.jpg", b"\xff\xd8\xfftruncated"),
            ("scan.pdf", b"%PDF-" + b"x" * disun_core.MAX_DOCUMENT_BYTES),
            ("scan.png", genuine_image("PNG")[:-20]),
        ]
        for filename, content in invalid:
            with self.subTest(filename=filename), self.assertRaises(ValueError):
                disun_core.validate_document(filename, content)

        with self.assertRaises(ValueError):
            disun_core.validate_document("bad\r\nname.pdf", b"%PDF-1.7\n%%EOF")

    def test_rejects_encrypted_pdf_and_valid_signature_with_invalid_structure(self):
        encrypted_output = BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(width=72, height=72)
        writer.encrypt("test-password")
        writer.write(encrypted_output)
        with self.assertRaisesRegex(ValueError, "Encrypted PDFs"):
            disun_core.validate_document("secure.pdf", encrypted_output.getvalue())

        jpeg = bytearray(genuine_image("JPEG"))
        jpeg[200:] = b""
        with self.assertRaises(ValueError):
            disun_core.validate_document("truncated.jpg", bytes(jpeg))


class MigrationSafetyTests(unittest.TestCase):
    endpoint = "ep-rehearsal.us-east-1.aws.neon.tech"
    database_url = (
        "postgresql://synthetic:synthetic-password@" + endpoint +
        "/neondb?sslmode=verify-full&channel_binding=require"
    )
    blocked = "ep-main.us-east-1.aws.neon.tech,ep-backup.us-east-1.aws.neon.tech"

    def setUp(self):
        environment = patch.dict(os.environ, {}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)

    def test_migration_requires_explicit_database_url(self):
        with patch.object(disun_core, "DATABASE_URL", self.database_url):
            with self.assertRaisesRegex(ValueError, "database URL is required"):
                disun_core.migrate_documents(None, self.endpoint, self.blocked, "neondb")

    def test_migration_requires_expected_endpoint(self):
        with self.assertRaisesRegex(ValueError, "expected Neon endpoint is required"):
            disun_core.migrate_documents(self.database_url, None, self.blocked, "neondb")

    def test_rejects_endpoint_mismatch(self):
        with self.assertRaisesRegex(ValueError, "does not match"):
            disun_core.validate_neon_database_target(
                self.database_url,
                "ep-other.us-east-1.aws.neon.tech",
                self.blocked,
            )

    def test_rejects_blocked_endpoint_even_when_pooler_variant_matches(self):
        blocked = self.blocked + ",ep-rehearsal-pooler.us-east-1.aws.neon.tech"
        with self.assertRaisesRegex(ValueError, "endpoint is blocked"):
            disun_core.validate_neon_database_target(self.database_url, self.endpoint, blocked)

    def test_pooled_and_direct_endpoints_are_equivalent(self):
        pooled_url = (
            "postgresql://synthetic:synthetic-password@ep-rehearsal-pooler.us-east-1.aws.neon.tech/"
            "neondb?sslmode=verify-full&channel_binding=require"
        )
        self.assertEqual(
            disun_core.validate_neon_database_target(
                pooled_url, self.endpoint, self.blocked
            ),
            self.endpoint,
        )
        self.assertEqual(
            disun_core.validate_neon_database_target(
                self.database_url,
                "ep-rehearsal-pooler.us-east-1.aws.neon.tech",
                self.blocked,
            ),
            self.endpoint,
        )

    def test_rejects_ambiguous_connection_parameters(self):
        ambiguous_url = (
            "postgresql://synthetic:synthetic-password@ep-one.us-east-1.aws.neon.tech,"
            "ep-two.us-east-1.aws.neon.tech/neondb"
            "?sslmode=verify-full"
        )
        with self.assertRaisesRegex(ValueError, "parameters are ambiguous"):
            disun_core.validate_neon_database_target(
                ambiguous_url, self.endpoint, self.blocked
            )

    def test_rejects_url_user_override(self):
        with self.assertRaisesRegex(ValueError, "unsupported or ambiguous"):
            disun_core.validate_neon_database_target(
                self.database_url + "&user=other", self.endpoint, self.blocked
            )

    def test_rejects_url_password_override(self):
        with self.assertRaisesRegex(ValueError, "unsupported or ambiguous"):
            disun_core.validate_neon_database_target(
                self.database_url + "&password=other", self.endpoint, self.blocked
            )

    def test_rejects_unexpected_query_parameter(self):
        with self.assertRaisesRegex(ValueError, "unsupported or ambiguous"):
            disun_core.validate_neon_database_target(
                self.database_url + "&application_name=unexpected",
                self.endpoint, self.blocked,
            )

    def test_rejects_connection_target_query_overrides(self):
        for key, value in (
            ("host", "ep-other.us-east-1.aws.neon.tech"),
            ("hostaddr", "127.0.0.1"),
            ("database", "other"),
            ("port", "5433"),
            ("service", "other"),
            ("servicefile", "other"),
            ("options", "-c search_path=public"),
        ):
            with self.subTest(key=key), self.assertRaisesRegex(
                    ValueError, "unsupported or ambiguous"):
                disun_core.validate_neon_database_target(
                    self.database_url + f"&{key}={value}",
                    self.endpoint, self.blocked,
                )

    def test_rejects_duplicate_query_parameter(self):
        with self.assertRaisesRegex(ValueError, "unsupported or ambiguous"):
            disun_core.validate_neon_database_target(
                self.database_url + "&sslmode=verify-full",
                self.endpoint, self.blocked,
            )

    def test_rejects_inherited_libpq_overrides(self):
        for variable in ("PGHOSTADDR", "PGSERVICE", "PGOPTIONS", "PGSSLMODE"):
            with self.subTest(variable=variable), patch.dict(
                os.environ, {variable: "override"}, clear=True
            ), self.assertRaisesRegex(ValueError, "Inherited libpq"):
                disun_core.validate_neon_database_target(
                    self.database_url, self.endpoint, self.blocked
                )

    def test_rejects_insecure_tls_modes(self):
        for mode in ("require", "prefer", "disable"):
            url = self.database_url.replace("verify-full", mode)
            with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, "identity verification"):
                disun_core.validate_neon_database_target(url, self.endpoint, self.blocked)

    def test_accepts_secure_neon_connection_parameters(self):
        parameters = disun_core.validated_neon_connection_parameters(
            self.database_url, self.endpoint, self.blocked
        )
        self.assertEqual(parameters["host"], self.endpoint)
        self.assertEqual(parameters["dbname"], "neondb")
        self.assertEqual(parameters["sslmode"], "verify-full")
        self.assertEqual(parameters["channel_binding"], "require")

    def test_migration_uses_validated_parameters_for_psycopg_connection(self):
        parameters = disun_core.validated_neon_connection_parameters(
            self.database_url, self.endpoint, self.blocked
        )
        connection_context = MagicMock()
        connection = object()
        connection_context.__enter__.return_value = connection
        with patch.object(disun_core.psycopg, "connect", return_value=connection_context) as connect:
            with disun_core._migration_database(parameters) as actual:
                self.assertIs(actual, connection)
        connect.assert_called_once_with(
            **parameters, connect_timeout=8, row_factory=disun_core.dict_row
        )

    def test_requires_blocked_endpoints(self):
        with self.assertRaisesRegex(ValueError, "Blocked Neon endpoints"):
            disun_core.validate_neon_database_target(self.database_url, self.endpoint, "")

    def test_rejects_invalid_migration_schema(self):
        with self.assertRaisesRegex(ValueError, "schema name is invalid"):
            disun_core._validate_migration_schema("public;DROP TABLE docs")

    def test_rejects_missing_table_or_insufficient_migration_permissions(self):
        with self.assertRaisesRegex(ValueError, "target document table is missing"):
            disun_core._validate_migration_target(None)
        with self.assertRaisesRegex(ValueError, "lacks required"):
            disun_core._validate_migration_target({
                "table_kind": "r", "owns_table": False, "schema_usage": True,
            })

    def test_missing_metadata_columns_are_reported_for_addition(self):
        self.assertEqual(
            disun_core._validate_metadata_columns({}),
            ["checklist_key", "mime_type", "uploaded_at", "size"],
        )

    def test_conflicting_metadata_column_type_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "conflicting definition"):
            disun_core._validate_metadata_columns({
                "checklist_key": self._column("integer", "int4"),
            })

    def test_conflicting_metadata_column_nullability_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "conflicting definition"):
            disun_core._validate_metadata_columns({
                "size": self._column("bigint", "int8", nullable="NO"),
            })

    def test_unexpected_metadata_column_default_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "conflicting definition"):
            disun_core._validate_metadata_columns({
                "checklist_key": self._column("text", "text", default="'legacy'::text"),
            })

    def test_metadata_identity_and_generated_columns_are_rejected(self):
        for overrides in (
            {"identity": "YES", "identity_generation": "BY DEFAULT"},
            {"generated": "ALWAYS"},
        ):
            with self.subTest(overrides=overrides), self.assertRaisesRegex(
                    ValueError, "conflicting definition"):
                disun_core._validate_metadata_columns({
                    "size": self._column("bigint", "int8", **overrides),
                })

    def test_base_columns_match_application_schema(self):
        columns = {
            "id": self._column(
                "bigint", "int8", nullable="NO", identity="YES",
                identity_generation="BY DEFAULT",
            ),
            "client": self._column("bigint", "int8", nullable="NO"),
            "name": self._column("text", "text", nullable="NO"),
            "data": self._column("bytea", "bytea", nullable="NO"),
        }
        disun_core._validate_base_columns(columns)
        columns["id"]["identity_generation"] = "ALWAYS"
        with self.assertRaisesRegex(ValueError, "base-column definition"):
            disun_core._validate_base_columns(columns)

    @staticmethod
    def _column(data_type, udt_name, nullable="YES", default=None, identity="NO",
                identity_generation=None, generated="NEVER"):
        return {
            "data_type": data_type,
            "udt_name": udt_name,
            "is_nullable": nullable,
            "column_default": default,
            "is_identity": identity,
            "identity_generation": identity_generation,
            "is_generated": generated,
        }

    def test_valid_existing_index_definition(self):
        self.assertTrue(disun_core._index_definition_is_expected({
            "index_kind": "i",
            "table_name": "docs",
            "is_valid": True,
            "is_ready": True,
            "is_unique": False,
            "access_method": "btree",
            "total_attributes": 2,
            "key_attributes": 2,
            "has_predicate": False,
            "has_expressions": False,
            "indexed_columns": ["client", "checklist_key"],
            "definition": "CREATE INDEX docs_client_checklist ON public.docs USING btree (client, checklist_key)",
        }))

    def test_rejects_wrong_index_table_columns_or_validity(self):
        expected = {
            "index_kind": "i",
            "table_name": "docs",
            "is_valid": True,
            "is_ready": True,
            "is_unique": False,
            "access_method": "btree",
            "total_attributes": 2,
            "key_attributes": 2,
            "has_predicate": False,
            "has_expressions": False,
            "indexed_columns": ["client", "checklist_key"],
            "definition": "CREATE INDEX docs_client_checklist ON public.docs USING btree (client, checklist_key)",
        }
        for field, value in (
            ("table_name", "clients"),
            ("indexed_columns", ["name"]),
            ("is_valid", False),
            ("is_ready", False),
            ("definition", "CREATE INDEX docs_client_checklist ON public.docs USING btree (client DESC, checklist_key)"),
        ):
            with self.subTest(field=field):
                self.assertFalse(
                    disun_core._index_definition_is_expected({**expected, field: value})
                )

    def test_checklist_index_statement_qualifies_only_the_table(self):
        statement = disun_core._document_checklist_index_statement(
            "solar_test_example"
        ).as_string()
        self.assertEqual(
            statement,
            'CREATE INDEX IF NOT EXISTS "docs_client_checklist" '
            'ON "solar_test_example"."docs" USING btree ("client", "checklist_key")',
        )


if __name__ == "__main__":
    unittest.main()
