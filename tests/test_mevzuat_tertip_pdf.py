"""Tertip yedeklemesi (302 -> /Anasayfa/Error), kısaltma tablosu ve PDF yedek yolu testleri. Ağsız: sahte taşıyıcı, sahte
PDF çıkarıcı. YALNIZ UYDURMA METİN (kanun numaraları yalnız kimlik olarak kullanılır; madde metinleri uydurmadır)."""
import _yol  # noqa: F401

import unittest

from test_mevzuat_istemci import HATA_302, RG_200, Taban, metin_yaniti

from hukukkit.hatalar import AgHatasi, CozumHatasi, ErisimSiniriHatasi, KaynakHatasi
from hukukkit.karar.atif import atif_listesi
from hukukkit.karar.tipler import Durum
from hukukkit.mevzuat.istemci import TertipteYok
from hukukkit.mevzuat.kart import MevzuatKarti, kart_uret
from hukukkit.mevzuat.kayit import OZEL_TERTIP, kisaltma_coz, tertip_adaylari
from hukukkit.mevzuat.pdf import BITIS_UYARISI, DIPNOT_UYARISI, pdf_ayristir
from hukukkit.mevzuat.tipler import PDF_NOTU, Kimlik, MaddeAnahtari, madde_ilk_satiri, rg_gunluk_linki


def sayfa(no: int, ad: str = "UYDURMA DENEME KANUNU") -> tuple:
    html = (f"<p><b>{ad}</b></p><p>Kanun Numarası : {no}</p><p>Kabul Tarihi : 1/2/2099</p>"
            "<p><b>Uydurma başlık</b></p><p><b>MADDE 1-</b> (1) Uydurma birinci hüküm.</p>"
            "<p><b>MADDE 2-</b> (1) Uydurma ikinci hüküm.</p>").encode("utf-8")
    return metin_yaniti(html)


PDF_METNI = """UYDURMA DENEME KANUNU
Kanun Numarası : 9999
Kabul Tarihi : 1/2/2099
Yayımlandığı Resmî Gazete : Tarih : 3/2/2099 Sayı : 99999
Yayımlandığı Düstur : Tertip : 9 Cilt : 99

BİRİNCİ KISIM
Genel Hükümler

Amaç
MADDE 1- (1) Bu Kanunun amacı uydurma bir
denemedir.
(2) İkinci fıkra da uydurmadır.

Tanımlar
MADDE 2- (1) Bu Kanunda geçen;
a) Deneme: Uydurma işlemi,
b) Sınama: Uydurma
denetimi,
ifade eder.

Ek uydurma hüküm
MADDE 2/A- (Ek: 1/1/2099-9998/1 md.) Uydurma ek madde metni.
12 Uydurma dipnot metni sayfa altında.

EK MADDE 1- (1) Uydurma ek madde.

Geçiş
GEÇİCİ MADDE 1- (1) Uydurma geçiş hükmü.

Yürürlük
MADDE 3- (1) Bu Kanun yayımı tarihinde yürürlüğe girer.

1/2/2099 TARİHLİ ve 9999 SAYILI KANUNA İŞLENEMEYEN HÜKÜMLER
MADDE 1 – Başka uydurma kanunun maddesi; gövdeye karışmamalı.
9999 SAYILI KANUNA EK VE DEĞİŞİKLİK GETİREN MEVZUATIN YÜRÜRLÜĞE GİRİŞ
TARİHLERİNİ GÖSTERİR TABLO
"""

PDF_GOVDE = b"%PDF-1.7 uydurma"
PDF_YANITI = (200, {"Content-Type": "application/pdf", "Last-Modified": "Mon, 02 Feb 2099 00:00:00 GMT"}, PDF_GOVDE)



def iki_zaman_asimi(ileti="ağ hatası: zaman aşımı"):
    """Zaman aşımı + yeniden denemenin zaman aşımı (ag.Erisim zaman aşımında bir kez yeniden dener)."""
    return (AgHatasi(ileti), AgHatasi(ileti))

class SahteCikarici:
    def __init__(self, metin=PDF_METNI, hata=None):
        self.metin, self.hata, self.cagri = metin, hata, 0

    def __call__(self, veri):
        self.cagri += 1
        assert veri.startswith(b"%PDF")
        if self.hata is not None:
            raise self.hata
        return self.metin


def tertipler(t) -> list[str]:
    return [u.rsplit("=", 1)[1] if "Tertip=" in u else u.rsplit("/", 1)[1] for _, u, _, _ in t.cagrilar]


