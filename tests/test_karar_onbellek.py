"""onbellek.py birim testleri (sahte saat, geçici klasör)."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hukukkit.karar import onbellek as ob
from hukukkit.karar.onbellek import OMUR_ARAMA, OMUR_KARAR, OMUR_KUNYE, Onbellek, ozet

A = "ab" * 32
B = "cd" * 32


class Saat:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


class Taban(unittest.TestCase):
    def setUp(self):
        gecici = tempfile.TemporaryDirectory()
        self.addCleanup(gecici.cleanup)
        self.kok = Path(gecici.name) / "onbellek"
        self.saat = Saat()
        self.o = Onbellek(self.kok, saat=self.saat)


class Sabitler(unittest.TestCase):
    def test_omurler(self):
        self.assertEqual((OMUR_KARAR, OMUR_ARAMA, OMUR_KUNYE), (7 * 24 * 3600, 12 * 3600, 30 * 24 * 3600))

    def test_ozet(self):
        self.assertRegex(ozet("arama", {"b": 1, "a": "ğ"}), r"^[0-9a-f]{64}$")
        self.assertEqual(ozet("arama", {"b": 1, "a": "ğ"}), ozet("arama", {"a": "ğ", "b": 1}))
        self.assertNotEqual(ozet("arama", {"a": 1}), ozet("karar", {"a": 1}))
        self.assertNotEqual(ozet("a", "b"), ozet("ab"))

    def test_varsayilan_klasor(self):
        ev = Path.home()
        with mock.patch.object(ob.sys, "platform", "darwin"):
            self.assertEqual(ob.varsayilan_klasor(), ev / "Library" / "Caches" / "hukukkit")
        with mock.patch.object(ob.sys, "platform", "linux"), mock.patch.dict(os.environ, {"XDG_CACHE_HOME": "/x/onb"}):
            self.assertEqual(ob.varsayilan_klasor(), Path("/x/onb") / "hukukkit")
        with mock.patch.object(ob.sys, "platform", "linux"), mock.patch.dict(os.environ):
            os.environ.pop("XDG_CACHE_HOME", None)
            self.assertEqual(ob.varsayilan_klasor(), ev / ".cache" / "hukukkit")
        with mock.patch.object(ob.sys, "platform", "win32"), mock.patch.dict(os.environ, {"LOCALAPPDATA": "/x/yerel"}):
            self.assertEqual(ob.varsayilan_klasor(), Path("/x/yerel") / "hukukkit" / "Cache")
        with mock.patch.object(ob.sys, "platform", "win32"), mock.patch.dict(os.environ):
            os.environ.pop("LOCALAPPDATA", None)
            self.assertEqual(ob.varsayilan_klasor(), ev / "AppData" / "Local" / "hukukkit" / "Cache")

    def test_varsayilan_depo_icinde_degil(self):
        self.assertNotIn(_yol.KOK, ob.varsayilan_klasor().parents)

    def test_onbellek_klasoru(self):
        self.assertEqual(ob.onbellek_klasoru(), _yol.ONBELLEK)            # _yol ortam değişkenini ayarlar
        self.assertEqual(ob.onbellek_klasoru("/x/arguman"), Path("/x/arguman"))
        with mock.patch.dict(os.environ):
            del os.environ["HUKUKKIT_ONBELLEK"]
            self.assertEqual(ob.onbellek_klasoru(), ob.varsayilan_klasor())


class OkuYaz(Taban):
    def test_yaz_oku(self):
        self.assertIsNone(self.o.oku("arama", A, 60))
        self.o.yaz("arama", A, {"x": "çğ", "n": [1, 2]})
        self.assertEqual(self.o.oku("arama", A, 60), {"x": "çğ", "n": [1, 2]})
        zarf = json.loads((self.kok / "arama" / f"{A}.json").read_text(encoding="utf-8"))
        self.assertEqual(zarf, {"zaman": 1_000_000.0, "veri": {"x": "çğ", "n": [1, 2]}})

    def test_omur_dolunca_silinir(self):
        self.o.yaz("arama", A, {"x": 1})
        self.saat.t += 59
        self.assertEqual(self.o.oku("arama", A, 60), {"x": 1})
        self.saat.t += 1
        self.assertIsNone(self.o.oku("arama", A, 60))
        self.assertFalse((self.kok / "arama" / f"{A}.json").exists())

    def test_bozuk_dosya_silinir(self):
        for bozuk in ("{yarım", "[1, 2]", '{"zaman": "dün", "veri": {}}', '{"zaman": 1, "veri": [1]}', ""):
            with self.subTest(bozuk=bozuk):
                self.o.yaz("karar", A, {"x": 1})
                yol = self.kok / "karar" / f"{A}.json"
                yol.write_text(bozuk, encoding="utf-8")
                self.assertIsNone(self.o.oku("karar", A, 60))
                self.assertFalse(yol.exists())

    def test_gecersiz_tur_ve_anahtar(self):
        for tur, anahtar in (("Arama", A), ("ara-ma", A), ("../x", A), ("", A), ("arama", "kira tespiti"),
                             ("arama", "../" + A), ("arama", ""), ("arama", "XYZ"), ("arama", None)):
            with self.subTest(tur=tur, anahtar=anahtar):
                with self.assertRaises(ValueError):
                    self.o.oku(tur, anahtar, 60)
                with self.assertRaises(ValueError):
                    self.o.yaz(tur, anahtar, {})
        with self.assertRaises(ValueError):
            self.o.yaz("arama", A, ["sözlük değil"])
        self.assertFalse(self.kok.exists())

    @unittest.skipUnless(os.name == "posix", "izin denetimi yalnız POSIX'te")
    def test_izinler(self):
        eski = os.umask(0)                                   # umask gevşek olsa da izinler dar kalmalı
        self.addCleanup(os.umask, eski)
        self.o.yaz("arama", A, {"x": 1})
        self.o.durum_yaz("engel", {"bitis": 1})
        for klasor in (self.kok, self.kok / "arama", self.kok / "durum"):
            self.assertEqual(stat.S_IMODE(klasor.stat().st_mode), 0o700, klasor.name)
        for dosya in (self.kok / "arama" / f"{A}.json", self.kok / "durum" / "engel.json"):
            self.assertEqual(stat.S_IMODE(dosya.stat().st_mode), 0o600, dosya.name)

    def test_atomik_yazma_gecici_dosya_birakmaz(self):
        self.o.yaz("arama", A, {"x": 1})
        self.o.yaz("arama", A, {"x": 2})
        self.assertEqual([p.name for p in (self.kok / "arama").iterdir()], [f"{A}.json"])
        self.assertEqual(self.o.oku("arama", A, 60), {"x": 2})

    def test_atomik_yazma_hatada_eski_icerik_kalir(self):
        self.o.yaz("arama", A, {"x": 1})
        with mock.patch.object(ob.os, "replace", side_effect=OSError("uydurma hata")):
            with self.assertRaises(OSError):
                self.o.yaz("arama", A, {"x": 2})
        self.assertEqual([p.name for p in (self.kok / "arama").iterdir()], [f"{A}.json"])
        self.assertEqual(self.o.oku("arama", A, 60), {"x": 1})

    def test_atomik_yazma_replace_kullanir(self):
        with mock.patch.object(ob.os, "replace", wraps=os.replace) as degistir:
            self.o.yaz("arama", A, {"x": 1})
        (kaynak, hedef), _ = degistir.call_args
        self.assertEqual(Path(hedef), self.kok / "arama" / f"{A}.json")
        self.assertEqual(Path(kaynak).parent, self.kok / "arama")
        self.assertNotEqual(Path(kaynak), Path(hedef))


class Durum(Taban):
    def test_durum_omursuz(self):
        self.assertIsNone(self.o.durum_oku("engel"))
        self.o.durum_yaz("engel", {"bitis": 5.0, "neden": "çok fazla istek"})
        self.saat.t += 10 * 365 * 24 * 3600
        self.assertEqual(self.o.durum_oku("engel"), {"bitis": 5.0, "neden": "çok fazla istek"})
        self.assertEqual(Onbellek(self.kok).durum_oku("engel"), {"bitis": 5.0, "neden": "çok fazla istek"})
        self.assertTrue((self.kok / "durum" / "engel.json").is_file())

    def test_durum_bozuk_ve_gecersiz_ad(self):
        self.o.durum_yaz("son_istek", {"zaman": 1})
        (self.kok / "durum" / "son_istek.json").write_text("bozuk", encoding="utf-8")
        self.assertIsNone(self.o.durum_oku("son_istek"))
        for ad in ("../x", "Engel", "", "a/b", "a.b"):
            with self.subTest(ad=ad), self.assertRaises(ValueError):
                self.o.durum_yaz(ad, {})


class Temizle(Taban):
    def test_bosalt_hepsini_siler_durumu_korur(self):
        self.assertEqual(self.o.bosalt(), 0)                 # klasör yokken
        for tur in ("arama", "karar", "kunye"):
            self.o.yaz(tur, A, {"x": 1})
        self.o.yaz("karar", B, {"x": 2})
        self.o.durum_yaz("engel", {"bitis": 1})
        self.o.durum_yaz("son_istek", {"zaman": 1})
        self.assertEqual(self.o.bosalt(), 4)
        self.assertIsNone(self.o.oku("karar", A, OMUR_KARAR))
        self.assertEqual(self.o.durum_oku("engel"), {"bitis": 1})          # engel kaydı silinmez
        self.assertEqual(self.o.durum_oku("son_istek"), {"zaman": 1})
        self.assertEqual(self.o.bosalt(), 0)

    def test_temizle_omurleri_ture_gore_uygular(self):
        self.assertEqual(self.o.temizle(), 0)                # klasör yokken
        self.o.yaz("arama", A, {"x": 1})
        self.o.yaz("karar", A, {"x": 1})
        self.o.yaz("kunye", A, {"x": 1})
        self.o.durum_yaz("engel", {"bitis": 1})
        self.saat.t += OMUR_ARAMA + 1
        self.o.yaz("arama", B, {"x": 2})                     # taze arama girdisi
        (self.kok / "karar" / f"{B}.json").write_text("bozuk", encoding="utf-8")
        self.assertEqual(self.o.temizle(), 2)                # eski arama + bozuk karar
        self.assertFalse((self.kok / "arama" / f"{A}.json").exists())
        self.assertEqual(self.o.oku("arama", B, OMUR_ARAMA), {"x": 2})
        self.assertEqual(self.o.oku("karar", A, OMUR_KARAR), {"x": 1})
        self.assertEqual(self.o.oku("kunye", A, OMUR_KUNYE), {"x": 1})
        self.saat.t += OMUR_KARAR
        self.assertEqual(self.o.temizle(), 2)                # arama B, karar A (karar metni 7 gün)
        self.assertEqual(self.o.oku("kunye", A, OMUR_KUNYE), {"x": 1})
        self.saat.t += OMUR_KUNYE
        self.assertEqual(self.o.temizle(), 1)                # kunye A (30 gün)
        self.assertEqual(self.o.durum_oku("engel"), {"bitis": 1})       # durum dosyalarına dokunulmaz
        self.assertEqual(self.o.temizle(), 0)


if __name__ == "__main__":
    unittest.main()
