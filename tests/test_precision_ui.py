import unittest
from pathlib import Path
from jinja2 import Environment,FileSystemLoader
ROOT=Path(__file__).resolve().parents[1]
class PrecisionUITests(unittest.TestCase):
    def test_templates_compile(self):
        env=Environment(loader=FileSystemLoader(ROOT/"templates"))
        for path in (ROOT/"templates").glob("*.html"):
            with self.subTest(template=path.name):env.get_template(path.name)
    def test_release_version(self):
        version=(ROOT/"VERSION").read_text().strip()
        self.assertRegex(version,r"^\d+\.\d+\.\d+$")
        self.assertIn("{{ project_version }}",(ROOT/"templates/base.html").read_text())
        self.assertIn("{{ project_version }}",(ROOT/"templates/auth.html").read_text())
    def test_transaction_filters_and_csv(self):
        from telegram_payments import transaction_filters,transaction_csv
        filters=transaction_filters({"status":"approved","origin":"telegram","kind":"invalid","date_from":"2026-01-01","date_to":"2026-01-02","q":"  abc  "})
        self.assertEqual(filters["status"],"approved")
        self.assertEqual(filters["kind"],"")
        self.assertEqual(filters["q"],"abc")
        self.assertEqual(filters["to_ts"]-filters["from_ts"],2*86400)
        response=transaction_csv([dict(id=1,user_id=2,product="=1+1",kind="plan",amount=1000,status="approved",origin="web",event_at=1)])
        self.assertIn("'=1+1",response.get_data(as_text=True))
