"""Verify original brand assets and the centralized renderer."""
import gzip
import hashlib
import json
import struct
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from jinja2 import Environment,FileSystemLoader,select_autoescape

ROOT=Path(__file__).resolve().parents[1]
ASSETS=ROOT/"static"/"platforms"

class PlatformBrandTest(unittest.TestCase):
    def test_asset_integrity_and_provenance(self):
        manifest=json.loads((ASSETS/"manifest.json").read_text())
        self.assertEqual(set(manifest),{"aparat","kick","twitch","youtube","telelive","facebook","telegram"})
        expected={"manifest.json"}|{name+"."+meta["ext"] for name,meta in manifest.items()}
        present={p.name for p in ASSETS.iterdir()}
        self.assertTrue(expected<=present)
        self.assertTrue(present<=expected|{name+".svg.gz" for name,meta in manifest.items() if meta["ext"]=="svg"})
        for name,meta in manifest.items():
            with self.subTest(platform=name):
                data=(ASSETS/(name+"."+meta["ext"])).read_bytes()
                compressed=ASSETS/(name+"."+meta["ext"]+".gz")
                if compressed.exists():self.assertEqual(gzip.decompress(compressed.read_bytes()),data)
                self.assertEqual(len(data),meta["bytes"])
                self.assertEqual(hashlib.sha256(data).hexdigest(),meta["sha256"])
                self.assertTrue(meta["url"].startswith("https://"))
                self.assertTrue(meta["brand_page"].startswith("https://"))
                if meta["ext"]=="svg":
                    svg=ET.fromstring(data)
                    self.assertEqual(svg.tag,"{http://www.w3.org/2000/svg}svg")
                    self.assertEqual(svg.attrib.get("viewBox"),meta["size"])
                else:
                    self.assertEqual(data[:8],b"\x89PNG\r\n\x1a\n")
                    self.assertEqual(list(struct.unpack(">II",data[16:24])),meta["size"])
                    self.assertGreaterEqual(min(meta["size"]),48)

    def test_shared_renderer_and_generic_custom_fallback(self):
        env=Environment(loader=FileSystemLoader(ROOT/"templates"),autoescape=select_autoescape())
        ui=env.get_template("ui.html").module
        for provider in ("aparat","kick","twitch","youtube","telelive","facebook"):
            html=ui.platform(provider)
            self.assertIn('data-brand="'+provider+'"',html)
            self.assertIn('/static/platforms/'+provider+'.',html)
            self.assertNotIn("<svg",html)
        self.assertIn('/static/platforms/telegram.svg',ui.emblem("telegram"))
        self.assertIn('<svg',ui.platform("custom"))
        self.assertNotIn("platform-brand-img",ui.platform("custom"))
        self.assertNotIn("platform-brand-img",ui.platform("../unknown"))
