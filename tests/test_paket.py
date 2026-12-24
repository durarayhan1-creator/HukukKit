"""Paket dosyaları birbiriyle tutarlı mı: sürüm, araç listesi, lisans."""
import _yol  # noqa: F401

import json
import tomllib
import unittest
from pathlib import Path

import hukukkit
from hukukkit.mcp.araclar import Araclar

KOK = Path(__file__).resolve().parent.parent


class PaketTesti(unittest.TestCase):
    def _json(self, ad):
        return json.loads((KOK / ad).read_text("utf-8"))

    def test_surumler_ayni(self):
        proje = tomllib.loads((KOK / "pyproject.toml").read_text("utf-8"))["project"]
        kilit = tomllib.loads((KOK / "uv.lock").read_text("utf-8"))
        surumler = {hukukkit.__version__, proje["version"], self._json("manifest.json")["version"],
                    self._json("gemini-extension.json")["version"],
                    next(p["version"] for p in kilit["package"] if p["name"] == "hukukkit")}
        self.assertEqual(len(surumler), 1, surumler)
        self.assertIn(f"## {hukukkit.__version__} ", (KOK / "CHANGELOG.md").read_text("utf-8"))

    def test_manifest_araclari(self):
        self.assertEqual({a["name"] for a in self._json("manifest.json")["tools"]},
                         {t["name"] for t in Araclar(dizin_ayardan=False).tanimlar()})

    def test_lisans(self):
        metin = (KOK / "LICENSE").read_text("utf-8")
        self.assertIn("© 2026 Ayhan Durar", metin)


if __name__ == "__main__":
    unittest.main()
