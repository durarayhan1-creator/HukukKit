"""Mevzuat: sorgu kalıp denetimi yokluğu, RG bağlantısı, link biçimi, PDF dipnot ayırma, varsayılan ek istek
yokluğu, tertip yedeklemesi bütçesi. Ağsız: sahte taşıyıcı. YALNIZ UYDURMA METİN ve GEÇERSİZ kişisel veri kalıpları."""
import _yol  # noqa: F401

import unittest

from test_mevzuat_istemci import HATA_302, Taban, metin_yaniti
from test_mevzuat_tertip_pdf import SahteCikarici, sayfa

from hukukkit.hatalar import CozumHatasi
from hukukkit.karar.tipler import Durum
from hukukkit.mevzuat.kart import MevzuatKarti, kart_uret
from hukukkit.mevzuat.pdf import (DIPNOT_UYARISI, SAYFA_AYRACI, TIRE_UYARISI, dipnot_ayir, madde_uyarilari,
                                  pdf_ayristir)
from hukukkit.mevzuat.ayristir import madde_notlari
from hukukkit.mevzuat.tipler import RG_ANA_SAYFA, RG_BULUNAMADI, Kimlik, rg_linki_kur

SAYFA_LINKI = "https://www.mevzuat.gov.tr/mevzuat?MevzuatNo={no}&MevzuatTur={tur}&MevzuatTertip={tertip}"
PDF_LINKI = "https://www.mevzuat.gov.tr/MevzuatMetin/{tur}.{tertip}.{no}.pdf"



from hukukkit.hatalar import AgHatasi  # noqa: E402


def iki_zaman_asimi(ileti="ağ hatası: zaman aşımı"):
    """Zaman aşımı + yeniden denemenin zaman aşımı (ag.Erisim zaman aşımında bir kez yeniden dener)."""
    return (AgHatasi(ileti), AgHatasi(ileti))

class SorguDenetimi(Taban):
    def test_ad_eposta_iban_varsayilan_reddedilmez_istek_atilir(self):
        # Sorgu denetimi yok: telefon, adres, 11 hane biçimli sözcük de olduğu gibi gider.
        serbest = ["Ahmet Yılmaz Kanunu", "birisi" + "@" + "ornek.test", "TR" + "0" * 24, "sokak hayvanları kanunu",
                   "2099/1 esas", "kira 0555 000 00 00", "Örnek Mahallesi Deneme Sokak No: 0", "kanun " + "1" * 11]
        yanit = (200, {"Content-Type": "application/json"}, b'{"recordsFiltered": 0, "data": []}')
        i, t = self.kur(*([yanit] * len(serbest)), onbellek=False)
        for s in serbest:
            with self.subTest(s=s):
                self.assertEqual(i.arama(s).kayitlar, ())
        self.assertEqual(len(t.cagrilar), len(serbest))


class Baglantilar(unittest.TestCase):
    def test_sayfa_ve_pdf_linki_bicimi(self):
        for tur, tertip, no in ((1, 5, 6100), (1, 3, 7201), (1, 5, 492), (9, 5, 1)):
            k = Kimlik(tur, tertip, no)
            self.assertEqual(k.sayfa_linki, SAYFA_LINKI.format(no=no, tur=tur, tertip=tertip))
            self.assertEqual(k.pdf_linki, PDF_LINKI.format(no=no, tur=tur, tertip=tertip))

    def test_rg_linki_kur(self):
        self.assertEqual(rg_linki_kur("4/2/2099", "99999")[0], "https://www.resmigazete.gov.tr/eskiler/2099/02/20990204.htm")
        self.assertEqual(rg_linki_kur("19/2/1959", "10139")[0], "https://www.resmigazete.gov.tr/arsiv/10139.pdf")
        self.assertIn("mükerrer", rg_linki_kur("4/2/2099", "99999 (Mükerrer)")[1])
        self.assertEqual(rg_linki_kur("4/2/1950", "1 (Mükerrer)")[0], RG_ANA_SAYFA)   # eski yıl, sayı rakam değil
        for bos in ((None, None), ("", "1"), ("31/2/2099", "1")):
            self.assertEqual(rg_linki_kur(*bos), (RG_ANA_SAYFA, RG_BULUNAMADI))


