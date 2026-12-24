"""`hukukkit kur`: uygulama ayarına ekleme, çıkarma, öbür ayarların korunması, bozuk dosyaya dokunmama."""
import contextlib
import io
import json
import os
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

import _yol  # noqa: F401
from hukukkit import kur

KOMUT = ["/yol/ile boşluk/hukukkit", "mcp"]


class KurTesti(unittest.TestCase):
    def setUp(self):
        gecici = tempfile.TemporaryDirectory()
        self.addCleanup(gecici.cleanup)
        self.ev = Path(gecici.name)
        ortam = {"CODEX_HOME": str(self.ev / ".codex"), "APPDATA": str(self.ev / "AppData"),
                 "XDG_CONFIG_HOME": str(self.ev / ".config")}
        for yama in (mock.patch.object(Path, "home", return_value=self.ev), mock.patch.dict(os.environ, ortam),
                     mock.patch.object(kur, "baslatma_komutu", return_value=list(KOMUT))):
            yama.start()
            self.addCleanup(yama.stop)

    def _dosya(self, ad, metin=None):
        yol = kur.UYGULAMALAR[ad].dosya()
        self.assertTrue(yol.is_relative_to(self.ev))
        if metin is not None:
            yol.parent.mkdir(parents=True, exist_ok=True)
            yol.write_text(metin, encoding="utf-8")
        return yol

    def test_json_ekle_koru_cikar(self):
        for ad in ("claude", "antigravity", "gemini-cli"):
            with self.subTest(ad):
                ilk = {"tema": "koyu", "mcpServers": {"başka": {"command": "x"}}}
                yol = self._dosya(ad, json.dumps(ilk, ensure_ascii=False))
                self.assertIn("eklendi", kur.uygula(ad))
                ayar = json.loads(yol.read_text("utf-8"))
                self.assertEqual(ayar["mcpServers"]["hukukkit"], {"command": KOMUT[0], "args": ["mcp"]})
                self.assertEqual((ayar["tema"], ayar["mcpServers"]["başka"]), ("koyu", {"command": "x"}))
                self.assertIn("zaten ekli.", kur.uygula(ad))
                self.assertEqual(json.loads(yol.with_name(yol.name + kur.YEDEK_EKI).read_text("utf-8")), ilk)
                kur.uygula(ad, kaldir=True)
                self.assertEqual(json.loads(yol.read_text("utf-8")), ilk)
                self.assertIn("zaten ekli değil", kur.uygula(ad, kaldir=True))

    def test_dosya_yokken(self):
        for ad in kur.UYGULAMALAR:
            with self.subTest(ad):
                self.assertIn("eklendi", kur.uygula(ad))
                self.assertTrue(self._dosya(ad).is_file())

    def test_json_env_korunur(self):
        yol = self._dosya("claude", '{"mcpServers":{"hukukkit":{"command":"eski","args":[],"env":{"A":"1"}}}}')
        kur.uygula("claude")
        self.assertEqual(json.loads(yol.read_text("utf-8"))["mcpServers"]["hukukkit"],
                         {"command": KOMUT[0], "args": ["mcp"], "env": {"A": "1"}})

    def test_bozuk_dosyaya_dokunulmaz(self):
        for ad, metin in (("claude", '{"a": 1,}'), ("claude", "[]"), ("claude", '{"mcpServers": []}'),
                          ("chatgpt", "a = = 1"), ("chatgpt", '[mcp_servers.hukukkit]\ncommand = "x"\n'),
                          ("chatgpt", f"{kur.BAS_IMI}\n")):
            with self.subTest(metin):
                yol = self._dosya(ad, metin)
                with self.assertRaises(kur.KurHatasi):
                    kur.uygula(ad)
                self.assertEqual(yol.read_text("utf-8"), metin)

    def test_toml_ekle_yenile_cikar(self):
        ilk = '# yorumum\nmodel = "x"\n\n[mcp_servers.baska]\ncommand = "y"'
        yol = self._dosya("chatgpt", ilk)
        kur.uygula("chatgpt")
        ayar = tomllib.loads(yol.read_text("utf-8"))
        self.assertEqual((ayar["mcp_servers"]["hukukkit"]["command"], ayar["mcp_servers"]["hukukkit"]["args"]),
                         (KOMUT[0], ["mcp"]))
        self.assertTrue(yol.read_text("utf-8").startswith(ilk))
        self.assertIn("zaten ekli.", kur.uygula("chatgpt"))
        kur.uygula("chatgpt", komut=["C:\\Kullanıcı\\hukukkit.exe", "mcp"])
        ayar = tomllib.loads(yol.read_text("utf-8"))
        self.assertEqual(ayar["mcp_servers"]["hukukkit"]["command"], "C:\\Kullanıcı\\hukukkit.exe")
        self.assertEqual(yol.read_text("utf-8").count(kur.BAS_IMI), 1)
        kur.uygula("chatgpt", kaldir=True)
        self.assertEqual(tomllib.loads(yol.read_text("utf-8")), tomllib.loads(ilk))

    def test_goster_yazmaz_ve_komut_satiri(self):
        cikti, hata = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(cikti), contextlib.redirect_stderr(hata):
            self.assertEqual(kur.main(["claude", "--goster"]), 0)
            self.assertEqual(kur.main(["yok"]), 2)
            self.assertEqual(kur.main([]), 0)
        self.assertFalse(self._dosya("claude").exists())
        self.assertIn("claude mcp add --scope user hukukkit --", cikti.getvalue())
        self.assertIn("bilinmeyen uygulama", hata.getvalue())


class BaslatmaKomutuTesti(unittest.TestCase):
    def test_uvx_gecici_ortami_reddedilir(self):
        with self.assertRaises(kur.KurHatasi):
            kur.baslatma_komutu(str(Path("/ev/.cache/uv/archive-v0/abc/bin/python")))

    def test_betik_yoksa_modul(self):
        self.assertEqual(kur.baslatma_komutu("/olmayan/python")[1:], ["-m", "hukukkit", "mcp"])


if __name__ == "__main__":
    unittest.main()
