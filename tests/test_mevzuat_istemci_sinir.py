"""mevzuat/kayit.py, istemci.py ve pdf.py sınır durumları: tür, bütçe, belirsiz yokluk, önbellek, Resmî Gazete, PDF satır
düzeni. Ağsız: sahte taşıyıcı. YALNIZ UYDURMA METİN."""
import _yol  # noqa: F401

import json
import unittest

from test_mevzuat_istemci import (HTML, KIMLIK, RG_GUNLUK, Taban, arama_yaniti, iki_zaman_asimi, kayit,
                                  metin_yaniti)
from test_mevzuat_tertip_pdf import PDF_GOVDE, PDF_METNI, PDF_YANITI, SahteCikarici, sayfa

from hukukkit import ag
from hukukkit.hatalar import AgHatasi, CozumHatasi, ErisimSiniriHatasi, KaynakHatasi, SorguReddedildi
from hukukkit.mevzuat.istemci import RgYok, TertipteYok, sade
from hukukkit.mevzuat.kayit import ES_ANLAMLILAR, KISALTMALAR, kisaltma_coz
from hukukkit.mevzuat.pdf import dipnot_ayir, madde_uyarilari, pdf_ayristir, pdf_metni
from hukukkit.mevzuat.tipler import RG_ANA_SAYFA, Kimlik

BOS_HTML = metin_yaniti(b"<p>bos</p>")
PDF_404 = (404, {}, b"")
RG_ADRES = RG_ANA_SAYFA + "eskiler/2099/02/20990203.htm"


class Kayit(unittest.TestCase):
    def test_asil_kisaltmalar_buyuk_harf_ve_cakismasiz(self):
        for ad, no in KISALTMALAR.items():
            with self.subTest(ad=ad):
                self.assertTrue(ad.isupper())
                self.assertEqual(kisaltma_coz(ad), no)
                self.assertEqual(kisaltma_coz(ad.lower().replace("i̇", "i")), no)
        self.assertFalse(KISALTMALAR.keys() & ES_ANLAMLILAR.keys())

    def test_yazim_bicimleri(self):
        for girdi, no in (("T. C. Anayasası", 2709), ("H M K", 6100), ("iş   kanunu", 4857), ("IS KANUNU", 4857)):
            with self.subTest(girdi=girdi):
                self.assertEqual(kisaltma_coz(girdi), no)
        for yok in ("TapuK", "KHK", "CBK", "BK", 6100):
            self.assertIsNone(kisaltma_coz(yok))


class Arama(Taban):
    def test_istek_atmadan_ret(self):
        i, t = self.kur()
        for cagri in (lambda: i.arama("x" * 301), lambda: i.arama("x", adet=True), lambda: i.arama("x", adet=0),
                      lambda: i.arama("x", "khk"), lambda: i.belge("1.5.9999"), lambda: i.rg_belgesi("https://ornek.test/")):
            with self.assertRaises(SorguReddedildi):
                cagri()
        self.assertEqual(t.cagrilar, [])

    def test_yanit_siniflari(self):
        json_turu = {"Content-Type": "application/json"}
        for govde, sinif in ((b"\xef\xbb\xbf <html>", ErisimSiniriHatasi), (b"{bozuk", ErisimSiniriHatasi),
                             (b"[]", ErisimSiniriHatasi), (b'{"data": null}', KaynakHatasi)):
            with self.subTest(govde=govde):
                i, _ = self.kur((200, json_turu, govde), onbellek=False)
                with self.assertRaises(sinif):
                    i.arama("deneme")

    def test_eksik_kayit_atlanir_alanlar_sadelesir(self):
        eksik = {k: v for k, v in kayit().items() if k != "mevzuatNo"}
        tam = dict(kayit(ad="A &amp; B  KANUNU"), resmiGazeteSayisi=99999, url="")
        i, _ = self.kur(arama_yaniti(eksik, "x", tam))
        k, = i.arama("deneme").kayitlar
        self.assertEqual((k.ad, k.rg_sayisi, k.url), ("A & B KANUNU", "99999", None))

    def test_bozuk_onbellek_kaydi_agdan_alinir(self):
        i, _ = self.kur(arama_yaniti(kayit()))
        i.arama("deneme")
        dosya, = (self.kok / "mevzuatarama").glob("*.json")
        zarf = json.loads(dosya.read_text(encoding="utf-8"))
        zarf["veri"]["kayitlar"] = [{"kimlik": 5}]
        dosya.write_text(json.dumps(zarf), encoding="utf-8")
        i2, t2 = self.kur(arama_yaniti(kayit()))
        self.assertFalse(i2.arama("deneme").onbellekten)
        self.assertEqual(len(t2.cagrilar), 1)

    def test_sade(self):
        self.assertEqual((sade(None), sade("A &amp; B’nin “Kanunu”")), ("", "a bnin kanunu"))


