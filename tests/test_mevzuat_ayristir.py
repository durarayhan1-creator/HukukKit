"""mevzuat/ayristir.py ve tipler.py testleri. YALNIZ UYDURMA HTML (tests/fixtures/mevzuat/sentetik-kanun.html); ağ yok."""
import _yol  # noqa: F401

import unittest

from hukukkit.mevzuat.ayristir import ayristir, html_coz, madde_basi, madde_notlari, parantez_notlari
from hukukkit.mevzuat.tipler import Kimlik, MaddeAnahtari, NotSinifi

HTML = (_yol.FIXTURES / "mevzuat" / "sentetik-kanun.html").read_bytes()


class Tipler(unittest.TestCase):
    def test_kimlik_ve_linkler(self):
        k = Kimlik.coz("1.5.9999")
        self.assertEqual((k.tur, k.tertip, k.no, k.dize), (1, 5, 9999, "1.5.9999"))
        self.assertEqual(k.pdf_linki, "https://www.mevzuat.gov.tr/MevzuatMetin/1.5.9999.pdf")
        self.assertEqual(k.sayfa_linki, "https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=9999&MevzuatTur=1&MevzuatTertip=5")
        self.assertEqual(k.metin_linki,
                         "https://www.mevzuat.gov.tr/anasayfa/MevzuatFihristDetayIframe?MevzuatTur=1&MevzuatNo=9999&MevzuatTertip=5")
        for kotu in ("1.5", "a.b.c", "1.5.9999.1", "", None, 15):
            self.assertIsNone(Kimlik.coz(kotu))

    def test_madde_anahtari(self):
        durumlar = {"136": ("MADDE", 136, ""), "m.7": ("MADDE", 7, ""), "183/A": ("MADDE", 183, "A"),
                    "183/a": ("MADDE", 183, "A"), "geçici 3": ("GEÇİCİ MADDE", 3, ""), "Geçici Madde 3": ("GEÇİCİ MADDE", 3, ""),
                    "ek 2": ("EK MADDE", 2, ""), "Ek Madde 2": ("EK MADDE", 2, ""), 5: ("MADDE", 5, "")}
        for girdi, beklenen in durumlar.items():
            with self.subTest(girdi=girdi):
                a = MaddeAnahtari.coz(girdi)
                self.assertEqual((a.tur, a.no, a.harf), beklenen)
        for kotu in ("", "0", "abc", "136/12", None, True, -1, "1 2"):
            self.assertIsNone(MaddeAnahtari.coz(kotu), kotu)
        self.assertEqual(MaddeAnahtari("GEÇİCİ MADDE", 3).atif, "geçici m.3")
        self.assertEqual(MaddeAnahtari("MADDE", 183, "A").etiket, "MADDE 183/A")

    def test_madde_basi_tireleri(self):
        for metin in ("MADDE 1- x", "MADDE 1 - x", "MADDE 1– x", "MADDE 1 — x", "Madde 1 – x", "GEÇİCİ MADDE 2- x",
                      "EK MADDE 3 – x", "MADDE 4/B- x"):
            self.assertIsNotNone(madde_basi(metin), metin)
        for metin in ("MADDE 1 x", "(1) MADDE 1- x", "Bu MADDE 1- x", "MADDE- x"):
            self.assertIsNone(madde_basi(metin), metin)


