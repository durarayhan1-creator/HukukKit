"""Mevzuat kartı sadeliği. Ağsız; sahte taşıyıcı ve sentetik fixture. YALNIZ UYDURMA VERİ.

a) Sabit "NOT: Site metninin …" satırı, `aciklama` alanı ve "Bu araç yalnız yardımcıdır" uyarısı mevzuat kartında ve
   mevzuat araç çıktısında yok (karar araçları ve MCP 'instructions' metni değişmez).
b) `notlar` alanı yok: dipnot metni ve değişiklik tablosu satırı karta/JSON'a taşınmaz; madde metni değişmez.
c) `islenemeyen_var` (araç çıktısı) ile `islenemeyen_uyarisi` (kart) aynı değer: kanunda bölüm var ama madde anılmıyorsa
   ikisi de False.
d) AYM iptal uyarısı düz metin kartının ilk satırı, tek satır.
"""
import _yol  # noqa: F401

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout

from test_mevzuat_istemci import HTML, KIMLIK, Taban, Tasiyici, metin_yaniti

from hukukkit.karar.atif import atif_listesi
from hukukkit.mcp.araclar import UYARI, Araclar
from hukukkit.mcp.protokol import YONERGE
from hukukkit.mevzuat import komut
from hukukkit.mevzuat.ayristir import ayristir
from hukukkit.mevzuat.kart import (AYM_UYARISI, ESKI_ANAHTARLAR, MevzuatKarti, islenemeyen_maddede, kart_metni,
                                   kart_satirlari, kart_uret)
from hukukkit.mevzuat.tipler import dipnot_imlerini_sil

# Sentetik fixture'daki madde 2 notlarının ayrıntısı (uydurma): dipnot metni ve yürürlük tablosu satırı.
DIPNOT_AYRINTISI = ("inci maddesiyle bu fıkrada değişiklik yapılmıştır", "9998 | 2 | 1/1/2099", "| 2 | 5/3/2099")
SABIT_NOT = "Site metninin alındığı andaki"


class Araclari(Taban):
    def araclar(self, *yanitlar):
        return Araclar(onbellek=self.kok, dizin_ayardan=False, mevzuat_tasiyici=Tasiyici(*yanitlar),
                       saat=self.saat.simdi, uyu=self.saat.uyu, gunluk=[].append)

    def madde(self, no):
        r = self.araclar(metin_yaniti()).cagir("mevzuat_madde", {"kanun": KIMLIK.dize, "madde": no})
        return r, r["structuredContent"]

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            kod = komut.main(list(argv) + ["--onbellek", str(self.kok)], tasiyici=Tasiyici(metin_yaniti()),
                             saat=self.saat.simdi, uyu=self.saat.uyu)
        self.assertEqual(kod, 0, err.getvalue())
        return out.getvalue()


class A_SabitNotVeUyariYok(Araclari):
    def test_kart_metninde_ve_sozlukte_yok(self):
        i, _ = self.kur(metin_yaniti())
        for no in ("1", "2"):
            k = kart_uret(i, KIMLIK.dize, no, rg=False)
            with self.subTest(madde=no):
                self.assertFalse(any(s.startswith("NOT:") for s in kart_satirlari(k)))
                self.assertNotIn(SABIT_NOT, kart_metni(k))
                self.assertFalse(hasattr(k, "aciklama"))
                self.assertNotIn("aciklama", k.sozluk())
                self.assertNotIn(UYARI, kart_metni(k))

    def test_mcp_mevzuat_ciktisinda_yok(self):
        for arac, arg in (("mevzuat_madde", {"kanun": KIMLIK.dize, "madde": "2"}),
                          ("mevzuat_kart", {"kanun": KIMLIK.dize, "maddeler": ["1", "2"]})):
            with self.subTest(arac=arac):
                r = self.araclar(metin_yaniti()).cagir(arac, arg)
                s = r["structuredContent"]
                self.assertNotIn("uyari", s)
                metin = r["content"][0]["text"]
                for yok in (UYARI, SABIT_NOT, '"aciklama"', "yalnız yardımcıdır"):
                    self.assertNotIn(yok, metin)

    def test_mevzuat_hata_ciktisinda_uyari_yok_karar_hatasinda_var(self):
        a = self.araclar()
        r = a.cagir("mevzuat_madde", {"kanun": KIMLIK.dize, "madde": "abc"})
        self.assertTrue(r["isError"])
        self.assertNotIn("uyari", r["structuredContent"])
        self.assertNotIn(UYARI, r["content"][0]["text"])
        r2 = a.cagir("karar_getir", {})                          # karar aracı: değişmedi
        self.assertTrue(r2["isError"])
        self.assertEqual(r2["structuredContent"]["uyari"], UYARI)

    def test_atif_listesi_yalniz_mevzuatta_uyarisiz(self):
        a = self.araclar(metin_yaniti())
        a.cagir("mevzuat_kart", {"kanun": KIMLIK.dize, "maddeler": ["1"]})
        self.assertNotIn("uyari", a.cagir("atif_listesi", {})["structuredContent"])

    def test_aciklamalar_ve_instructions(self):
        tanim = {t["name"]: t["description"] for t in self.araclar().tanimlar()}
        for ad in ("mevzuat_madde", "mevzuat_kart"):
            self.assertNotIn(UYARI, tanim[ad])
            self.assertNotIn("dipnot ayrıntısı", tanim[ad])
        self.assertNotIn("dipnot ayrıntısı", tanim["atif_listesi"])
        for ad in ("karar_ara", "karar_getir", "dogrula", "atif_listesi"):
            self.assertIn(UYARI, tanim[ad])
        self.assertIn(UYARI, YONERGE)                                # MCP 'instructions' metnine dokunulmadı

    def test_eski_sozlukteki_aciklama_ve_notlar_yok_sayilir(self):
        i, _ = self.kur(metin_yaniti())
        k = kart_uret(i, KIMLIK.dize, "2", rg=False)
        eski = dict(k.sozluk(), aciklama="eski açıklama", notlar=[{"sinif": "x", "kaynak": "dipnot", "metin": "[1] eski"}])
        self.assertEqual(MevzuatKarti.sozlukten(eski), k)
        self.assertIn("notlar", ESKI_ANAHTARLAR)
        self.assertIn("aciklama", ESKI_ANAHTARLAR)


