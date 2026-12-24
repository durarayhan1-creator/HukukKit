"""Yargıtay Karar Arama kaydı (karar/kayit.py) testleri. Ağsız; YALNIZ UYDURMA VERİ (99./98. daire, 2097-2099 yılları)."""
import _yol  # noqa: F401

import datetime as dt
import plistlib
import tempfile
import unittest
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from unittest import mock

from hukukkit.karar import kart as kart_mod
from hukukkit.karar import kayit
from hukukkit.karar.kayit import (KAYNAK_KAYIT, SITE, KayitOgesi, YerelDosyaHatasi, karar_sayfasi_oku, karardan_kart,
                                  liste_kartlari, ogeden_kart, ogeyi_aramaogesine, sonuc_listesi_oku, tarih_normal)
from hukukkit.karar.tipler import Durum
from hukukkit.mevzuat.yerel import KokluYol

ORNEK = Path(__file__).resolve().parent / "ornekler" / "yargitay"
ARAMA = (ORNEK / "arama.html").read_bytes()
KARAR = (ORNEK / "karar.html").read_bytes()
DOGRULAMA = (ORNEK / "dogrulama.html").read_bytes()
U1 = "00000000-0000-4000-8000-000000000001"
UAA = "00000000-0000-4000-8000-0000000000aa"


def webarchive(html: bytes, adres: str = "https://karararama.yargitay.gov.tr/", alt: tuple = ()) -> bytes:
    return plistlib.dumps({
        "WebMainResource": {"WebResourceData": html, "WebResourceURL": adres, "WebResourceMIMEType": "text/html",
                            "WebResourceTextEncodingName": "UTF-8", "WebResourceFrameName": ""},
        "WebSubresources": [{"WebResourceURL": a, "WebResourceData": b"", "WebResourceMIMEType": "text/javascript"}
                            for a in alt],
    }, fmt=plistlib.FMT_BINARY)


def mhtml(html: bytes, adres: str) -> bytes:
    ileti = MIMEMultipart("related")
    ileti["Snapshot-Content-Location"] = adres
    parca = MIMEText(html.decode("utf-8"), "html", "utf-8")
    parca["Content-Location"] = adres
    ileti.attach(parca)
    return ileti.as_bytes()


class Tarih(unittest.TestCase):
    def test_bicimler(self):
        for ham in ("01/02/2099", "1.2.2099", "01-02-2099", "2099-02-01", "2099-02-01T00:00:00Z"):
            self.assertEqual(tarih_normal(ham), "01.02.2099", ham)

    def test_gecersiz(self):
        for ham in ("31/02/2097", "2099/02/01", "", None, "01.13.2099", "abc"):
            self.assertIsNone(tarih_normal(ham), ham)