class Ayristirma(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b = ayristir(HTML)

    def test_kunye(self):
        k = self.b.kunye
        self.assertEqual((k.ad, k.numara, k.kabul_tarihi, k.rg_tarihi, k.rg_sayisi, k.dustur_tertip, k.dustur_cilt),
                         ("DENEME USULÜ KANUNU", "9999", "1/2/2099", "3/2/2099", "99999", "9", "99"))

    def test_maddeler_ve_islenemeyen_karismaz(self):
        self.assertEqual([m.anahtar.etiket for m in self.b.maddeler],
                         ["MADDE 1", "MADDE 2", "MADDE 3", "MADDE 3/A", "GEÇİCİ MADDE 1", "EK MADDE 1"])
        self.assertIsNone(self.b.madde("50"))           # işlenemeyen bölümündeki başka kanunun maddesi
        self.assertEqual(len(self.b.islenemeyen), 2)

    def test_kenar_basligi_onceki_maddeye_yapismaz(self):
        self.assertEqual(self.b.madde(1).baslik, "Amaç")
        self.assertEqual(self.b.madde(2).baslik, "Tanımlar")
        self.assertNotIn("Tanımlar", self.b.madde(1).metin)
        self.assertNotIn("Süre", self.b.madde(2).metin)
        self.assertEqual(self.b.madde("ek 1").baslik, "")

    def test_fikralar_ve_bentler(self):
        m = self.b.madde(2)
        self.assertEqual([f.no for f in m.fikralar], [1, 2, 3])
        self.assertEqual(m.fikralar[0].metin.split("\n"),
                         ["MADDE 2– (1) Bu Kanunda geçen;", "a) Deneme: Uydurma işlemi,", "b) Sınama: Uydurma sınamayı,",
                          "ifade eder."])
        self.assertTrue(m.fikralar[1].metin.endswith("uydurma metindir.[1]"))
        self.assertEqual(m.dipnotlar, (1,))

    def test_numarasiz_madde_ve_br(self):
        m = self.b.madde(3)
        self.assertEqual([f.no for f in m.fikralar], [None])
        self.assertEqual(m.metin, "MADDE 3- Numarasız tek fıkralı uydurma madde.\nİkinci satır.")

    def test_baslangicta_not_olan_fikra(self):
        self.assertEqual([f.no for f in self.b.madde("ek 1").fikralar], [1])

    def test_dipnot_ve_tablo(self):
        self.assertEqual(set(self.b.dipnotlar), {1})
        self.assertTrue(self.b.dipnotlar[1].startswith("1/1/2099 tarihli"))
        self.assertTrue(self.b.tablo_var)
        self.assertEqual([s.degistiren[:4] for s in self.b.tablo], ["9998", "Anay", "9997"])

    def test_notlar(self):
        notlar = madde_notlari(self.b, self.b.madde(2))
        self.assertEqual([(n.kaynak, n.sinif) for n in notlar], [
            ("madde_ici", NotSinifi.BILGI), ("madde_ici", NotSinifi.AYM_IPTAL), ("dipnot", NotSinifi.BILGI),
            ("tablo", NotSinifi.BILGI), ("tablo", NotSinifi.AYM_IPTAL), ("islenemeyen", NotSinifi.BILGI)])
        self.assertEqual([n.kaynak for n in madde_notlari(self.b, self.b.madde(1))], [])
        harfli = madde_notlari(self.b, self.b.madde("3/A"))
        self.assertEqual([n.kaynak for n in harfli], ["tablo"])
        self.assertEqual([n.kaynak for n in madde_notlari(self.b, self.b.madde(3))], [])      # "3/A" satırı 3'e düşmez

    def test_parantez_notlari_ic_parantez(self):
        self.assertEqual(parantez_notlari("a (Değişik: 1/1/2099-1/1 md. (ek bilgi)) b (1) c (Mülga: x)"),
                         ["(Değişik: 1/1/2099-1/1 md. (ek bilgi))", "(Mülga: x)"])
        self.assertEqual(parantez_notlari("(Değişik: kapanmayan"), [])

    def test_tablo_yoksa_ve_kunyesiz(self):
        b = ayristir("<p><b>UYDURMA TEBLİĞ</b></p><p><b>Amaç</b></p><p><b>MADDE 1-</b> (1) Uydurma.</p>")
        self.assertFalse(b.tablo_var)
        self.assertEqual((b.kunye.ad, b.kunye.numara), ("UYDURMA TEBLİĞ", None))
        self.assertEqual(b.madde(1).baslik, "Amaç")

    def test_madde_yoksa_bos(self):
        self.assertEqual(ayristir("<html><body><p>Sistemsel hata oluştu</p></body></html>").maddeler, ())

    def test_kodlama(self):
        self.assertEqual(html_coz("ş".encode("utf-8")), "ş")
        self.assertEqual(html_coz("ş".encode("cp1254")), "ş")
        self.assertEqual(html_coz(b"\xef\xbb\xbfa"), "a")


if __name__ == "__main__":
    unittest.main()