class Kayit(unittest.TestCase):
    def test_kisaltma_turkce_buyuk_harf(self):
        for girdi in ("iik", "İİK", "IIK", "İ.İ.K.", " i i k "):
            with self.subTest(girdi=girdi):
                self.assertEqual(kisaltma_coz(girdi), 2004)
        self.assertEqual([kisaltma_coz(x) for x in ("hmk", "Tbk", "tmk", "Tebligat", "tebligat kanunu", "HARÇLAR", "harclar")],
                         [6100, 6098, 4721, 7201, 7201, 492, 492])
        for yok in ("", "   ", "XYZ", None, "Deneme Usulü Kanunu"):
            self.assertIsNone(kisaltma_coz(yok))

    def test_tertip_adaylari(self):
        self.assertEqual(tertip_adaylari(9999), (5, 3, 4))
        self.assertEqual(tertip_adaylari(7201), (3, 5, 4))
        self.assertEqual(tertip_adaylari(213), (4, 5, 3))
        self.assertEqual(OZEL_TERTIP[7201], 3)

    def test_rg_gunluk_linki(self):
        self.assertEqual(rg_gunluk_linki("4/2/2099"), "https://www.resmigazete.gov.tr/eskiler/2099/02/20990204.htm")
        self.assertEqual(rg_gunluk_linki("04.12.2098"), "https://www.resmigazete.gov.tr/eskiler/2098/12/20981204.htm")
        for kotu in (None, "", "31/2/2099", "2099", "1/1/1800"):
            self.assertIsNone(rg_gunluk_linki(kotu))


class TertipYedegi(Taban):
    def test_302_hata_sayfasi_sonraki_tertip(self):
        i, t = self.kur(HATA_302, sayfa(9999))
        kimlik, bilgi = i.coz("9999")
        self.assertEqual((kimlik, bilgi["yol"]), (Kimlik(1, 3, 9999), "numara"))
        self.assertEqual(tertipler(t), ["5", "3"])
        self.assertIn("1.5.9999: bu tertipte yok", bilgi["denemeler"])
        self.assertFalse((self.kok / "durum" / "mevzuat_engel.json").exists())       # hata sayfası engel değildir
        s = i.madde_getir("9999", "2", cozum=(kimlik, bilgi))                         # belge bellekte: yeni istek yok
        self.assertEqual((s.kimlik.dize, s.ilk_satir, len(t.cagrilar)), ("1.3.9999", "MADDE 2- (1) Uydurma ikinci hüküm.", 2))
        i2, t2 = self.kur()
        self.assertEqual(i2.coz("9999")[0], Kimlik(1, 3, 9999))                      # numara -> kimlik önbelleği
        self.assertEqual(t2.cagrilar, [])

    def test_mutlak_location_da_hata_sayfasi(self):
        mutlak = (302, {"Location": "https://www.mevzuat.gov.tr/anasayfa/error?code=x"}, b"")
        i, t = self.kur(mutlak, mutlak, sayfa(9999))
        self.assertEqual(i.coz("9999")[0], Kimlik(1, 4, 9999))
        self.assertEqual(tertipler(t), ["5", "3", "4"])

    def test_en_cok_uc_istek(self):
        i, t = self.kur(HATA_302, HATA_302, HATA_302)
        with self.assertRaises(CozumHatasi) as c:
            i.coz("9999")
        self.assertEqual(len(t.cagrilar), 3)
        self.assertIn("1.4.9999: bu tertipte yok", str(c.exception))
        self.assertFalse((self.kok / "durum" / "mevzuat_engel.json").exists())

    def test_numara_tutmazsa_sonraki_tertip(self):
        i, t = self.kur(sayfa(1234), sayfa(9999))
        self.assertEqual(i.coz("9999")[0], Kimlik(1, 3, 9999))
        self.assertEqual(tertipler(t), ["5", "3"])

    def test_kisaltma_tablodaki_tertiple_baslar(self):
        i, t = self.kur(sayfa(7201, "UYDURMA TEBLİGAT KANUNU[1]"), RG_200)
        k = kart_uret(i, "Tebligat", "1")
        self.assertEqual((k.durum, k.kimlik, k.kanun_no), (Durum.OKUNDU, "1.3.7201", "7201"))
        self.assertEqual(tertipler(t)[0], "3")
        i2, t2 = self.kur(HATA_302, sayfa(2004))
        self.assertEqual(i2.coz("iik")[0], Kimlik(1, 5, 2004))                       # tablo: 3 -> yok -> 5
        self.assertEqual(tertipler(t2), ["3", "5"])

    def test_baska_yere_302_engeldir(self):
        i, t = self.kur((302, {"Location": "https://baska.ornek.test/giris"}, b""))
        with self.assertRaises(ErisimSiniriHatasi) as c:
            i.coz("9999")
        self.assertIn("yönlendirme", c.exception.neden)
        self.assertEqual(len(t.cagrilar), 1)
        self.assertTrue((self.kok / "durum" / "mevzuat_engel.json").exists())
        i2, t2 = self.kur((302, {}, b""))                                               # Location yok: engel
        with self.assertRaises(ErisimSiniriHatasi):
            i2.belge(Kimlik(1, 5, 9998))

    def test_acik_kimlik_hata_sayfasi_cozum_hatasi(self):
        i, t = self.kur(HATA_302)
        with self.assertRaises(TertipteYok):
            kart_uret(i, "1.5.9999", "1")
        with self.assertRaises(CozumHatasi):                                           # bellekte: yeni istek yok
            i.belge(KIMLIK_5)
        self.assertEqual(len(t.cagrilar), 1)

    def test_aramada_ag_hatasi_pdf_yedegi_ve_butce(self):
        i, t = self.kur(*iki_zaman_asimi("ağ hatası: zaman aşımı"), HATA_302, sayfa(9999))
        self.assertEqual(i.coz("9999")[0], Kimlik(1, 3, 9999))
        self.assertEqual(tertipler(t), ["5", "5", "1.5.9999.pdf", "3"])                 # zaman aşımında bir yeniden deneme; toplam 4 istek

    def test_aramada_engel_durur(self):
        i, t = self.kur((429, {}, b""), (429, {}, b""))                              # 429: bir kez beklenip yinelenir
        k = kart_uret(i, "9999", "1")
        self.assertEqual((k.durum, k.kimlik), (Durum.ERISILEMEDI, None))
        self.assertEqual(len(t.cagrilar), 2)                                           # engelde PDF de denenmez


