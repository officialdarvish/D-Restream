import re,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class DesignCleanupTests(unittest.TestCase):
    def test_removed_hero_and_membership_selectors_have_no_markup_or_js_reference(self):
        obsolete=re.compile(r"\b(?:precision-welcome(?:-art)?|membership-orbit|dash-membership(?:-days)?|dash-customer-grid)\b")
        for path in list((ROOT/"templates").glob("*.html"))+list((ROOT/"static").glob("*.js")):
            self.assertIsNone(obsolete.search(path.read_text(encoding="utf-8")),path.name)
    def test_shared_tokens_available_in_every_html_entrypoint(self):
        for name in ("base","auth","platform_chat_dock","error_notice"):
            self.assertIn("design-tokens.css",(ROOT/"templates"/(name+".html")).read_text())