class Cozum(Taban):
    def test_tur_yazimi_normallesir(self):
        for tur in ("Kanun", " KANUN ", "1", 1, 0):
            with self.subTest(tur=tur):
                i, t = self.kur(sayfa(7201), onbellek=False)
                self.assertEqual(i.coz("Tebligat", tur)[0], Kimlik(1, 3, 7201))
                i, _ = self.kur(sayfa(9999), onbellek=False)
                self.assertEqual(i.coz("9999", tur)[0], KIMLIK)
        i, t = self.kur()
        for girdi, tur in (("9999", "Teblig"), ("0", None), ("1000000", None), ("9" * 5000, None)):
            with self.assertRaises(SorguReddedildi):
                i.coz(girdi, tur)
        self.assertEqual(t.cagrilar, [])

    def test_kisaltma_kanun_disi_turde_ad_sayilir(self):
        i, t = self.kur(arama_yaniti())
        with self.assertRaises(CozumHatasi):
            i.coz("Tebligat", "teblig")
        self.assertEqual(t.cagrilar[0][0], "POST")

    def test_istek_butcesi_asilmaz(self):
        # 1. tertip: HTML zaman aşımı (2 istek) + PDF 404; 2. tertip: maddesiz HTML + PDF 404. Kalan 1 hak, yeniden
        # denemesiyle bütçeyi (6) aşabilecek üçüncü tertibe harcanmaz.
        i, t = self.kur(*iki_zaman_asimi(), PDF_404, BOS_HTML, PDF_404)
        with self.assertRaises(CozumHatasi) as c:
            i.coz("9999")
        self.assertEqual(len(t.cagrilar), 5)
        self.assertIn("1.4.9999: istek bütçesi (6) doldu", str(c.exception))
        self.assertIn("HTML yanıt vermedi", str(c.exception))

    def test_butce_azken_pdf_yedegi_denenmez(self):
        i, t = self.kur(*iki_zaman_asimi(), PDF_404, *iki_zaman_asimi())
        with self.assertRaises(AgHatasi):
            i.coz("9998")                                               # kalan hak 1: ağ hatası aynen yükselir
        self.assertEqual(len(t.cagrilar), 5)