class Liste(unittest.TestCase):
    def test_html_liste(self):
        s = sonuc_listesi_oku(ARAMA)
        self.assertEqual((s.bicim, s.toplam_bildirilen, s.sorgu, s.siralama), ("HTML", 1234, "örnek terim", "alaka"))
        self.assertFalse(s.dogrulama_sayfasi or s.hata_sayfasi)
        self.assertEqual(len(s.ogeler), 3)
        o1, o2, o3 = s.ogeler
        self.assertEqual((o1.sira, o1.daire, o1.esas_no, o1.karar_no, o1.karar_tarihi, o1.kimlik, o1.eslesme),
                         (1, "99. Hukuk Dairesi", "2099/1", "2099/11", "01.02.2099", U1, "tam eşleşme"))
        self.assertEqual(o1.link, f"{SITE}/kararlar/{U1}")
        self.assertEqual((o2.daire, o2.karar_tarihi, o2.eslesme), ("(Kapatılan) 98. Hukuk Dairesi", "31.12.2098",
                                                                   "benzer eşleşme"))
        self.assertEqual((o3.esas_no, o3.karar_tarihi, o3.eslesme), ("2097/9-3", None, "tam ifade"))
        self.assertIn("karar tarihi çözülemedi", o3.kunye_uyarisi)
        self.assertTrue(any("1234 sonuç" in n for n in s.notlar))
        self.assertEqual(len(s.ozet), 16)

    @_yol.dosya_ister
    def test_yol_sonuca_yazilmaz(self):
        with tempfile.TemporaryDirectory() as d:
            yol = Path(d) / "gizli-ad-ornegi.html"
            yol.write_bytes(ARAMA)
            s = sonuc_listesi_oku(yol)
            self.assertNotIn("gizli-ad-ornegi", repr(s))
            self.assertNotIn(d, repr(s))
            k = KokluYol(Path(d).resolve(), ("gizli-ad-ornegi.html",))
            self.assertEqual(len(sonuc_listesi_oku(k).ogeler), 3)

    def test_webarchive_ve_mhtml(self):
        s = sonuc_listesi_oku(webarchive(ARAMA))
        self.assertEqual((s.bicim, len(s.ogeler)), ("webarchive", 3))
        m = sonuc_listesi_oku(mhtml(ARAMA, SITE + "/?q=x"))
        self.assertEqual((m.bicim, len(m.ogeler)), ("MHTML", 3))

    def test_tarih_siralamasi(self):
        html = ARAMA.replace(b'label is-active" id="yargi-sort-switch-relevance"', b'label" id="yargi-sort-switch-relevance"')
        html = html.replace(b'label" id="yargi-sort-switch-date"', b'label is-active" id="yargi-sort-switch-date"')
        self.assertEqual(sonuc_listesi_oku(html).siralama, "tarih")

    def test_baglantisiz_kunye_satirlari(self):
        html = ("<html><body><div class='yargi-results-list'><p>#1 Yargıtay 99. Ceza Dairesi, 2099/2 Esas, 2099/3 Karar, "
                "05.06.2099 tarihli karar</p></div></body></html>").encode()
        s = sonuc_listesi_oku(html)
        self.assertEqual(len(s.ogeler), 1)
        o = s.ogeler[0]
        self.assertEqual((o.daire, o.kimlik, o.link, o.karar_tarihi), ("99. Ceza Dairesi", None, None, "05.06.2099"))
        self.assertIn(kayit.LINK_YOK_NOTU, s.notlar)

    def test_bos_liste(self):
        html = (b"<html><body><div class='yargi-app'><p class='yargi-stats'><strong>0</strong> sonu\xc3\xa7</p>"
                b"<div class='yargi-results-list'></div></div></body></html>")
        s = sonuc_listesi_oku(html)
        self.assertEqual((s.ogeler, s.toplam_bildirilen, s.hata_sayfasi), ((), 0, False))
        self.assertIn("sayfada sonuç yok", s.notlar)

    def test_dogrulama_sayfasi(self):
        for veri in (DOGRULAMA, webarchive(DOGRULAMA)):
            s = sonuc_listesi_oku(veri)
            self.assertTrue(s.dogrulama_sayfasi)
            self.assertEqual((s.ogeler, s.neden), ((), "doğrulama sayfası kaydedilmiş"))
            self.assertEqual(liste_kartlari(s), [])

    def test_dogrulama_alt_kaynaktan(self):
        s = sonuc_listesi_oku(webarchive(ARAMA, alt=("https://www.google.com/recaptcha/api.js",)))
        self.assertTrue(s.dogrulama_sayfasi)

    def test_captcha_sozcugu_tek_basina_dogrulama_degil(self):
        html = ARAMA.replace(b"uydurma \xc3\xb6zet", b"captcha recaptcha sozcukleri")
        self.assertFalse(sonuc_listesi_oku(html).dogrulama_sayfasi)

    def test_hata_sayfasi(self):
        html = "<html><body><div class='yargi-app'><div role='alert'>Çok fazla istek gönderildi. Lütfen bekleyin.</div></div></body></html>"
        s = sonuc_listesi_oku(html.encode())
        self.assertTrue(s.hata_sayfasi)
        self.assertIn("hata sayfası kaydedilmiş", s.neden)
        waf = b"<html><head><title>Request Rejected</title></head><body>The requested URL was rejected.</body></html>"
        self.assertTrue(sonuc_listesi_oku(waf).hata_sayfasi)

    def test_uygulama_kabugu(self):
        kabuk = b'<!doctype html><html><head><title>Karar Arama</title></head><body><div id="root"></div></body></html>'
        s = sonuc_listesi_oku(kabuk)
        self.assertTrue(s.hata_sayfasi)
        self.assertIn("uygulama kabuğu", s.neden)

    def test_baska_site(self):
        with self.assertRaises(YerelDosyaHatasi):
            sonuc_listesi_oku(b"<html><body><p>baska bir sayfa</p></body></html>")

    def test_bozuk_dosyalar(self):
        for veri in (b"", b"   ", b"bplist00bozuk", b"\x00\x01\x02 duz ikili", "yalnız metin".encode()):
            with self.assertRaises(YerelDosyaHatasi, msg=repr(veri)):
                sonuc_listesi_oku(veri)
        with self.assertRaises(YerelDosyaHatasi):
            sonuc_listesi_oku(plistlib.dumps(["liste"], fmt=plistlib.FMT_BINARY))
        with self.assertRaises(YerelDosyaHatasi):
            sonuc_listesi_oku(12345)
        with self.assertRaises(YerelDosyaHatasi):
            sonuc_listesi_oku(Path(tempfile.gettempdir()) / "hukukkit-olmayan-dosya-xyz.html")

    def test_cok_buyuk(self):
        with mock.patch.object(kayit, "EN_BUYUK_DOSYA", 100):
            with self.assertRaisesRegex(YerelDosyaHatasi, "çok büyük"):
                sonuc_listesi_oku(ARAMA)
            with tempfile.TemporaryDirectory() as d:
                yol = Path(d) / "a.html"
                yol.write_bytes(ARAMA)
                with self.assertRaisesRegex(YerelDosyaHatasi, "çok büyük"):
                    sonuc_listesi_oku(yol)


