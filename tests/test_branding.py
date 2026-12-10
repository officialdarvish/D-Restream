import os,unittest
from unittest.mock import patch
from branding import BRAND_NAME,public_panel_url,validate_origin
class BrandingTests(unittest.TestCase):
    def test_origin_precedence_and_legacy(self):
        with patch.dict(os.environ,{},clear=True):
            self.assertEqual(public_panel_url(),"https://servicegaming.ir")
            self.assertEqual(public_panel_url("https://stream.botgiftshop.ir"),"https://stream.botgiftshop.ir")
            self.assertEqual(public_panel_url("http://invalid"),"https://servicegaming.ir")
        with patch.dict(os.environ,{"PUBLIC_PANEL_URL":"https://servicegaming.ir/"}):
            self.assertEqual(public_panel_url("https://stream.botgiftshop.ir"),"https://servicegaming.ir")
        with patch.dict(os.environ,{"PUBLIC_PANEL_URL":"http://example.invalid"}):
            with self.assertRaises(ValueError):public_panel_url()
