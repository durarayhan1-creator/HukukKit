"""Mevzuat modülündeki düzeltmelerin kısa testleri (ağsız, sentetik girdi)."""
import _yol  # noqa: F401

import plistlib
import tempfile
import unittest
from pathlib import Path

from hukukkit.hatalar import AgHatasi, CozumHatasi
from hukukkit.karar.tipler import Durum
from hukukkit.mevzuat import kopru
from hukukkit.mevzuat.ayristir import _madde_parcalari, ayristir, parantez_notlari
from hukukkit.mevzuat.kart import kart_uret, yerel_kimlik_dogrula
from hukukkit.mevzuat.tipler import Belge, BelgeKunyesi, Fikra, Kimlik, Madde, MaddeAnahtari
from hukukkit.mevzuat.yerel import YerelDosyaHatasi, YerelSayfa, dosya_oku

GECICI3 = MaddeAnahtari("GEÇİCİ MADDE", 3)


class Ayristirma(unittest.TestCase):
    def test_buyuk_harfli_gecici_madde(self):
        self.assertEqual(MaddeAnahtari.coz("GEÇİCİ MADDE 3"), GECICI3)
        self.assertEqual(MaddeAnahtari.coz(GECICI3.etiket), GECICI3)

    def test_kapanmayan_not_sonrakini_yutmaz(self):
        self.assertEqual(parantez_notlari("(Değişik: a (Ek: 1/1/2000-1/1 md.) x"), ["(Ek: 1/1/2000-1/1 md.)"])

    def test_onekli_aralik(self):
        self.assertEqual([a.atif for a in _madde_parcalari("Geçici Madde 1-2, 5-6")],
                         ["geçici m.1", "geçici m.2", "m.5", "m.6"])

    def test_tablo_islenemeyenden_once(self):
        h = ("<p>MADDE 1- a</p><p><b>YÜRÜRLÜĞE GİRİŞ TARİHLERİNİ GÖSTERİR TABLO</b></p><p>ara</p>"
             "<p><b>İŞLENEMEYEN HÜKÜMLER</b></p><p>x</p>")
        self.assertEqual(ayristir(h).islenemeyen, ("x",))

    def test_suslu_parantezsiz_uzun_stil(self):
        belge = ayristir("<style>" + "a " * 200_000 + "</style><p>MADDE 1- b</p>")
        self.assertEqual(len(belge.maddeler), 1)


class Kopru(unittest.TestCase):
    def test_buyuk_i_ile_iptal_dipnotu(self):
        metin = "1/2/2020 tarihli ve 7000 sayılı Kanunun 3 üncü maddesiyle İptal olunmuştur."
        self.assertEqual([e.tur for e in kopru.dipnot_etiketleri(1, metin)], ["İptal"])

    def test_yinelenen_not_kendi_bendinde(self):
        n = "(Mülga: 1/1/2000-1/1 md.)"
        madde = Madde(MaddeAnahtari("MADDE", 5), "", (Fikra(1, f"MADDE 5- (1)\na) {n}\nb) {n}"),))
        belge = Belge(BelgeKunyesi(), (madde,))
        self.assertEqual([e.kapsam for e in kopru.madde_etiketleri(belge, madde)], ["fıkra 1, bent a", "fıkra 1, bent b"])

    def test_bozuk_baglanti_atlanir(self):
        h = '<a href="http://[x">a</a><a href="b.htm">b</a>'
        self.assertEqual(kopru.gunluk_baglantilari("https://www.resmigazete.gov.tr/", h),
                         [("https://www.resmigazete.gov.tr/b.htm", "b")])

    def test_mukerrer_sayfa_siniri(self):
        class Istemci:
            cagri = 0

            def rg_belgesi(self, url):
                self.cagri += 1
                return "html", "".join(f'<a href="20200101M{i}.htm">m</a>' for i in range(1, 8)), None, None

        istemci = Istemci()
        kart = kopru.KopruKarti("1", "1", Durum.OKUNDU)
        kopru._gunluk_ara(istemci, kart, kopru.Degistiren("7000", []), "https://www.resmigazete.gov.tr/x.htm",
                          tarama=False)
        self.assertEqual(istemci.cagri, 1 + kopru.EN_COK_MUKERRER)

    def test_cozum_erisim_hatasi_kart_dondurur(self):
        class Istemci:
            def coz(self, kanun, tur=None):
                raise AgHatasi("ağ yok")

        self.assertIs(kopru.kopru_uret(Istemci(), "6100", "107").durum, Durum.ERISILEMEDI)


class Kart(unittest.TestCase):
    def test_ikinci_belge_istegi_hatasi_kart_dondurur(self):
        class Sonuc:
            kimlik = Kimlik(1, 5, 6100)

        class Istemci:
            def coz(self, kanun, tur=None):
                return Sonuc.kimlik, {}

            def madde_getir(self, *a, **k):
                return Sonuc()

            def belge(self, kimlik):
                raise AgHatasi("ağ yok")

            def saat(self):
                return 0.0

        self.assertIs(kart_uret(Istemci(), "6100", "1").durum, Durum.ERISILEMEDI)

    def test_baska_kanunun_adresi_kullanilmaz(self):
        belge = Belge(BelgeKunyesi(numara="6100"), ())
        sayfa = YerelSayfa(belge, "HTML", (), Kimlik(1, 5, 7201), "0")
        self.assertEqual(yerel_kimlik_dogrula("6100", sayfa)[:2], (None, True))


class Webarchive(unittest.TestCase):
    def test_bozuk_alt_cerceve(self):
        with tempfile.TemporaryDirectory() as d:
            yol = Path(d) / "a.webarchive"
            yol.write_bytes(plistlib.dumps({"WebSubframeArchives": 3}, fmt=plistlib.FMT_BINARY))
            with self.assertRaises(YerelDosyaHatasi):
                dosya_oku(yol)


if __name__ == "__main__":
    unittest.main()