class B_NotlarYok(Araclari):
    def test_kartta_ve_mcpde_dipnot_ayrintisi_yok(self):
        i, _ = self.kur(metin_yaniti())
        k = kart_uret(i, KIMLIK.dize, "2", rg=False)
        self.assertTrue(k.aym_iptal)                                # AYM bayrağı kalır
        self.assertNotIn("notlar", k.sozluk())
        _, s = self.madde("2")
        dokum = json.dumps(s, ensure_ascii=False)
        self.assertNotIn('"notlar"', dokum)
        for ayrinti in DIPNOT_AYRINTISI:
            self.assertNotIn(ayrinti, dokum)

    def test_madde_metni_degismez(self):
        _, s = self.madde("2")
        m = ayristir(HTML).madde("2")
        self.assertEqual(s["madde"]["metin"], dipnot_imlerini_sil(m.metin))
        self.assertIn("(Değişik: 1/1/2099-9998/1 md.)", s["madde"]["metin"])     # metindeki not metne aittir

    def test_cli_json_notlar_yok(self):
        veri = json.loads(self.cli("madde", KIMLIK.dize, "2", "--json"))
        self.assertNotIn("notlar", veri)
        for ayrinti in DIPNOT_AYRINTISI:
            self.assertNotIn(ayrinti, json.dumps(veri, ensure_ascii=False))


class C_IslenemeyenTutarli(Araclari):
    def test_mcp_madde_ve_kart_ayni_deger(self):
        # Kanunda işlenemeyen hükümler bölümü var; madde 1 bölümde anılmıyor, madde 2 anılıyor (sentetik fixture).
        self.assertTrue(ayristir(HTML).islenemeyen)
        for no, beklenen in (("1", False), ("2", True)):
            with self.subTest(madde=no):
                _, s = self.madde(no)
                kart = s["kartlar"][0]["kart"]
                self.assertIs(s["madde"]["islenemeyen_var"], beklenen)
                self.assertIs(kart["islenemeyen_uyarisi"], beklenen)

    def test_islev_ve_cli(self):
        i, _ = self.kur(metin_yaniti())
        for no, beklenen in (("1", False), ("2", True)):
            sonuc = i.madde_getir(KIMLIK.dize, no)
            self.assertTrue(sonuc.islenemeyen_var)                     # kanun düzeyi: bölüm var
            self.assertIs(islenemeyen_maddede(sonuc), beklenen)
            self.assertIs(kart_uret(i, KIMLIK.dize, no, rg=False).islenemeyen_uyarisi, beklenen)
        self.assertIs(json.loads(self.cli("madde", KIMLIK.dize, "1", "--json"))["islenemeyen_var"], False)
        self.assertNotIn("işlenemeyen", self.cli("madde", KIMLIK.dize, "1"))


class D_AymIlkSatir(Araclari):
    def test_kart_ilk_satir_tek(self):
        i, _ = self.kur(metin_yaniti())
        k2 = kart_uret(i, KIMLIK.dize, "2", rg=False)
        satirlar = kart_satirlari(k2)
        self.assertEqual(satirlar[0], AYM_UYARISI)
        self.assertEqual(sum("AYM iptal" in s for s in satirlar), 1)
        self.assertTrue(satirlar[1].startswith(k2.atif))
        k1 = kart_uret(i, KIMLIK.dize, "1", rg=False)
        self.assertNotIn("AYM", kart_metni(k1))
        self.assertTrue(kart_satirlari(k1)[0].startswith(k1.atif))

    def test_mcp_ve_cli_ilk_satir(self):
        _, s = self.madde("2")
        self.assertTrue(s["kartlar"][0]["kart_metni"].startswith(AYM_UYARISI + "\n"))
        self.assertEqual(s["kartlar"][0]["kart_metni"].count("AYM iptal"), 1)
        out = self.cli("madde", KIMLIK.dize, "2")
        self.assertEqual(out.splitlines()[0], AYM_UYARISI)
        self.assertEqual(out.count("AYM iptal"), 1)
        kart = self.cli("kart", KIMLIK.dize, "2", "--rg-yok")
        self.assertEqual(kart.splitlines()[0], AYM_UYARISI)

    def test_kaynak_linkleri_satiri_degismedi(self):
        i, _ = self.kur(metin_yaniti())
        self.assertIn("AYM iptal notu var", atif_listesi([kart_uret(i, KIMLIK.dize, "2", rg=False)]).kaynak_linkleri)


if __name__ == "__main__":
    unittest.main()