class BelgeYollari(Taban):
    def test_html_yanitsiz_pdf_404_kalici_yok_sayilmaz(self):
        i, t = self.kur(*iki_zaman_asimi(), PDF_404, metin_yaniti())
        with self.assertRaises(TertipteYok) as c:
            i.belge(KIMLIK)
        self.assertTrue(c.exception.html_yanitsiz)
        self.assertIn("yanıt vermediği için kesin değil", str(c.exception))
        self.saat.t += ag.KISA_ENGEL_SURESI + 1
        self.assertTrue(i.belge(KIMLIK)[0].maddeler)                    # HTML yeniden denenir
        self.assertEqual(len(t.cagrilar), 4)

    def test_hata_sayfasi_kalici_yok(self):
        i, t = self.kur((302, {"Location": "http://www.mevzuat.gov.tr/ANASAYFA/ERROR"}, b""))
        for _ in range(2):
            with self.assertRaises(TertipteYok) as c:
                i.belge(KIMLIK)
        self.assertIn("1.5.9999", str(c.exception))
        self.assertEqual((c.exception.kimlik, len(t.cagrilar)), (KIMLIK, 1))
        self.assertFalse((self.kok / "durum" / "mevzuat_engel.json").exists())

    def test_baska_alandaki_hata_yolu_engeldir(self):
        i, _ = self.kur((302, {"Location": "https://ornek.test/Anasayfa/Error"}, b""))
        with self.assertRaises(ErisimSiniriHatasi):
            i.belge(KIMLIK)

    def test_html_olmayan_icerik_engeldir(self):
        i, _ = self.kur((200, {"Content-Type": "application/json"}, HTML))
        with self.assertRaises(ErisimSiniriHatasi):
            i.belge(KIMLIK)

    def test_maddesiz_html_pdf_maddesiz_html_kalir(self):
        i, _ = self.kur(BOS_HTML, PDF_YANITI, pdf_cikarici=SahteCikarici("Uydurma metin"))
        self.assertEqual(i.belge(KIMLIK)[0].yol, "HTML")

    def test_html_yanitsiz_pdf_engeli_aynen_yukselir(self):
        i, _ = self.kur(*iki_zaman_asimi(), (403, {}, b""))
        with self.assertRaises(ErisimSiniriHatasi):
            i.belge(KIMLIK)

    def test_onbellek_kullanilmazsa_diske_metin_yazilmaz(self):
        i, _ = self.kur(metin_yaniti(), onbellek_kullan=False)
        i.belge(KIMLIK)
        self.assertFalse((self.kok / "mevzuatmetin").exists())

    def test_kimlik_dogrula_ad(self):
        i, _ = self.kur()
        b = pdf_ayristir(PDF_METNI)
        self.assertTrue(i.kimlik_dogrula(KIMLIK, {"beklenen_ad": "Uydurma deneme kanunu"}, b)[0])
        self.assertFalse(i.kimlik_dogrula(KIMLIK, {"beklenen_ad": "Başka kanun"}, b)[0])
        self.assertTrue(i.kimlik_dogrula(Kimlik(9, 5, 1), {"beklenen_ad": "Uydurma Deneme Kanunu"}, b)[0])
        self.assertFalse(i.kimlik_dogrula(Kimlik(9, 5, 1), {}, b)[0])


class ResmiGazete(Taban):
    def test_belge_html_pdf_ve_onbellek(self):
        i, _ = self.kur((200, {"Content-Type": "text/html"}, "<p>Uydurma ş</p>".encode()))
        self.assertEqual(i.rg_belgesi(RG_ADRES)[:2], ("html", "<p>Uydurma ş</p>"))
        i2, t2 = self.kur()
        self.assertTrue(i2.rg_belgesi(RG_ADRES)[3])
        self.assertEqual(t2.cagrilar, [])
        i3, _ = self.kur((200, {}, PDF_GOVDE), onbellek=False, pdf_cikarici=SahteCikarici("metin"))
        self.assertEqual(i3.rg_belgesi(RG_ADRES)[:2], ("pdf", "metin"))

    def test_belge_hatalari(self):
        for yanit, sinif in ((PDF_404, RgYok), ((200, {"Content-Length": "9"}, b"<p>"), KaynakHatasi),
                             ((200, {"Content-Type": "image/png"}, b"x"), ErisimSiniriHatasi),
                             ((200, {}, b"<p>CAPTCHA</p>"), ErisimSiniriHatasi)):
            with self.subTest(sinif=sinif.__name__):
                i, _ = self.kur(yanit, onbellek=False)
                with self.assertRaises(sinif):
                    i.rg_belgesi(RG_ADRES)

    def test_denetim_hatasi_saklanmaz(self):
        i, t = self.kur(*iki_zaman_asimi(), (200, {"Content-Type": "text/html"}, b""))
        self.assertIn("denetlenemedi", i.rg_linki("3/2/2099", denetle=True)[1])
        self.saat.t += ag.KISA_ENGEL_SURESI + 1
        adres, aciklama = i.rg_linki("3/2/2099", denetle=True)
        self.assertEqual(adres, RG_GUNLUK)
        self.assertIn("HEAD 200", aciklama)
        self.assertEqual(sorted(t.cagrilar[0][3]), ["Accept-Encoding", "User-Agent"])


