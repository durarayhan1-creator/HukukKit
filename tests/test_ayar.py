"""ayar.py testleri: argüman > ortam değişkeni > TOML ayar dosyası; varsayılan yok. YALNIZ UYDURMA VERİ."""
import _yol  # noqa: F401

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hukukkit import ayar


class AyarTestleri(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.toml = self.d / "ayar.toml"
        yama = mock.patch.dict(os.environ, {"HUKUKKIT_AYAR": str(self.toml)})
        yama.start()
        self.addCleanup(yama.stop)
        os.environ.pop("HUKUKKIT_ONBELLEK", None)
        os.environ.pop("HUKUKKIT_MEVZUAT_DIZIN", None)

    def toml_yaz(self, metin: str):
        self.toml.write_text(metin, encoding="utf-8")

    def test_oncelik_arguman_ortam_toml(self):
        self.toml_yaz('onbellek = "toml-vekil.txt"\n')
        os.environ["HUKUKKIT_ONBELLEK"] = "env-vekil.txt"
        self.assertEqual(ayar.coz("onbellek", "arg-vekil.txt"), Path("arg-vekil.txt"))
        self.assertEqual(ayar.coz("onbellek", Path("arg-vekil.txt")), Path("arg-vekil.txt"))
        self.assertEqual(ayar.coz("onbellek"), Path("env-vekil.txt"))
        del os.environ["HUKUKKIT_ONBELLEK"]
        self.assertEqual(ayar.coz("onbellek"), Path("toml-vekil.txt"))
        self.assertEqual(ayar.coz("onbellek", None), Path("toml-vekil.txt"))

    def test_mevzuat_dizin_ayni_zincir(self):
        self.toml_yaz('mevzuat_dizin = "toml-ornek.html"\n')
        self.assertEqual(ayar.coz("mevzuat_dizin", zorunlu=False), Path("toml-ornek.html"))
        os.environ["HUKUKKIT_MEVZUAT_DIZIN"] = "env-ornek.html"
        self.assertEqual(ayar.coz("mevzuat_dizin", zorunlu=False), Path("env-ornek.html"))
        self.assertEqual(ayar.coz("mevzuat_dizin", "arg.html", zorunlu=False), Path("arg.html"))

    def test_yoksa_zorunlu_hata_turkce_ve_uc_yolu_anlatir(self):
        with self.assertRaises(ayar.AyarHatasi) as c:
            ayar.coz("onbellek", arguman_adi="--vekil")
        m = str(c.exception)
        self.assertIn("'onbellek' ayarı verilmedi", m)
        self.assertIn("--vekil DOSYA", m)                          # 1) argüman
        self.assertIn("HUKUKKIT_ONBELLEK ortam değişkeni", m)  # 2) ortam değişkeni
        self.assertIn(f"ayar dosyasında ({self.toml})", m)          # 3) ayar dosyası
        self.assertIn('onbellek = "..."', m)
        self.assertIn("Varsayılan değer yoktur", m)

    def test_arguman_adi_verilmezse_arguman_secenegi_yok(self):
        with self.assertRaises(ayar.AyarHatasi) as c:
            ayar.coz("onbellek")
        self.assertNotIn("--vekil", str(c.exception))
        self.assertIn("HUKUKKIT_ONBELLEK", str(c.exception))

    def test_zorunlu_degilse_none(self):
        self.assertIsNone(ayar.coz("mevzuat_dizin", zorunlu=False))

    def test_bos_ortam_degiskeni_yok_sayilir(self):
        os.environ["HUKUKKIT_ONBELLEK"] = ""
        self.toml_yaz('onbellek = "toml-vekil.txt"\n')
        self.assertEqual(ayar.coz("onbellek"), Path("toml-vekil.txt"))

    def test_bozuk_toml_ve_yanlis_tur(self):
        self.toml_yaz("onbellek = = bozuk")
        with self.assertRaises(ayar.AyarHatasi) as c:
            ayar.coz("onbellek")
        self.assertIn("ayar dosyası okunamadı", str(c.exception))
        self.toml_yaz("onbellek = 5\n")
        with self.assertRaises(ayar.AyarHatasi) as c:
            ayar.coz("onbellek")
        self.assertIn("metin (yol) olmalı", str(c.exception))

    def test_bilinmeyen_ayar_adi(self):
        with self.assertRaises(KeyError):
            ayar.coz("yok_boyle_ayar")

    def test_ayar_dosyasi_yolu(self):
        self.assertEqual(ayar.ayar_dosyasi(), self.toml)
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.d / "xdg")}):
            del os.environ["HUKUKKIT_AYAR"]
            self.assertEqual(ayar.ayar_dosyasi(), self.d / "xdg" / "hukukkit" / "ayar.toml")

    def test_tilde_acilir(self):
        r = ayar.coz("onbellek", "~/v.txt")
        self.assertEqual(r, Path.home() / "v.txt")


if __name__ == "__main__":
    unittest.main(verbosity=2)
