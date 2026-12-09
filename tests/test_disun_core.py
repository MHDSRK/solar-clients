import csv
import io
import json
import os
import unittest
from datetime import date
from io import BytesIO
from contextlib import contextmanager
from email.message import Message
from unittest.mock import MagicMock, patch

import disun_core
from openpyxl import load_workbook
from PIL import Image, ImageChops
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
        "ksebSection": "",
        "notes": "",
        "startDate": "",
        "completionDate": "",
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
            address="=HYPERLINK(\"https://example.test\")",
            localBody="മുനിസിപ്പാലിറ്റി",
            buildingNo="A/009",
            wardNo="007",
            ksebSection="North Paravur",
            startDate="2025-12-01",
            completionDate="2026-01-30",
            payments=[{"amount": 15000000, "label": "Payment", "date": "2026-01-01"}],
            expenses=[{"amount": 1000000, "label": "Travel", "date": "2026-01-01"}],
        )
        record.update({"updated": "2026-01-01T10:00:00", "archived": False})
        handler = disun_core.Handler.__new__(disun_core.Handler)
        handler.send = lambda status, data, mime, headers: data
        rows = list(csv.reader(io.StringIO(handler.export([record]).decode("utf-8-sig"))))
        self.assertEqual(rows[1][5:9], [
            "'=HYPERLINK(\"https://example.test\")", "മുനിസിപ്പാലിറ്റി", "A/009", "007",
        ])
        self.assertIn("DiSun Rate (INR)", rows[0])
        self.assertEqual(rows[1][15:20], ["120000.00", "Configured", "80000.00", "40000.00", "10000.00"])
        self.assertIn("Profit / loss (INR)", rows[0])
        self.assertIn("Expected final profit (INR)", rows[0])
        self.assertEqual(rows[1][20:22], ["20000.00", "50000.00"])
        self.assertEqual(rows[0][-3:], ["KSEB Section", "Start Date", "Completion Date"])
        self.assertEqual(rows[1][-3:], ["North Paravur", "01/12/2025", "30/01/2026"])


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
        self.assertEqual(normalized["ksebSection"], "")
        self.assertEqual(normalized["startDate"], "")
        self.assertEqual(normalized["completionDate"], "")

    def test_optional_location_fields_preserve_text_identifiers(self):
        normalized = disun_core.clean(client_data(
            localBody="North Paravur Municipality",
            buildingNo="A/009",
            wardNo="007",
            ksebSection="North Paravur",
        ))
        self.assertEqual(normalized["localBody"], "North Paravur Municipality")
        self.assertEqual(normalized["buildingNo"], "A/009")
        self.assertEqual(normalized["wardNo"], "007")
        self.assertEqual(normalized["ksebSection"], "North Paravur")

    def test_optional_client_dates_are_iso_formatted_and_validated(self):
        normalized = disun_core.clean(client_data(
            startDate="2025-12-01",
            completionDate="2026-01-30",
        ))
        self.assertEqual(normalized["startDate"], "2025-12-01")
        self.assertEqual(normalized["completionDate"], "2026-01-30")
        cleared = disun_core.clean(client_data(startDate="", completionDate=""))
        self.assertEqual(cleared["startDate"], "")
        self.assertEqual(cleared["completionDate"], "")
        for field, value in (
            ("startDate", "2025-02-30"),
            ("startDate", "01/02/2025"),
            ("completionDate", "2025-04-31"),
        ):
            with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, "valid"):
                disun_core.clean(client_data(**{field: value}))
        with self.assertRaisesRegex(ValueError, "cannot be before"):
            disun_core.clean(client_data(
                startDate="2026-02-01",
                completionDate="2026-01-31",
            ))

    def test_legacy_end_date_is_read_as_completion_date_and_can_be_cleared(self):
        legacy = {"endDate": "2025-08-19"}
        legacy_request = client_data()
        del legacy_request["completionDate"]
        normalized = disun_core.clean(legacy_request, existing=legacy)
        self.assertEqual(normalized["completionDate"], "2025-08-19")
        self.assertNotIn("endDate", normalized)
        cleared = disun_core.clean(client_data(completionDate=""), existing=legacy)
        self.assertEqual(cleared["completionDate"], "")
        row = {
            "body": json.dumps({"endDate": "2025-08-19"}),
            "id": 8, "rev": 1, "created": "2025-01-01", "updated": "2025-01-02",
        }
        legacy_client = disun_core.client(row)
        self.assertEqual(legacy_client["completionDate"], "2025-08-19")
        self.assertNotIn("endDate", legacy_client)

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

    def test_existing_inactive_checklist_states_are_preserved_on_update(self):
        historical = [
            "Property/ownership proof", "Bank details", "Photo",
            "Panels Sl.No", "Inverter Spec", "Loan Completion",
        ]
        existing = client_data(collectedDocuments=historical)
        normalized = disun_core.clean(client_data(collectedDocuments=[]), existing=existing)
        self.assertEqual(normalized["collectedDocuments"], historical)
        self.assertTrue(set(historical).isdisjoint(disun_core.DOCUMENTS))

    def test_new_inactive_checklist_states_are_rejected(self):
        historical = disun_core.HISTORICAL_DOCUMENTS[0]
        with self.assertRaisesRegex(ValueError, "Invalid document checklist"):
            disun_core.clean(client_data(collectedDocuments=[historical]))
        with self.assertRaisesRegex(ValueError, "Invalid document checklist"):
            disun_core.clean(
                client_data(collectedDocuments=[historical]),
                existing=client_data(collectedDocuments=[]),
            )

    def test_existing_inactive_states_cannot_be_removed_or_readded_by_new_requests(self):
        existing = client_data(collectedDocuments=["Panels Sl.No"])
        updated = disun_core.clean(client_data(collectedDocuments=[]), existing=existing)
        self.assertIn("Panels Sl.No", updated["collectedDocuments"])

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


