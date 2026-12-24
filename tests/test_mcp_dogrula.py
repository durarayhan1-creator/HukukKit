"""MCP: `dogrula` aracı ve araç grupları (hukukkit-karar / -mevzuat / -dogrula). AĞ YOK (sahte taşıyıcılar).
Bütün veriler uydurmadır."""
import _yol  # noqa: F401

import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from test_karar_istemci import SahteSaat, SahteTasiyici
from test_mevzuat_istemci import Tasiyici

from hukukkit.hatalar import AgHatasi
from hukukkit.mcp import komut
from hukukkit.mcp.araclar import GRUPLAR, Araclar
from hukukkit.mcp.protokol import Isleyici


class Taban(unittest.TestCase):
    def setUp(self):
        self.gecici = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.gecici, ignore_errors=True)
        self.saat = SahteSaat()

    def kur(self, grup=None):
        self.kt, self.mt, self.at = SahteTasiyici(), Tasiyici(), SahteTasiyici()
        self.araclar = Araclar(onbellek=self.gecici / "o", dizin_ayardan=False, karar_tasiyici=self.kt,
                               aym_tasiyici=self.at, mevzuat_tasiyici=self.mt, saat=self.saat.simdi, uyu=self.saat.uyu,
                               gunluk=lambda s: None, grup=grup)
        self.isleyici = Isleyici(self.araclar)

    def cagir(self, ad, arg=None, no=1):
        return self.isleyici.isle({"jsonrpc": "2.0", "id": no, "method": "tools/call", "params": {"name": ad, "arguments": arg or {}}})

    def adlar(self):
        return [t["name"] for t in self.isleyici.isle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]]


class Gruplar(Taban):
    def test_grup_arac_listeleri(self):
        for grup, beklenen in GRUPLAR.items():
            with self.subTest(grup=grup):
                self.kur(grup)
                self.assertEqual(sorted(self.adlar()), sorted(beklenen))
                self.assertEqual(self.araclar.sunucu_adi, f"hukukkit-{grup}")

    def test_grup_disi_arac_bilinmeyen(self):
        self.kur("mevzuat")
        y = self.cagir("karar_ara", {"sorgu": "kira"})
        self.assertIn("error", y)
        self.assertEqual(self.kt.cagrilar, [])

    def test_bilinmeyen_grup(self):
        with self.assertRaises(ValueError):
            Araclar(onbellek=self.gecici / "o", dizin_ayardan=False, grup="hepsi")

    def test_sunucu_adi_initialize(self):
        self.kur("dogrula")
        y = self.isleyici.isle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}}})
        self.assertEqual(y["result"]["serverInfo"]["name"], "hukukkit-dogrula")

    def test_komut_grup_secenegi(self):
        self.assertEqual(komut._ayristirici("x").parse_args(["--grup", "karar"]).grup, "karar")
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            komut._ayristirici("x").parse_args(["--grup", "yok"])


class DogrulaAraci(Taban):
    def setUp(self):
        super().setUp()
        self.kur("dogrula")

    def sonuc(self, arg):
        y = self.cagir("dogrula", arg)
        self.assertNotIn("error", y)
        return y["result"]

    def test_atifsiz_metin_istek_atmaz_bloklar_var(self):
        r = self.sonuc({"metin": "Bu metinde atıf yoktur."})
        self.assertFalse(r["isError"])
        s = r["structuredContent"]
        self.assertEqual(s["kartlar"], [])
        self.assertIn("KAYNAK LİNKLERİ (doğrulama için)", s["kaynak_linkleri"])
        self.assertEqual((self.kt.cagrilar, self.mt.cagrilar, self.at.cagrilar), ([], [], []))

    def test_veri_kalibi_denetimi_yok(self):
        # Sorgu/veri denetimi yok: telefon, adres ve sayı değerli atıf doğrulamaya girer.
        for arg in ({"metin": "HMK m.1 ve 0500 000 00 00"}, {"metin": "TBK m.49 Örnek Mah. Deneme Sok. No: 0"},
                    {"atiflar": ["HMK m.1 0500 000 00 00"]}, {"atiflar": [{"kanun": "HMK", "madde": int("5" + "0" * 9)}]}):
            with self.subTest(arg=list(arg)):
                metin = json.dumps(self.sonuc(arg), ensure_ascii=False)   # sahte taşıyıcı boş; ret iletisi olmamalı
                self.assertNotIn("kişisel veri", metin)
                self.assertNotIn("(tür:", metin)
        self.assertGreater(len(self.mt.cagrilar), 0)                         # ret yok: mevzuat kaynağına gidildi

    def test_ad_soyad_reddedilmez(self):
        r = self.sonuc({"metin": "Davacı Ahmet Yılmaz vekili olarak beyan ederiz."})
        self.assertFalse(r["isError"])

    def test_arguman_denetimi(self):
        for arg in ({}, {"metin": ""}, {"metin": 5}, {"atiflar": []}, {"atiflar": "HMK m.1"}, {"atiflar": [5]},
                    {"atiflar": [{"tur": "madde", "kanun": ["x"]}]}, {"metin": "x", "fazla": 1}, {"metin": "x", "oku": "evet"},
                    {"metin": "x" * 200_001}):
            with self.subTest(arg=str(arg)[:60]):
                self.assertTrue(self.sonuc(arg)["isError"])
        self.assertEqual(self.kt.cagrilar, [])

    def test_erisilemeyen_kaynak_dogrulanamadi(self):
        # Mevzuat kaynağı bağlantı hatası verir: kart DOĞRULANAMADI olur, link uydurulmaz.
        self.mt.yanitlar = [AgHatasi("bağlantı kurulamadı")] * 3
        r = self.sonuc({"atiflar": ["HMK m.1"], "oku": False})
        self.assertFalse(r["isError"])
        s = r["structuredContent"]
        self.assertEqual(len(s["kartlar"]), 1)
        self.assertNotEqual(s["kartlar"][0]["durum"], "EŞLEŞTİ")
        self.assertIn("doğrulanamadı", s["kaynak_linkleri"])


if __name__ == "__main__":
    unittest.main()
