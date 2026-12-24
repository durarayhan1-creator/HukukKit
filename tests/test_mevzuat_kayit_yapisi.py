"""Tarayıcıdan kaydedilmiş gerçek mevzuat sayfasında görülen YAPI (metin değil) için testler. Kayıt uydurmadır:
tests/fixtures/mevzuat/sentetik-kayit.html. Gözlenen yapı: kalınlık CSS sınıfından ve font-weight:normal span'ları;
dipnot işareti href'siz <a name="_ftnrefN" title="[N] …">; bazı paragraflar <pre>; tek başına "(Başlığı ile Birlikte
Değişik: …)" madde başı; birden çok paragrafa bölünmüş yürürlük tablosu başlığı; webarchive alt çerçevesi."""
import _yol  # noqa: F401

import plistlib
import tempfile
import unittest
from pathlib import Path

from hukukkit.mevzuat.ayristir import ayristir, bolum_raporu, madde_notlari
from hukukkit.mevzuat.kart import kart_dosyadan
from hukukkit.mevzuat.tipler import NotSinifi
from hukukkit.karar.tipler import Durum

KAYIT = (_yol.FIXTURES / "mevzuat" / "sentetik-kayit.html").read_text(encoding="utf-8")


class KayitYapisi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b = ayristir(KAYIT)

    def test_butun_bolumler_bulunur(self):
        self.assertEqual(bolum_raporu(self.b), ())
        self.assertEqual((self.b.kunye.ad, self.b.kunye.numara), ("DENEME KAYIT KANUNU", "9999"))
        self.assertEqual([m.anahtar.etiket for m in self.b.maddeler], ["MADDE 1", "MADDE 2", "MADDE 3", "MADDE 4", "GEÇİCİ MADDE 1"])

    def test_css_sinifindan_kalinlik_ve_normal_span(self):
        self.assertEqual(self.b.madde(2).baslik, "Sınıftan kalın başlık")
        self.assertTrue(self.b.madde(2).metin.startswith("MADDE 2- (1) Uydurma fıkra."))

    def test_hrefsiz_dipnot_isareti_ve_title_yedegi(self):
        m = self.b.madde(1)
        self.assertEqual(m.baslik, "Kalın etiketli başlık")             # işaret başlığın kalınlığını bozmaz, metinden atılır
        self.assertEqual(m.dipnotlar, (2,))                              # kenar başlığındaki dipnot maddeye bağlanır
        self.assertIn("değiştirilmiştir", self.b.dipnotlar[2])           # dipnot bölümünde yok: title yedeği
        self.assertTrue(self.b.dipnotlar[1].startswith("Bu bölüm başlığına"))
        self.assertNotIn(1, {n for x in self.b.maddeler for n in x.dipnotlar})    # bölüm başlığındaki dipnot maddeye düşmez

    def test_pre_paragraflari(self):
        m = self.b.madde(3)
        self.assertEqual(m.baslik, "Pre ile gelen başlık")
        self.assertEqual(m.metin.split("\n"), ["MADDE 3- (1) Pre ile gelen uydurma fıkra;", "a) Uydurma bent."])

    def test_tek_basina_not_satiri_ilk_fikraya_katilir(self):
        m = self.b.madde(4)
        self.assertEqual([f.no for f in m.fikralar], [1, 2])
        self.assertTrue(m.fikralar[0].metin.startswith("MADDE 4- (Başlığı ile Birlikte Değişik:"))
        self.assertEqual(m.baslik, "Birlikte değişen başlık")
        notlar = madde_notlari(self.b, m)
        self.assertEqual(notlar[0].kaynak, "madde_ici")
        self.assertEqual(notlar[0].sinif, NotSinifi.BILGI)

    def test_ek_cumle_madde_ici_not(self):
        ici = [n for n in madde_notlari(self.b, self.b.madde(2)) if n.kaynak == "madde_ici"]
        self.assertEqual([(n.sinif, n.metin[:10]) for n in ici], [(NotSinifi.BILGI, "(Ek cümle:")])

    def test_bolunmus_tablo_basligi_ve_islenemeyen(self):
        self.assertTrue(self.b.tablo_var)
        self.assertEqual(len(self.b.tablo), 1)                           # tarihsiz satır (yayımı tarihinden …) sayılmaz
        self.assertEqual(len(self.b.islenemeyen), 1)                     # tablo başlığının ilk satırı işlenemeyene karışmaz
        self.assertEqual(self.b.madde("geçici 1").baslik, "")

    def test_webarchive_alt_cerceve_karti(self):
        arsiv = {"WebMainResource": {"WebResourceData": b"<html><body><iframe id='mevzuatDetayIframe' "
                                     b"src='/anasayfa/MevzuatFihristDetayIframe?MevzuatTur=1&amp;MevzuatNo=9999&amp;MevzuatTertip=5'>"
                                     b"</iframe></body></html>"},
                 "WebSubframeArchives": [{"WebMainResource": {"WebResourceData": KAYIT.encode("utf-8")}}]}
        with tempfile.TemporaryDirectory() as g:
            yol = Path(g) / "kayit.webarchive"
            yol.write_bytes(plistlib.dumps(arsiv, fmt=plistlib.FMT_BINARY))
            k = kart_dosyadan(yol, "9999", "4")
        self.assertEqual((k.durum, k.yol, k.kimlik), (Durum.OKUNDU, "yerel dosya", "1.5.9999"))
        self.assertIn("(Başlığı ile Birlikte Değişik:", k.metin)                              # ibare metinde aynen
        self.assertEqual([e for e in k.eksik_bolumler if "bulunamadı" in e], [])


if __name__ == "__main__":
    unittest.main()
