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
        present={p.name for p in ASSETS.iterdir() if p.name!="public"}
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

    def test_public_wordmark_integrity(self):
        official=ASSETS/"public"
        digests={
            "aparat-official.svg":"5d745e2920a091de48c6af04bac157a147e8ba354ea17e8a9d01476253080670",
            "kick-official.svg":"7c4081d39dfac777f80e7a10baf8f2d36a5eb99cd2f101576010abd5d6bf89f4",
        }
        present={p.name for p in official.iterdir() if p.name!="png"}
        self.assertTrue(set(digests)<=present)
        self.assertTrue(present<=set(digests)|{name+".gz" for name in digests})
        for filename,digest in digests.items():
            raw=(official/filename).read_bytes()
            compressed=official/(filename+".gz")
            if compressed.exists():self.assertEqual(gzip.decompress(compressed.read_bytes()),raw)
            self.assertEqual(hashlib.sha256(raw).hexdigest(),digest)
            svg=ET.fromstring(raw)
            self.assertEqual(svg.tag,"{http://www.w3.org/2000/svg}svg")
            self.assertTrue(svg.get("viewBox"))
            self.assertFalse(any(el.tag.rsplit("}",1)[-1] in ("script","foreignObject") for el in svg.iter()))

    def test_supplied_public_pngs(self):
        expected={
            "obs":("ff35482ccf35998c0e80b5423167af256d9e1698",(48,48)),
            "aparat":("2cf826f09705d6c131c3bf7335640bb1191fd931",(120,42)),
            "kick":("8557aff5ad2b03f417d484911d567fc2be67d23a",(120,40)),
            "youtube":("7a5b14ed8eb189f93dd9150cd9a28f6e4f8a3eff",(48,34)),
            "twitch":("af8634827065b21a719b2753c0634c6fe7ebd2a5",(41,48)),
            "telelive":("caba82bbe10b6fdd9febe5292762a5db68a630d1",(120,28)),
        }
        for key,(digest,size) in expected.items():
            raw=(ASSETS/"public"/"png"/(key+".png")).read_bytes()
            self.assertEqual(raw[:8],b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II",raw[16:24]),size)
            self.assertTrue(raw[25]==6 or b"tRNS" in raw)
            self.assertEqual(hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\x00"+raw).hexdigest(),digest)

    def test_shared_renderer_and_generic_custom_fallback(self):
        env=Environment(loader=FileSystemLoader(ROOT/"templates"),autoescape=select_autoescape())
        ui=env.get_template("ui.html").module
        for provider,asset in {"aparat":"aparat.svg","kick":"public/kick-official.svg","youtube":"youtube.png"}.items():
            html=ui.platform(provider)
            self.assertIn('data-brand="'+provider+'"',html)
            self.assertIn('/static/platforms/'+asset,html)
            self.assertNotIn("<svg",html)
        for provider,label in {"twitch":"Twitch","telelive":"TeleLive","facebook":"Facebook"}.items():
            html=ui.platform(provider)
            self.assertIn(label,html)
            self.assertNotIn("<img",html)
            self.assertNotIn("<svg",html)
            self.assertNotIn("<img",ui.brand_mark(provider))
        self.assertIn('/static/platforms/telegram.svg',ui.emblem("telegram"))
        self.assertIn('<svg',ui.platform("custom"))
        self.assertNotIn("platform-brand-img",ui.platform("custom"))
        self.assertNotIn("platform-brand-img",ui.platform("../unknown"))