class Karar(unittest.TestCase):
    def test_html_karar(self):
        k = karar_sayfasi_oku(KARAR)
        self.assertEqual((k.daire, k.esas_no, k.karar_no, k.karar_tarihi), ("99. Hukuk Dairesi", "2099/1", "2099/11",
                                                                             "01.02.2099"))
        self.assertEqual((k.karar_turu, k.dava_turu), ("ÖRNEK TÜR", "Örnek Dava Türü"))
        self.assertEqual((k.kimlik, k.link), (UAA, f"{SITE}/kararlar/{UAA}"))     # "saved from url" yorumundan
        self.assertIn("İçtihat Metni", k.metin)
        self.assertIn("iç içe öğe", k.metin)
        self.assertIn("oybirliğiyle karar verildi", k.metin)
        self.assertIn("Örnek sözcükler", k.metin)                                   # <mark> boşluğu korunur
        self.assertNotIn("YAZDIRMA KOPYASI", k.metin)
        self.assertIsNone(k.kunye_uyarisi)

    def test_webarchive_adresten_kimlik(self):
        govde = KARAR.replace(UAA.encode(), b"ffffffff-0000-4000-8000-000000000000")   # yorumdaki adres geçersiz kılınır
        k = karar_sayfasi_oku(webarchive(govde, adres=f"{SITE}/kararlar/{UAA}?q=x"))
        self.assertEqual((k.bicim, k.kimlik), ("webarchive", UAA))

    def test_kimliksiz_kayit(self):
        govde = KARAR.replace(b"<!-- saved from url=(0080)", b"<!-- ")
        k = karar_sayfasi_oku(webarchive(govde))
        self.assertIsNone(k.kimlik)
        self.assertIn(kayit.LINK_YOK_NOTU, k.notlar)
        kart = karardan_kart(k, "2099-01-01T00:00:00Z")
        self.assertEqual(kart.resmi_link, SITE)
        self.assertIsNone(kart.kimlik)
        self.assertIn("doğrulanamadı", kart.durum_nedeni)

    def test_yabanci_adres_kimlik_sayilmaz(self):
        govde = KARAR.replace(b"https://karararama.yargitay.gov.tr/kararlar/", b"https://ornek.invalid/kararlar/")
        self.assertIsNone(karar_sayfasi_oku(govde).kimlik)

    def test_kunye_uyusmazligi(self):
        govde = KARAR.replace(b"<dd>2099/11</dd>", b"<dd>2099/12</dd>")
        self.assertIn("karar no", karar_sayfasi_oku(govde).kunye_uyarisi)

    def test_metinsiz_karar(self):
        govde = KARAR.split(b'<div class="karar-content"')[0] + b"</article></div></body></html>"
        k = karar_sayfasi_oku(govde)
        self.assertIsNone(k.metin)
        self.assertIn("karar metni kayıtta bulunamadı", k.notlar)
        self.assertEqual(karardan_kart(k).durum, Durum.YALNIZ_KUNYE)

    def test_dogrulama_ve_hata(self):
        k = karar_sayfasi_oku(DOGRULAMA)
        self.assertTrue(k.dogrulama_sayfasi)
        kart = karardan_kart(k)
        self.assertEqual((kart.durum, kart.durum_nedeni, kart.kaynak), (Durum.ERISILEMEDI, "doğrulama sayfası kaydedilmiş",
                                                                      KAYNAK_KAYIT))
        h = karar_sayfasi_oku("<html><body><div class='yargi-app'>Aranan kayıt bulunamadı.</div></body></html>".encode())
        self.assertTrue(h.hata_sayfasi)
        self.assertEqual(karardan_kart(h).durum, Durum.ERISILEMEDI)
        with self.assertRaises(YerelDosyaHatasi):
            karar_sayfasi_oku(b"<html><body>ilgisiz</body></html>")