class VarsayilanIstek(Taban):
    def test_kartta_ek_istek_yok_baglantilar_tam(self):
        i, t = self.kur(metin_yaniti())
        k = kart_uret(i, "1.5.9999", "2")
        self.assertEqual(len(t.cagrilar), 1)                                   # yalnız metin; HEAD yok
        self.assertEqual(k.sayfa_linki, SAYFA_LINKI.format(no=9999, tur=1, tertip=5))
        self.assertEqual(k.pdf_linki, PDF_LINKI.format(no=9999, tur=1, tertip=5))
        self.assertEqual(k.rg_linki, "https://www.resmigazete.gov.tr/eskiler/2099/02/20990203.htm")
        self.assertIn("künyedeki tarihten", k.rg_notu)
        self.assertTrue(k.alinma_zamani)
        d = k.sozluk()
        for alan in ("guncellik", "guncellik_nedeni"):
            self.assertNotIn(alan, d)
        self.assertNotIn("DOĞRULANAMADI", repr(d))
        self.assertEqual(MevzuatKarti.sozlukten(dict(d, guncellik="DOĞRULANAMADI", guncellik_nedeni="eski")), k)

    def test_rg_yoksa_ana_sayfa_ve_neden(self):
        html = "<p><b>UYDURMA KANUN</b></p><p>Kanun Numarası : 9999</p><p><b>MADDE 1-</b> (1) Uydurma.</p>".encode()
        i, _ = self.kur(metin_yaniti(html))
        k = kart_uret(i, "1.5.9999", "1")
        self.assertEqual((k.durum, k.rg_linki, k.rg_notu), (Durum.OKUNDU, RG_ANA_SAYFA, RG_BULUNAMADI))


class TertipButcesi(Taban):
    def test_uc_tertip_de_yoksa_en_cok_uc_istek(self):
        i, t = self.kur(HATA_302, HATA_302, HATA_302)
        with self.assertRaises(CozumHatasi):
            i.coz("9999")
        self.assertEqual(len(t.cagrilar), 3)
        self.assertEqual([u.rsplit("=", 1)[1] for _, u, _, _ in t.cagrilar], ["5", "3", "4"])

    def test_numara_tutmayan_sayfa_kabul_edilmez(self):
        i, t = self.kur(sayfa(1111), HATA_302, sayfa(9999))
        k, bilgi = i.coz("9999")
        self.assertEqual((k.dize, len(t.cagrilar)), ("1.4.9999", 3))
        self.assertIn("sayfadaki kanun numarası 1111", bilgi["denemeler"][0])


SAYFA1 = """UYDURMA KANUN
Kanun Numarası : 9999

Amaç
MADDE 1- (1) Uydurma ilk hüküm ibaresi1 ile biter.
(2) Uydurma ikinci fıkra.2
1 1/1/2099 tarihli ve 9998 sayılı Kanunun 1 inci maddesiyle bu ibare eklenmiştir.
2 Anayasa Mahkemesinin 1/1/2099 tarihli ve E.: 2099/1; K.: 2099/2 sayılı Kararı ile bu fıkra iptal edilmiştir."""
SAYFA2 = """Tebliğ masrafları: 3
MADDE 2- (1) Uydurma hükmün de-
vamı satır sonunda bölünmüş.
3 1/1/2099 tarihli ve 9997 sayılı Kanunla başlık değiştirilmiştir."""
SAYFA3 = """Yürürlük
MADDE 3- (1) Uydurma son hüküm.
7 Uydurma satır, sıra numarası ve işaret tutmaz."""