class ExportResult:
    def __init__(self, rows):
        self.rows = rows

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def __iter__(self):
        return iter(self.rows)


class ExportDatabase:
    def __init__(self, row, inventory=None):
        self.row = row
        self.inventory = inventory or []
        self.queries = []

    def execute(self, statement, params=None):
        query = str(statement)
        self.queries.append((query, params))
        if query.startswith("SELECT * FROM clients WHERE id="):
            return ExportResult([self.row] if self.row and params == (self.row["id"],) else [])
        if query.startswith("SELECT checklist_key,count(*) AS count,array_agg(name"):
            expected_params = (self.row["id"], disun_core.DOCUMENTS) if self.row else None
            return ExportResult(self.inventory if params == expected_params else [])
        raise AssertionError("Unexpected export query.")


class ExportHandlerHarness(disun_core.Handler):
    def __init__(self, path, authenticated=True):
        self.command = "GET"
        self.path = path
        self.headers = Message()
        self.rfile = BytesIO()
        self.wfile = BytesIO()
        self.status = None
        self.response_headers = {}
        self.authenticated = authenticated

    def session(self):
        return ("synthetic-admin", b"synthetic-token") if self.authenticated else (None, None)

    def send_response(self, status, message=None):
        self.status = status

    def send_header(self, key, value):
        self.response_headers[key] = value

    def end_headers(self):
        pass


class StaticAssetTests(unittest.TestCase):
    def test_branding_assets_and_manifest_are_served_with_expected_sizes(self):
        sizes = {
            "/favicon-16.png": (16, 16),
            "/favicon-32.png": (32, 32),
            "/favicon-48.png": (48, 48),
            "/apple-touch-icon.png": (180, 180),
            "/android-chrome-192.png": (192, 192),
            "/android-chrome-512.png": (512, 512),
            "/maskable-icon-512.png": (512, 512),
            "/app-icon-1024.png": (1024, 1024),
        }
        for path, expected_size in sizes.items():
            with self.subTest(path=path):
                handler = ExportHandlerHarness(path + "?v=2")
                handler.dispatch()
                self.assertEqual(handler.status, 200)
                self.assertEqual(handler.response_headers["Content-Type"], "image/png")
                image = Image.open(BytesIO(handler.wfile.getvalue()))
                self.assertEqual(image.size, expected_size)
                self.assertEqual(image.getpixel((0, 0)), (18, 19, 37))
                image.close()

        favicon = ExportHandlerHarness("/favicon.ico?v=2")
        favicon.dispatch()
        self.assertEqual(favicon.status, 200)
        self.assertEqual(favicon.response_headers["Content-Type"], "image/x-icon")
        with Image.open(BytesIO(favicon.wfile.getvalue())) as image:
            self.assertEqual(image.info["sizes"], {(16, 16), (32, 32), (48, 48)})

        with Image.open("static/maskable-icon-512.png") as image:
            background = Image.new("RGB", image.size, (18, 19, 37))
            bounds = ImageChops.difference(image.convert("RGB"), background).getbbox()
            self.assertIsNotNone(bounds)
            self.assertGreaterEqual(bounds[0], 51)
            self.assertGreaterEqual(bounds[1], 51)
            self.assertLessEqual(bounds[2], 461)
            self.assertLessEqual(bounds[3], 461)

        manifest_handler = ExportHandlerHarness("/manifest.webmanifest?v=3")
        manifest_handler.dispatch()
        self.assertEqual(
            manifest_handler.response_headers["Content-Type"], "application/manifest+json"
        )
        manifest = json.loads(manifest_handler.wfile.getvalue())
        self.assertIn(
            {"src": "/maskable-icon-512.png?v=3", "sizes": "512x512",
             "type": "image/png", "purpose": "maskable"},
            manifest["icons"],
        )