KIMLIK_5 = Kimlik(1, 5, 9999)


class PdfYedegi(Taban):
    def kur_pdf(self, *yanitlar, cikarici=None, **ek):
        c = cikarici or SahteCikarici()
        i, t = self.kur(*yanitlar, pdf_cikarici=c, **ek)
        return i, t, c

    def test_html_zaman_asimi_pdf_yolu(self):
        i, t, c = self.kur_pdf(*iki_zaman_asimi("ağ hatası: zaman aşımı"), PDF_YANITI, RG_200)
        k = kart_uret(i, "1.5.9999", "2", rg_denetle=True)
        self.assertEqual((k.durum, k.yol, k.kanun_no, k.kenar_basligi), (Durum.OKUNDU, "PDF", "9999", "Tanımlar"))
        self.assertIn("resmî PDF'ten", k.durum_nedeni)
        self.assertIn(PDF_NOTU, k.uyarilar)
        self.assertEqual([y for y, _, _, _ in t.cagrilar], ["GET", "GET", "GET", "HEAD"])   # HTML (bir yeniden deneme), PDF, RG
        self.assertEqual(c.cagri, 1)
        self.assertEqual(MevzuatKarti.sozlukten(k.sozluk()), k)
        self.assertIn("metin resmî PDF'ten alındı", atif_listesi([k]).kaynak_linkleri)
        i2, t2, _ = self.kur_pdf()
        s = i2.madde_getir(KIMLIK_5, "1")                                              # PDF metni önbellekten
        self.assertEqual((s.yol, s.onbellekten, t2.cagrilar), ("PDF", True, []))

    def test_maddesiz_html_pdf_yolu(self):
        i, t, _ = self.kur_pdf(metin_yaniti(b"<p>bos</p>"), PDF_YANITI)
        s = i.madde_getir(KIMLIK_5, "geçici 1")
        self.assertEqual((s.yol, s.bulundu, s.ilk_satir), ("PDF", True, "GEÇİCİ MADDE 1- (1) Uydurma geçiş hükmü."))

    def test_pdf_hatalari(self):
        durumlar = (
            ((200, {"Content-Type": "text/html"}, b"<html>captcha</html>"), ErisimSiniriHatasi),
            ((200, {"Content-Type": "application/pdf"}, b"bozuk"), KaynakHatasi),
            ((200, {"Content-Type": "application/pdf", "Content-Length": "999"}, PDF_GOVDE), KaynakHatasi),   # eksik gövde
        )
        for yanit, sinif in durumlar:
            with self.subTest(sinif=sinif.__name__):
                i, _, _ = self.kur_pdf(yanit, onbellek=False)
                with self.assertRaises(sinif):
                    i._pdf_getir(KIMLIK_5)
                i, _, _ = self.kur_pdf(metin_yaniti(b"<p>bos</p>"), yanit, onbellek=False)
                b, _, _ = i.belge(KIMLIK_5)                                            # maddesiz HTML + PDF hatası
                self.assertEqual((b.yol, b.maddeler), ("HTML", ()))
                self.assertTrue(any("PDF yedeği alınamadı" in u for u in b.uyarilar))
        for hata, ileti in ((ImportError("yok"), "pypdf kurulu değil"), (ValueError("x"), "ValueError")):
            i, _, _ = self.kur_pdf(*iki_zaman_asimi("ağ hatası: zaman aşımı"), PDF_YANITI, cikarici=SahteCikarici(hata=hata),
                                   onbellek=False)
            with self.assertRaises(AgHatasi) as c:                                     # HTML ağ hatası + PDF hatası
                i.belge(KIMLIK_5)
            self.assertIn(ileti, str(c.exception))
            self.assertIn("PDF yedeği de alınamadı", str(c.exception))

    def test_html_engelinde_pdf_denenmez(self):
        i, t, c = self.kur_pdf((403, {}, b""))
        with self.assertRaises(ErisimSiniriHatasi):
            i.belge(KIMLIK_5)
        self.assertEqual((len(t.cagrilar), c.cagri), (1, 0))

    def test_ayni_istek_yinelenmez_bagimsiz_pdf_istegi_atilir(self):
        i, t, _ = self.kur_pdf(*iki_zaman_asimi("ağ hatası: zaman aşımı"), *iki_zaman_asimi("ağ hatası: zaman aşımı"), onbellek=False)
        k1 = kart_uret(i, "1.5.9999", "1")
        k2 = kart_uret(i, "1.5.9999", "2")
        self.assertEqual((k1.durum, k2.durum), (Durum.ERISILEMEDI, Durum.ERISILEMEDI))
        self.assertEqual(len(t.cagrilar), 4)                     # HTML + PDF, her biri bir yeniden deneme; ikinci kart ağa gitmedi
        self.assertIn("yeniden atılmadı", k2.durum_nedeni)