class PdfDuzeni(unittest.TestCase):
    def test_bolunmus_bolum_basligi_govde_satirini_kesmez(self):
        # boş satırsız düzen: başlık penceresi gövdenin son satırlarından başlamamalı
        for baslik in ("1/2/2099 TARİHLİ ve 9999 SAYILI KANUNA\nİŞLENEMEYEN HÜKÜMLER",
                       "9999 SAYILI KANUNA İŞLENEMEYEN HÜKÜMLER", "9999 SAYILI KANUNA\nİŞLENEMEYEN\nHÜKÜMLER"):
            with self.subTest(baslik=baslik):
                b = pdf_ayristir("MADDE 1- (1) Uydurma hüküm\nikinci satırda sürer ve\nüçüncü satırda biter.\n"
                                 + baslik + "\nMADDE 7- Başka kanun.")
                m, = b.maddeler
                self.assertEqual(m.metin, "MADDE 1- (1) Uydurma hüküm ikinci satırda sürer ve üçüncü satırda biter.")
                self.assertEqual(b.islenemeyen, ("MADDE 7- Başka kanun.",))
                self.assertFalse(m.bitis_belirsiz)

    def test_baslik_ile_madde_arasinda_bos_satir(self):
        for metin in ("MADDE 1- (1) Bir.\n\nTanımlar\n\nMADDE 2- (1) İki.", "MADDE 1- (1) Bir.\nTanımlar\n\nMADDE 2- (1) İki."):
            with self.subTest(metin=metin):
                b = pdf_ayristir(metin)
                self.assertEqual((b.madde("2").baslik, b.madde("1").metin), ("Tanımlar", "MADDE 1- (1) Bir."))

    def test_noktasiz_son_satir_baslik_sanilmaz(self):
        b = pdf_ayristir("MADDE 1- (1) Uydurma işlemler\n\nBirinci derece\n\nMADDE 2- (1) İki.")
        self.assertEqual(b.madde("2").baslik, "")
        self.assertIn("Birinci derece", b.madde("1").metin)

    def test_bolum_basliklari_onceki_maddeye_karismaz(self):
        for metin in ("MADDE 1- (1) Bir.\n\nİKİNCİ KISIM\nUsul\n\nBİRİNCİ BÖLÜM\nGenel\n\nSüre\nMADDE 2- (1) İki.",
                      "MADDE 1- (1) Bir.\nİKİNCİ KISIM\nUsul\nSüre\nMADDE 2- (1) İki."):
            with self.subTest(metin=metin):
                b = pdf_ayristir(metin)
                self.assertEqual((b.madde("1").metin, b.madde("2").baslik), ("MADDE 1- (1) Bir.", "Süre"))

    def test_bitisik_dipnot_isaretleri(self):
        ilk = "\n".join(f"MADDE {n}- (1) Hüküm{n}\n{n} (Ek: 1/1/2099-9998/1 md.)\f" for n in range(1, 10)).replace("\f\n", "\f")
        metin = ilk + ("MADDE 10- (1) Bedelin ödenmesi1011 gerekir.\n10 (Değişik: 1/1/2099-9998/1 md.)\n"
                       "11 1/1/2099 tarihli ve 9998 sayılı Kanunun\n2 nci maddesiyle eklenmiştir.")
        govde, dipnotlar = dipnot_ayir(metin)
        self.assertEqual(sorted(dipnotlar), list(range(1, 12)))
        self.assertIn("MADDE 10- (1) Bedelin ödenmesi[10][11] gerekir.", govde)
        self.assertTrue(dipnotlar[11].endswith("Kanunun 2 nci maddesiyle eklenmiştir."))

    def test_isaret_olmayan_sayilar(self):
        for govde in ("alan 100 m1 olur.", "oran 5,1 olur.", "bkz. [1] uydurma.", "bu Kanunun m.1 hükmü."):
            with self.subTest(govde=govde):
                self.assertEqual(dipnot_ayir(f"MADDE 5- (1) {govde}\n1 (Ek: 1/1/2099-9998/1 md.)")[1], {})

    def test_yalniz_gercek_fikra_yeni_fikra_acar(self):
        b = pdf_ayristir("MADDE 1- (Değişik: 1/1/2099-9998/1 md.) (1) Bu maddenin\n(2) numaralı fıkrası uygulanır.\n(2) İki.")
        self.assertEqual([f.no for f in b.madde("1").fikralar], [1, 2])
        self.assertEqual(madde_uyarilari(None), ())

    def test_pdf_metni_bos_sayfalar(self):
        try:
            from pypdf import PdfWriter
        except ImportError:
            self.skipTest("pypdf kurulu değil")
        import io
        yazici, tampon = PdfWriter(), io.BytesIO()
        for _ in range(2):
            yazici.add_blank_page(72, 72)
        yazici.write(tampon)
        self.assertEqual(pdf_metni(tampon.getvalue()), "\f")


if __name__ == "__main__":
    unittest.main()