class ClientExportTests(unittest.TestCase):
    def setUp(self):
        self.record = client_data(
            name="=Solar, മലയാളം",
            place="Kochi",
            consumer="000078",
            phone="+91 99999 00000",
            email="client@example.test",
            address="Line 1, Building 2",
            localBody="മുനിസിപ്പാലിറ്റി",
            buildingNo="A/009",
            wardNo="007",
            ksebSection="North Paravur",
            startDate="2025-12-01",
            completionDate="2026-01-30",
            capacity=8200,
            panel="Panel specification",
            inverter="Inverter specification",
            notes='First line,\nsecond "quoted" line',
            stage="Installed",
            mode="Bank Transfer",
            contract=18000000,
            disunRate=12000000,
            disunRateConfigured=True,
            paidToDisun=8000000,
            collectedDocuments=["Aadhaar card", "photo_meter_mcb_dbs"],
            payments=[{
                "amount": 15000000, "label": "Payment", "date": "2026-01-01",
                "paymentMode": "UPI", "notes": "First receipt",
            }],
            expenses=[{
                "amount": 1000000, "label": "Travel", "date": "2026-01-02", "notes": "Site visit",
            }],
        )
        self.record.update({
            "id": 42,
            "rev": 3,
            "created": "2026-01-01",
            "updated": "2026-01-02T10:00:00",
        })
        self.row = {
            "id": self.record["id"],
            "rev": self.record["rev"],
            "created": self.record["created"],
            "updated": self.record["updated"],
            "body": json.dumps({key: value for key, value in self.record.items()
                                if key not in {"id", "rev", "created", "updated"}}),
        }

    def test_xlsx_contains_required_sheets_data_and_injection_safe_text(self):
        inventory = {
            key: {"count": 1, "filenames": [f"{key}.pdf"]}
            for key in disun_core.DOCUMENTS
        }
        workbook = load_workbook(
            BytesIO(disun_core.client_export_xlsx(self.record, inventory)), data_only=False
        )
        self.assertEqual(workbook.sheetnames, ["Information", "Financials", "Documents", "Transactions"])

        information = workbook["Information"]
        info_values = {
            information.cell(row, 1).value: information.cell(row, 2)
            for row in range(3, information.max_row + 1)
        }
        self.assertEqual(
            list(info_values),
            [
                "Client name", "Place", "Consumer number", "Phone", "Email ID", "Address",
                "Local body", "Building No.", "Ward No.", "KSEB Section", "Plant Capacity (kW)",
                "Panel", "Inverter", "Start Date", "Completion Date", "Work stage", "Notes",
            ],
        )
        self.assertEqual(len(info_values), 17)
        self.assertEqual(info_values["Client name"].value, "=Solar, മലയാളം")
        self.assertEqual(info_values["Client name"].data_type, "s")
        self.assertEqual(info_values["Consumer number"].value, "000078")
        self.assertEqual(info_values["Consumer number"].number_format, "@")
        self.assertEqual(info_values["Local body"].value, "മുനിസിപ്പാലിറ്റി")
        self.assertEqual(info_values["Building No."].value, "A/009")
        self.assertEqual(info_values["Ward No."].value, "007")
        self.assertEqual(info_values["Plant Capacity (kW)"].value, 8.2)
        self.assertEqual(info_values["Panel"].value, "Panel specification")
        self.assertEqual(info_values["Inverter"].value, "Inverter specification")
        self.assertEqual(info_values["KSEB Section"].value, "North Paravur")
        self.assertEqual(info_values["Start Date"].value.date(), date(2025, 12, 1))
        self.assertEqual(info_values["Start Date"].number_format, "dd/mm/yyyy")
        self.assertEqual(info_values["Completion Date"].value.date(), date(2026, 1, 30))
        self.assertEqual(info_values["Completion Date"].number_format, "dd/mm/yyyy")
        self.assertEqual(info_values["Notes"].value, 'First line,\nsecond "quoted" line')
        self.assertEqual(information.freeze_panes, "A3")
        self.assertEqual(information.auto_filter.ref, "A2:B19")

        financials = workbook["Financials"]
        financial_values = {
            financials.cell(row, 1).value: financials.cell(row, 2)
            for row in range(3, financials.max_row + 1)
        }
        self.assertEqual(len(financial_values), 11)
        self.assertEqual(financial_values["Contract value"].value, 180000)
        self.assertEqual(financial_values["Received amount"].value, 150000)
        self.assertEqual(financial_values["Outstanding amount"].value, 30000)
        self.assertEqual(financial_values["Expenses"].value, 10000)
        self.assertEqual(financial_values["Profit / loss"].value, 20000)
        self.assertEqual(financial_values["Expected final profit"].value, 50000)
        self.assertEqual(financial_values["Payment status"].value, "Partially Paid")
        self.assertEqual(financial_values["Contract value"].number_format, financial_values["Expenses"].number_format)
        self.assertEqual(financial_values["Profit / loss"].font.color.rgb, "00138B4B")

        documents = workbook["Documents"]
        self.assertEqual(
            [documents.cell(2, column).value for column in range(1, 6)],
            ["Section", "Document name", "Completion status", "Attachment count", "Attachment filenames"],
        )
        self.assertEqual(documents.max_row - 2, 20)
        self.assertEqual(
            [(documents.cell(row, 1).value, documents.cell(row, 2).value)
             for row in (3, 9, 13, 17, 22)],
            [
                ("Basic Documents", "Adhar Card"),
                ("Bank Documents", "Proposal"),
                ("KSEB Submission", "Annexure 1"),
                ("Photos", "Plant"),
                ("Photos", "Meter & MCB DBs"),
            ],
        )
        self.assertEqual(
            [
                (documents.cell(row, 1).value, documents.cell(row, 2).value)
                for row in range(3, 23)
            ],
            [
                (section, disun_core.DOCUMENT_LABELS.get(key, key))
                for section, keys in disun_core.DOCUMENT_SECTIONS
                for key in keys
            ],
        )
        self.assertEqual(documents["C3"].value, "Complete")
        self.assertEqual(documents["C3"].fill.fgColor.rgb, "00E2F5EA")
        self.assertEqual(documents["C4"].value, "Pending")
        self.assertEqual(documents["C4"].fill.fgColor.rgb, "00FFF1D9")
        self.assertEqual(documents["D3"].value, 1)
        self.assertEqual(documents["E3"].value, "Aadhaar card.pdf")
        self.assertEqual(documents["E3"].data_type, "s")

        transactions = workbook["Transactions"]
        self.assertEqual(transactions.max_row, 4)
        self.assertEqual(transactions["B3"].value, "Payment receipt")
        self.assertEqual(transactions["C3"].value, "Payment")
        self.assertEqual(transactions["D3"].value, 150000)
        self.assertEqual(transactions["E3"].value, "UPI")
        self.assertEqual(transactions["F3"].value, "First receipt")
        self.assertEqual(transactions["B4"].value, "Expense")
        self.assertEqual(transactions["C4"].value, "Travel")
        self.assertEqual(transactions["D4"].value, 10000)
        self.assertEqual(transactions["F4"].value, "Site visit")
        self.assertEqual(transactions["D3"].number_format, financial_values["Contract value"].number_format)
        self.assertTrue(all(
            cell.data_type != "f"
            for sheet in workbook.worksheets
            for row in sheet.iter_rows()
            for cell in row
        ))
        workbook.close()

    def test_unconfigured_rate_exports_unavailable_values_without_changing_financials(self):
        record = {**self.record, "disunRateConfigured": False}
        workbook = load_workbook(BytesIO(disun_core.client_export_xlsx(record, {})), data_only=False)
        financial_values = {
            workbook["Financials"].cell(row, 1).value: workbook["Financials"].cell(row, 2)
            for row in range(3, workbook["Financials"].max_row + 1)
        }
        self.assertEqual(financial_values["DiSun Rate"].value, "Not configured")
        self.assertEqual(financial_values["DiSun Rate"].data_type, "s")
        self.assertEqual(financial_values["Profit / loss"].value, "-")
        self.assertEqual(financial_values["Expected final profit"].value, "-")
        workbook.close()
        totals = disun_core.financial_totals(record)
        self.assertEqual(totals["net"], 2000000)
        self.assertEqual(totals["expectedFinalProfit"], 5000000)

    def test_attachment_filename_cell_limit_preserves_count_and_reports_omissions(self):
        inventory = {
            "Aadhaar card": {
                "count": 5,
                "filenames": ["aadhar.pdf", "x" * 32768, "later.pdf"],
            },
        }
        workbook = load_workbook(
            BytesIO(disun_core.client_export_xlsx(self.record, inventory)), data_only=False
        )
        self.assertEqual(workbook["Documents"]["D3"].value, 5)
        filenames = workbook["Documents"]["E3"].value
        self.assertLessEqual(len(filenames), 32767)
        self.assertTrue(filenames.startswith("aadhar.pdf\n"))
        self.assertIn("filenames omitted", filenames)
        self.assertNotIn("later.pdf", filenames)
        workbook.close()

    def test_negative_profit_uses_red_font_without_changing_the_amount(self):
        record = {**self.record, "disunRate": 20000000}
        workbook = load_workbook(BytesIO(disun_core.client_export_xlsx(record, {})), data_only=False)
        profit_cell = next(
            workbook["Financials"].cell(row, 2)
            for row in range(3, workbook["Financials"].max_row + 1)
            if workbook["Financials"].cell(row, 1).value == "Profit / loss"
        )
        self.assertEqual(profit_cell.value, -60000)
        self.assertEqual(profit_cell.font.color.rgb, "00C34357")
        workbook.close()

    def test_filename_component_removes_paths_and_control_characters(self):
        safe = disun_core.safe_filename_component(" ../A/B:* 009\n", "Client")
        self.assertEqual(safe, "A_B___009")
        self.assertEqual(disun_core.safe_filename_component("///", "Client"), "Client")

    def test_authenticated_endpoint_exports_only_selected_client_and_is_read_only(self):
        database = ExportDatabase(
            self.row,
            [{
                "checklist_key": "Aadhaar card", "count": 2,
                "filenames": ["aadhar.pdf", "=not-a-formula.xlsx"],
            }],
        )

        @contextmanager
        def fake_database():
            yield database

        handler = ExportHandlerHarness("/api/clients/42/export")
        with patch.object(disun_core, "database", fake_database):
            handler.dispatch()

        self.assertEqual(handler.status, 200)
        self.assertEqual(handler.response_headers["Content-Type"], disun_core.XLSX_MIME_TYPE)
        self.assertEqual(handler.response_headers["Cache-Control"], "private, no-store")
        self.assertEqual(handler.response_headers["Vary"], "Cookie")
        self.assertTrue(handler.wfile.getvalue().startswith(b"PK"))
        headers = handler.response_headers["Content-Disposition"]
        self.assertIn("filename*=UTF-8''", headers)
        self.assertTrue(headers.endswith(".xlsx"))
        self.assertIn(date.today().isoformat(), headers)
        self.assertEqual(len(database.queries), 2)
        self.assertTrue(all(query.startswith("SELECT ") for query, _ in database.queries))
        self.assertEqual(database.queries[0][1], (42,))
        self.assertEqual(database.queries[1][1], (42, disun_core.DOCUMENTS))
        workbook = load_workbook(BytesIO(handler.wfile.getvalue()), data_only=False)
        self.assertEqual(workbook.sheetnames, ["Information", "Financials", "Documents", "Transactions"])
        self.assertEqual(workbook["Information"]["B3"].value, "=Solar, മലയാളം")
        self.assertEqual(workbook["Information"]["B3"].data_type, "s")
        self.assertEqual(workbook["Documents"]["D3"].value, 2)
        self.assertEqual(workbook["Documents"]["E3"].value, "aadhar.pdf\n=not-a-formula.xlsx")
        self.assertEqual(workbook["Documents"]["E3"].data_type, "s")
        workbook.close()

    def test_missing_and_unauthenticated_export_requests_are_rejected(self):
        missing_database = ExportDatabase(None)

        @contextmanager
        def fake_database():
            yield missing_database

        missing = ExportHandlerHarness("/api/clients/99/export")
        with patch.object(disun_core, "database", fake_database):
            missing.dispatch()
        self.assertEqual(missing.status, 404)
        self.assertEqual(json.loads(missing.wfile.getvalue())["error"], "Client not found.")

        unauthenticated = ExportHandlerHarness("/api/clients/42/export", authenticated=False)
        with patch.object(disun_core, "database", side_effect=AssertionError("Database must not be accessed.")):
            unauthenticated.dispatch()
        self.assertEqual(unauthenticated.status, 401)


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