class PdfDipnotAyirma(unittest.TestCase):
    def setUp(self):
        self.metin = SAYFA_AYRACI.join((SAYFA1, SAYFA2, SAYFA3))
        self.b = pdf_ayristir(self.metin)

    def test_dipnot_bloklari_ayrilir_isaret_kosesli(self):
        govde, dipnotlar = dipnot_ayir(self.metin)
        self.assertEqual(sorted(dipnotlar), [1, 2, 3])
        self.assertTrue(dipnotlar[2].startswith("Anayasa Mahkemesinin"))
        m1 = self.b.madde("1")
        self.assertIn("ibaresi[1] ile biter.", m1.metin)
        self.assertIn("fıkra.[2]", m1.metin)
        self.assertNotIn("9998 sayılı", m1.metin)                               # dipnot gövdeye karışmaz
        self.assertEqual(m1.dipnotlar, (1, 2))
        notlar = madde_notlari(self.b, m1)
        self.assertEqual([(n.sinif.value, n.kaynak) for n in notlar], [("BİLGİ", "dipnot"), ("AYM_İPTAL", "dipnot")])
        self.assertTrue(any("sezgisel" in u for u in self.b.uyarilar))

    def test_iki_nokta_baslik_bosluklu_isaret_ve_tutmayan_satir(self):
        m2 = self.b.madde("2")
        self.assertEqual(m2.baslik, "Tebliğ masrafları:")
        self.assertEqual(m2.dipnotlar, (3,))
        self.assertNotIn("9997", m2.metin)
        m3 = self.b.madde("3")
        self.assertIn("7 Uydurma satır", m3.metin)                              # sıra tutmayan satır metinde kalır
        self.assertIn(DIPNOT_UYARISI, madde_uyarilari(m3))
        u = madde_uyarilari(m2)
        self.assertNotIn(DIPNOT_UYARISI, u)
        self.assertIn(TIRE_UYARISI, u)                                          # "de- vamı" birleştirilmez
        self.assertIn("de-", m2.metin)
        self.assertEqual(self.b.madde("3").baslik, "Yürürlük")
        self.assertNotIn("Yürürlük", m2.metin)

    def test_isaretsiz_sayi_satiri_dipnot_sayilmaz(self):
        metin = "MADDE 1- (1) Uydurma hüküm.\n1 inci fıkra uydurmadır."
        govde, dipnotlar = dipnot_ayir(metin)
        self.assertEqual(dipnotlar, {})
        self.assertIn("1 inci fıkra", pdf_ayristir(metin).madde("1").metin)

    def test_sayfa_sonu_sayili_govde_satiri_maddede_kalir(self):
        # gövdede yapışık işaret ("ibaresi1") var, sayfa sonundaki satır "1 " ile başlıyor ama tipik dipnot başlangıcı yok
        sayfa1 = ("MADDE 1- (1) Uydurma ilk hüküm ibaresi1 ile biter.\n"
                  "(2) Uydurma hükmün devamı; bu Kanunun\n"
                  "1 inci maddesi uyarınca süre otuz gündür.")
        sayfa2 = "MADDE 2- (1) Uydurma son hüküm."
        metin = SAYFA_AYRACI.join((sayfa1, sayfa2))
        govde, dipnotlar = dipnot_ayir(metin)
        self.assertEqual(dipnotlar, {})
        self.assertIn("1 inci maddesi uyarınca süre otuz gündür.", govde)
        b = pdf_ayristir(metin)
        self.assertIn("süre otuz gündür", b.madde("1").metin)
        self.assertFalse(any("sezgisel olarak madde metninden ayrıldı" in u for u in b.uyarilar))

    def test_tipik_dipnot_baslangiclari_ayrilir_uyari_kalir(self):
        for dipnot in ("1 (Değişik: 1/1/2099-9998/1 md.) Uydurma.", "1 (Ek: 1/1/2099-9998/1 md.) Uydurma.",
                       "1 (Mülga: 1/1/2099-9998/1 md.)", "1 9998 sayılı Kanunun 1 inci maddesiyle eklenmiştir.",
                       "1 1/1/2099 tarihli ve 9998 sayılı Kanunla eklenmiştir."):
            with self.subTest(dipnot=dipnot):
                metin = "MADDE 1- (1) Uydurma hüküm ibaresi1 ile biter.\n" + dipnot
                govde, dipnotlar = dipnot_ayir(metin)
                self.assertEqual(sorted(dipnotlar), [1])
                self.assertNotIn(dipnot, govde)
                b = pdf_ayristir(metin)
                self.assertIn("ibaresi[1]", b.madde("1").metin)
                self.assertTrue(any("sezgisel olarak madde metninden ayrıldı" in u for u in b.uyarilar))

    def test_pdf_yolu_kartta_dipnot_uyarisi(self):
        from hukukkit.hatalar import AgHatasi
        from test_mevzuat_tertip_pdf import PDF_YANITI
        t = Taban("run")
        t.setUp()
        i, tas = t.kur(*iki_zaman_asimi("ağ hatası: zaman aşımı"), PDF_YANITI, pdf_cikarici=SahteCikarici(self.metin))
        k = kart_uret(i, "1.5.9999", "1")
        self.assertEqual((k.durum, k.yol, len(tas.cagrilar)), (Durum.OKUNDU, "PDF", 3))
        self.assertTrue(any("dipnotlar HTML'deki gibi ayrıştırılamadı" in u for u in k.uyarilar))
        self.assertTrue(k.aym_iptal)
        t.doCleanups()


if __name__ == "__main__":
    unittest.main()