class PdfBolme(unittest.TestCase):
    def setUp(self):
        self.b = pdf_ayristir(PDF_METNI)

    def test_kunye_ve_maddeler(self):
        k = self.b.kunye
        self.assertEqual((k.ad, k.numara, k.rg_tarihi, k.rg_sayisi), ("UYDURMA DENEME KANUNU", "9999", "3/2/2099", "99999"))
        self.assertEqual([m.anahtar.etiket for m in self.b.maddeler],
                         ["MADDE 1", "MADDE 2", "MADDE 2/A", "EK MADDE 1", "GEÇİCİ MADDE 1", "MADDE 3"])
        self.assertEqual((self.b.yol, self.b.tablo_var), ("PDF", True))
        self.assertTrue(self.b.islenemeyen)
        self.assertEqual([m.baslik for m in self.b.maddeler],
                         ["Amaç", "Tanımlar", "Ek uydurma hüküm", "", "Geçiş", "Yürürlük"])

    def test_fikra_bent_ve_bitis(self):
        m1 = self.b.madde("1")
        self.assertEqual([f.no for f in m1.fikralar], [1, 2])
        self.assertEqual(m1.fikralar[0].metin, "MADDE 1- (1) Bu Kanunun amacı uydurma bir denemedir.")
        m2 = self.b.madde("2")
        self.assertEqual(m2.metin, "MADDE 2- (1) Bu Kanunda geçen;\na) Deneme: Uydurma işlemi,\nb) Sınama: Uydurma "
                                   "denetimi, ifade eder.")                          # sonraki kenar başlığı karışmaz
        son = self.b.madde("3")
        self.assertEqual(son.metin, "MADDE 3- (1) Bu Kanun yayımı tarihinde yürürlüğe girer.")   # işlenemeyen bölüm karışmaz
        self.assertFalse(son.bitis_belirsiz)
        self.assertEqual(madde_ilk_satiri(self.b.madde("ek 1")), "EK MADDE 1- (1) Uydurma ek madde.")
        self.assertIsNone(madde_ilk_satiri(None))

    def test_dipnot_satiri_uyarisi(self):
        from hukukkit.mevzuat.pdf import madde_uyarilari
        self.assertIn(DIPNOT_UYARISI, madde_uyarilari(self.b.madde("2/A")))
        self.assertEqual(madde_uyarilari(self.b.madde("1")), ())

    def test_son_madde_bitisi_bulunamazsa_kesik(self):
        from hukukkit.mevzuat.pdf import madde_uyarilari
        metin = PDF_METNI.split("1/2/2099 TARİHLİ")[0]
        b = pdf_ayristir(metin)
        son = b.madde(MaddeAnahtari("MADDE", 3))
        self.assertTrue(son.bitis_belirsiz)
        self.assertIn(BITIS_UYARISI, madde_uyarilari(son))
        self.assertFalse(b.madde("2").bitis_belirsiz)

    def test_uzun_madde_kesilmez(self):
        uzun = "MADDE 1- (1) " + " ".join(["uydurma"] * 2000) + ".\nMADDE 2- (1) Son.\n"
        b = pdf_ayristir(uzun)
        self.assertGreater(len(b.madde("1").metin), 10000)                           # 2500 karakter kesmesi yok
        self.assertEqual(pdf_ayristir("").maddeler, ())


if __name__ == "__main__":
    unittest.main()