class Donusum(unittest.TestCase):
    def test_aramaogesi(self):
        o = sonuc_listesi_oku(ARAMA).ogeler[1]
        a = ogeyi_aramaogesine(o)
        self.assertEqual((a.kimlik, a.mahkeme, a.mahkeme_turu, a.kaynak, a.sunucu_sirasi),
                         ("yargitay-site:00000000-0000-4000-8000-000000000002", "98. Hukuk Dairesi", "yargitay",
                          KAYNAK_KAYIT, 2))
        bos = ogeyi_aramaogesine(KayitOgesi(None, "99. Hukuk Dairesi", "2099/1", None, None, None, None))
        self.assertEqual((bos.kimlik, bos.sunucu_sirasi), ("", 1))

    def test_ogeden_kart(self):
        o = sonuc_listesi_oku(ARAMA).ogeler[0]
        kart = ogeden_kart(o, "2099-01-01T00:00:00Z")
        self.assertEqual((kart.durum, kart.resmi_link, kart.kaynak, kart.kimlik),
                         (Durum.YALNIZ_KUNYE, f"{SITE}/kararlar/{U1}", KAYNAK_KAYIT, f"yargitay-site:{U1}"))
        self.assertEqual(len(liste_kartlari(sonuc_listesi_oku(ARAMA))), 3)

    def test_karardan_kart_okundu(self):
        k = karar_sayfasi_oku(KARAR)
        with mock.patch.object(kart_mod, "bugun", return_value=dt.date(2100, 1, 1)):
            kart = karardan_kart(k, "2100-01-01T00:00:00Z")
        self.assertEqual(kart.durum, Durum.OKUNDU, kart.durum_nedeni)
        self.assertEqual((kart.resmi_link, kart.kaynak, kart.kunye.mahkeme_turu),
                         (f"{SITE}/kararlar/{UAA}", KAYNAK_KAYIT, "yargitay"))

    def test_gelecek_tarih_okundu_olmaz(self):
        with mock.patch.object(kart_mod, "bugun", return_value=dt.date(2026, 11, 26)):
            kart = karardan_kart(karar_sayfasi_oku(KARAR))
        self.assertEqual(kart.durum, Durum.YALNIZ_KUNYE)
        self.assertIn("gelecekte", kart.durum_nedeni)


class AgsizModul(unittest.TestCase):
    def test_ag_ice_aktarilmaz(self):
        kaynak = Path(kayit.__file__).read_text(encoding="utf-8")
        self.assertNotIn("import ag", kaynak)
        self.assertNotIn("from hukukkit import ag", kaynak)
        self.assertNotIn("urllib.request", kaynak)
        self.assertFalse(hasattr(kayit, "ag"))


if __name__ == "__main__":
    unittest.main()
