import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
CSS = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
HTML = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
MANIFEST = json.loads((ROOT / "static" / "manifest.webmanifest").read_text(encoding="utf-8"))


class FrontendContractTests(unittest.TestCase):
    def test_global_bottom_navigation_is_removed(self):
        self.assertNotIn("bottom-nav", APP)
        self.assertNotIn("bottom-nav", CSS)
        self.assertNotIn("bottom-dashboard", APP)
        self.assertNotIn("bottom-archive", APP)

    def test_home_is_default_and_back_navigation_uses_app_routing(self):
        self.assertIn('hash === "dashboard" ? "dashboard" : "home"', APP)
        self.assertIn('iconButton("back-clients", "Back to Clients", "arrow-left"', APP)
        self.assertIn('action === "back-clients"', APP)
        self.assertIn('location.hash = "home"', APP)
        self.assertIn('nav("dashboard", "Dashboard", "layout-dashboard")', APP)
        self.assertIn('nav("archive", "Archive", "archive")', APP)

    def test_directory_add_client_is_icon_only_and_transaction_actions_are_accessible(self):
        self.assertIn('iconButton("new-client", "Add Client", "plus", "btn primary add-client-button")', APP)
        self.assertIn('aria-label="Add entry" title="', APP)
        self.assertIn('icon("plus") + \'</button></div>\' + content', APP)

    def test_dashboard_and_detail_navigation_content(self):
        self.assertIn('function dashboardView() {', APP)
        self.assertIn('state.session.preview ? \'<p class="demo">Preview workspace · Fictional client records</p>\' : ""', APP)
        self.assertIn("metrics(state.clients);", APP)
        self.assertIn('["overview", "documents", "payments", "expenses"]', APP)
        self.assertIn('index === 8 ? " expected-final-profit-card" : ""', APP)

    def test_client_information_order_and_labels(self):
        information = APP.split('section("Information", detailPairs([', 1)[1].split('], "client-information"))', 1)[0]
        labels = re.findall(r'\["([^"]+)"', information)
        self.assertEqual(
            labels,
            [
                "Place", "Consumer number", "Phone", "Email ID", "Address", "Local body",
                "Building No.", "Ward No.", "KSEB Section", "Plant Capacity (kW)", "Panel",
                "Inverter", "Start Date", "Completion Date", "Notes",
            ],
        )

    def test_client_editor_field_order_and_two_column_sizing(self):
        editor = APP.split("function editClient(client) {", 1)[1].split('openModal(client ?', 1)[0]
        keys = re.findall(r'(?:input|selectField)\("[^"]+",\s*"([^"]+)"', editor)
        keys.insert(keys.index("contract"), "notes")
        self.assertEqual(
            keys,
            [
                "name", "place", "consumer", "phone", "email", "address", "localBody",
                "buildingNo", "wardNo", "ksebSection", "capacity", "panel", "inverter",
                "startDate", "completionDate", "stage", "mode", "notes", "contract", "disunRate",
            ],
        )
        self.assertIn("grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;padding:16px", CSS)
        self.assertIn("height:44px;min-height:44px", CSS)
        self.assertIn('input[type=date].text-input', CSS)

    def test_metadata_and_manifest_names_and_icon_paths(self):
        self.assertIn("<title>SOLAR WORK REGISTER</title>", HTML)
        self.assertIn('name="apple-mobile-web-app-title" content="Solar Register"', HTML)
        self.assertEqual(MANIFEST["name"], "SOLAR WORK REGISTER")
        self.assertEqual(MANIFEST["short_name"], "Solar Register")
        self.assertEqual(
            {icon["sizes"] for icon in MANIFEST["icons"]},
            {"192x192", "512x512"},
        )
        self.assertTrue(any(icon.get("purpose") == "maskable" for icon in MANIFEST["icons"]))
        self.assertIn("/favicon-48.png?v=3", APP)
        self.assertNotIn('content="DISUN"', HTML)
        self.assertNotIn("<title>DISUN", HTML)


if __name__ == "__main__":
    unittest.main()
