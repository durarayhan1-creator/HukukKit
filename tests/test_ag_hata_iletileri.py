"""Hata iletileri ve ağ: tek 429 iletisi ve engel kaydı, kopan bağlantıda tek yeniden deneme, kaynak başına
10 dakikalık 429 penceresi (disk kaydı), Bedesten grubunun ortak kaydı. Ağsız; sahte taşıyıcı ve sahte saat/uyu."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import email.utils
import http.client
import json
import socket
import ssl
import tempfile
import unittest
import urllib.error
from pathlib import Path

from hukukkit import ag
from hukukkit.hatalar import AgHatasi, BaglantiKoptuHatasi, ErisimSiniriHatasi, ZamanAsimiHatasi
from hukukkit.karar.arama import istemci_kur
from hukukkit.karar.onbellek import Onbellek

from test_ag import TAMAM, Saat, Tasiyici
from test_ag_429 import cok

URL = "https://ornek.test/a"
KOPTU = BaglantiKoptuHatasi("ağ hatası: bağlantı koptu (RemoteDisconnected)")


class Taban(unittest.TestCase):
    def setUp(self):
        g = tempfile.TemporaryDirectory()
        self.addCleanup(g.cleanup)
        self.kok, self.saat = Path(g.name) / "o", Saat()

    def kur(self, *yanitlar, ad="deneme", onbellek=True, **ek):
        t = Tasiyici(*yanitlar)
        depo = Onbellek(self.kok, saat=self.saat.simdi) if onbellek else None
        return ag.Erisim(ad, depo, tasiyici=t, saat=self.saat.simdi, uyu=self.saat.uyu, **ek), t

    def hata(self, e, url=URL):
        with self.assertRaises(ErisimSiniriHatasi) as c:
            durum, b, _ = e.istek("GET", url)
            e.durum_denetle(durum, b)
        return c.exception

    def kayit(self, ad):
        return json.loads((self.kok / "durum" / f"{ad}.json").read_text(encoding="utf-8"))


class Ileti429(Taban):
    def test_beklenip_devam_sunucu_bildirdi(self):
        e, _ = self.kur(cok("30"), TAMAM)
        self.assertEqual(e.istek("GET", URL)[0], 200)
        self.assertEqual(e.uyari_429, "HTTP 429: Retry-After 30 sn (sunucu bildirdi) bekleyip bir kez devam edildi")

    def test_beklenip_devam_sunucu_bildirmedi(self):
        e, _ = self.kur(cok(), TAMAM)
        e.istek("GET", URL)
        self.assertEqual(e.uyari_429, "HTTP 429: Retry-After 120 sn (sunucu bildirmedi, varsayılan 2 dk) bekleyip bir "
                                      "kez devam edildi")

    def test_cozulemeyen_baslik_bildirmedi_sayilir(self):
        e, _ = self.kur(cok("yarın"), TAMAM)
        e.istek("GET", URL)
        self.assertIn("sunucu bildirmedi, varsayılan 2 dk", e.uyari_429)

    def test_ust_sinir_bildirilen_sureyle_yazilir(self):
        e, _ = self.kur(cok("900"), TAMAM)
        e.istek("GET", URL)
        self.assertEqual(e.uyari_429, "HTTP 429: Retry-After 300 sn (sunucu bildirdi: 900 sn; en çok 300 sn beklenir) "
                                      "bekleyip bir kez devam edildi")

    def test_ikinci_429_iletisi_tek_ve_devam_uyarisi_yok(self):
        for baslik, sn, sunucu in (("45", 45, True), (None, 120, False), ("900", 900, True)):
            with self.subTest(baslik=baslik):
                self.kok = self.kok.parent / f"i{sn}"
                e, _ = self.kur(cok(baslik), cok(baslik))
                h = self.hata(e)
                self.assertEqual(str(h), f"erişim sınırı: çok fazla istek (HTTP 429); ikinci 429: kaynak ERİŞİLEMEDİ, "
                                         f"{sn} sn sonra deneyin")
                self.assertEqual(h.bekle_sn, sn)
                self.assertIsNone(e.uyari_429)
                k = self.kayit("deneme_engel")
                self.assertEqual((k["kod"], k["retry_after"], k["retry_after_sunucu"]), (429, sn, sunucu))

    def test_beklenmeyen_429_yinelenmedi_der_ve_kayit(self):
        e, t = self.kur(cok(), bekle_429=False)
        h = self.hata(e)
        self.assertIn("HTTP 429: Retry-After 120 sn (sunucu bildirmedi, varsayılan 2 dk); beklenmedi; istek yinelenmedi; "
                      "120 sn sonra deneyin", str(h))
        self.assertEqual(str(h).count("120 sn sonra"), 1)
        self.assertFalse(self.kayit("deneme_engel")["retry_after_sunucu"])
        self.assertFalse((self.kok / "durum" / "deneme_bekleme_hakki.json").exists())
        self.assertEqual(len(t.cagrilar), 1)

    def test_sure_butcesi_asilacaksa_n_engel_suresi(self):
        e, t = self.kur(cok("3600"))
        e.son_an = self.saat.simdi() + 10
        h = self.hata(e)
        self.assertIn("HTTP 429: Retry-After 3600 sn (sunucu bildirdi) süre bütçesini aşıyor, beklenmedi; istek "
                      "yinelenmedi; 3600 sn sonra devam=true ile sürdürün", str(h))
        self.assertEqual((h.bekle_sn, self.saat.uykular, len(t.cagrilar)), (3600, [], 1))
        self.assertFalse((self.kok / "durum" / "deneme_bekleme_hakki.json").exists())   # pencere açılmadı

    def test_engelli_cagri_istek_atilmadi_der(self):
        e, _ = self.kur(cok("30"), cok("30"))
        self.hata(e)
        h = self.hata(e)
        self.assertIn("kaynak geçici olarak kapalı (önceki engel: çok fazla istek)", str(h))
        self.assertIn("istek atılmadı", str(h))
        self.assertNotIn("yinelenmedi", str(h))

    def test_yinelenen_istek_baska_hatayla_donerse_yinelenmedi_demez(self):
        for ad, yanitlar, parca in (("beklemeli", (cok("5"), (503, {}, b"")), "429 beklemesinden sonra bir kez yinelendi"),
                                    ("aglı", (KOPTU, (403, {}, b"")), "ağ hatasından sonra bir kez yeniden denendi")):
            with self.subTest(ad=ad):
                self.kok = self.kok.parent / ad
                e, _ = self.kur(*yanitlar)
                m = str(self.hata(e))
                self.assertIn(parca, m)
                self.assertNotIn("yinelenmedi", m)

    def test_yinelenmeyen_403_yinelenmedi_der(self):
        e, _ = self.kur(cok("5"), TAMAM, (403, {}, b""))
        e.istek("GET", URL)
        self.assertIn("istek yinelenmedi", str(self.hata(e, URL + "b")))   # önceki isteğin yinelemesi taşınmaz

    def test_captcha_li_429_beklenmez_yinelenmez(self):
        for govde in (b'<html><div class="g-recaptcha" data-sitekey="x"></div></html>',
                      b'{"metadata": {"FMTE": "DisplayCaptcha"}}'):
            with self.subTest(govde=govde[:10]):
                self.kok = self.kok.parent / f"c{len(govde)}"
                e, t = self.kur((429, {"Retry-After": "5"}, govde), TAMAM)
                with self.assertRaises(ErisimSiniriHatasi) as c:
                    e.istek("GET", URL)
                self.assertIn("doğrulama gerekiyor", c.exception.neden)
                self.assertEqual((self.saat.uykular, len(t.cagrilar)), ([], 1))
                self.assertFalse((self.kok / "durum" / "deneme_bekleme_hakki.json").exists())


class Pencere429(Taban):
    def test_disk_kaydi_ve_yeni_nesne_yeni_hak_almaz(self):
        e, _ = self.kur(cok("30"), TAMAM)
        t0 = self.saat.simdi()
        e.istek("GET", URL)
        k = self.kayit("deneme_bekleme_hakki")
        self.assertEqual((k["retry_after"], k["retry_after_sunucu"]), (30.0, True))
        self.assertAlmostEqual(k["zaman"], t0)
        self.saat.t += 60
        self.saat.uykular.clear()
        e2, t2 = self.kur(cok("30"), TAMAM)                     # ayrı süreç: aynı önbellek klasörü
        h = self.hata(e2)
        self.assertIn("ikinci 429: kaynak ERİŞİLEMEDİ, 30 sn sonra deneyin; istek yinelenmedi", str(h))
        self.assertEqual((len(t2.cagrilar), self.saat.uykular), (1, []))

    def test_pencere_sinirinda(self):
        for ileri, bekler in ((ag.PENCERE_429 - 1, False), (ag.PENCERE_429, True)):
            with self.subTest(ileri=ileri):
                self.kok, self.saat = self.kok.parent / f"p{ileri}", Saat()
                e, _ = self.kur(cok("30"), TAMAM)
                e.istek("GET", URL)
                self.saat.t = 1_000_000.0 + ileri
                e2, t2 = self.kur(cok("30"), TAMAM)
                durum = e2.istek("GET", URL)[0]
                self.assertEqual((durum, len(t2.cagrilar)), (200, 2) if bekler else (429, 1))

    def test_ikinci_429_pencereyi_uzatmaz(self):
        e, _ = self.kur(cok("1"), TAMAM, cok("1"), cok("1"), TAMAM)
        e.istek("GET", URL)
        self.saat.t = 1_000_000.0 + 500
        self.hata(e)
        self.saat.t = 1_000_000.0 + ag.PENCERE_429 + 1
        self.assertEqual(e.istek("GET", URL)[0], 200)

    def test_onbelleksiz_pencere_bellekte(self):
        e, t = self.kur(cok("1"), TAMAM, cok("1"), TAMAM, onbellek=False)
        e.istek("GET", URL)
        self.saat.t += 30
        self.assertEqual(e.istek("GET", URL)[0], 429)
        self.assertEqual(len(t.cagrilar), 3)

    def test_kaynaklar_ayri_pencere(self):
        a, _ = self.kur(cok("1"), TAMAM, ad="bir")
        b, t = self.kur(cok("1"), TAMAM, ad="iki")
        a.istek("GET", URL)
        self.assertEqual(b.istek("GET", URL)[0], 200)
        self.assertEqual(len(t.cagrilar), 2)

    def test_gelecek_tarihli_ve_bozuk_kayit_cokertmez(self):
        icerikler = ('{"zaman": 99999999999}', '{"zaman": "dün"}', '{"zaman": null}', '{"zaman": true}', '[1, 2]',
                     'bozuk{', '', '{"zaman": 1' + "0" * 400 + '}', '{"zaman": NaN}', '{"zaman": Infinity}',
                     '[' * 100000)
        for n, icerik in enumerate(icerikler):
            for dosya in ("deneme_bekleme_hakki", "deneme_engel", "deneme_son_istek", "deneme_yavas"):
                with self.subTest(n=n, dosya=dosya):
                    self.kok = self.kok.parent / f"b{n}{dosya}"
                    (self.kok / "durum").mkdir(parents=True)
                    yazilan = icerik
                    if dosya == "deneme_engel" and "99999999999" not in icerik:  # gelecek tarihli engel: aşağıdaki test
                        yazilan = icerik.replace('"zaman"', '"bitis"')
                    (self.kok / "durum" / f"{dosya}.json").write_text(yazilan, encoding="utf-8")
                    e, t = self.kur(cok("1"), TAMAM)
                    self.assertEqual(e.istek("GET", URL)[0], 200)
                    self.assertEqual(len(t.cagrilar), 2)                             # hak kullanılabildi

    def test_gelecek_tarihli_engel_en_cok_bir_gun(self):
        (self.kok / "durum").mkdir(parents=True)
        (self.kok / "durum" / "deneme_engel.json").write_text('{"bitis": 99999999999, "neden": 5}', encoding="utf-8")
        e, t = self.kur(TAMAM)
        self.assertEqual(self.hata(e).bekle_sn, ag.EN_COK_ENGEL)
        self.assertEqual(t.cagrilar, [])


class KopanBaglanti(Taban):
    def test_bir_kez_yeniden_denenir_hiz_siniri(self):
        e, t = self.kur(KOPTU, TAMAM)
        self.assertEqual(e.istek("GET", URL)[0], 200)
        self.assertEqual((len(t.cagrilar), e.istek_sayisi, self.saat.uykular), (2, 2, [1.0]))
        self.assertEqual(t.cagrilar[0], t.cagrilar[1])

    def test_iki_kopma_erisilemedi_engel_yok(self):
        e, t = self.kur(KOPTU, KOPTU, TAMAM)
        with self.assertRaises(BaglantiKoptuHatasi) as c:
            e.istek("GET", URL)
        self.assertEqual(str(c.exception), "ağ hatası: bağlantı koptu (RemoteDisconnected); bir kez yeniden denendi")
        self.assertEqual(len(t.cagrilar), 2)
        self.assertFalse((self.kok / "durum" / "deneme_engel.json").exists())

    def test_karisik_hata_tek_yeniden_deneme(self):
        e, t = self.kur(ZamanAsimiHatasi("ağ hatası: zaman aşımı"), KOPTU, TAMAM)
        with self.assertRaises(AgHatasi):
            e.istek("GET", URL)
        self.assertEqual(len(t.cagrilar), 2)

    def test_429_yinelemesinde_kopma_da_bir_kez(self):
        e, t = self.kur(cok("5"), KOPTU, TAMAM)
        self.assertEqual(e.istek("GET", URL)[0], 200)
        self.assertEqual(len(t.cagrilar), 3)

    def test_genel_tasiyici_siniflandirmasi(self):
        def tasi(hata):
            class Acici:
                def open(self, istek, timeout=None):
                    raise hata
            with self.assertRaises(AgHatasi) as c:
                ag.genel_tasiyici("GET", "https://www.mevzuat.gov.tr/a", None, {}, 5, acici_uret=Acici)
            return c.exception

        for hata in (http.client.RemoteDisconnected("x"), ConnectionResetError(), ConnectionAbortedError(),
                     BrokenPipeError(), urllib.error.URLError(ConnectionResetError()), http.client.IncompleteRead(b"")):
            with self.subTest(hata=repr(hata)):
                h = tasi(hata)
                self.assertIsInstance(h, BaglantiKoptuHatasi)
                self.assertTrue(ag.gecici_ag_hatasi_mi(h))
        for hata in (TimeoutError(), urllib.error.URLError(TimeoutError())):
            with self.subTest(hata=repr(hata)):
                self.assertIsInstance(tasi(hata), ZamanAsimiHatasi)
        for hata in (urllib.error.URLError(socket.gaierror(8, "x")), urllib.error.URLError(ssl.SSLCertVerificationError()),
                     ssl.SSLError("x"), urllib.error.URLError(ConnectionRefusedError()), ConnectionRefusedError(),
                     http.client.BadStatusLine("x"), OSError("x")):
            with self.subTest(hata=repr(hata)):
                h = tasi(hata)
                self.assertFalse(ag.gecici_ag_hatasi_mi(h))
                self.assertIn("bağlantı kurulamadı", str(h))

    def test_izinsiz_alan_yinelenmez(self):
        t = []

        def tasiyici(*a):
            t.append(a)
            return ag.genel_tasiyici(*a)
        e = ag.Erisim("deneme", None, tasiyici=tasiyici, saat=self.saat.simdi, uyu=self.saat.uyu)
        with self.assertRaises(AgHatasi):
            e.istek("GET", URL)
        self.assertEqual(len(t), 1)


class BedestenGrubu(Taban):
    """Bedesten sunucusu iki erişim kanalıdır: searchDocuments ("karar": Yargıtay vb.) ve
    getEmsalKarar ("emsal": UYAP Emsal ve Danıştay KA). Kanal başına tek 429 penceresi ve tek engel kaydı; UYAP Emsal
    ile Danıştay KA aynı kanaldadır."""

    def kur_istemci(self, durumlar):
        cagrilar = []

        def tasiyici(url, govde, basliklar, zaman_asimi):
            cagrilar.append(url)
            return durumlar.pop(0) if durumlar else (429, {"Retry-After": "30"}, b"")
        def site(yontem, url, govde, basliklar, zaman_asimi):     # tamamlayıcı kaynak (Yargıtay KA): sayılmaz
            return 503, {}, b""
        return istemci_kur(Onbellek(self.kok, saat=self.saat.simdi), tasiyici=tasiyici, ysite_tasiyici=site,
                           saat=self.saat.simdi, uyu=self.saat.uyu), cagrilar

    def test_kanal_basina_kayit_surecler_arasi(self):
        i, cagrilar = self.kur_istemci([])
        with self.assertRaises(ErisimSiniriHatasi):
            i.ara("kira", mahkeme=["yargitay", "uyap_emsal", "danistay_ka"], alaka_metin_sayisi=0,
                  kaynak_sayfa_sayisi=1)
        # karar kanalı: istek + tek yineleme; emsal kanalı: istek + tek yineleme; Danıştay KA emsal engelinde ağa gitmedi.
        # Emsal kanalındaki 30 sn bekleme karar engelini (30 sn) bitirebilir: sonraki searchDocuments isteği (ör. ek
        # genel kurul araması) pencere içinde ikinci 429 alır ve BEKLENMEZ; bu yüzden searchDocuments en az 2.
        self.assertGreaterEqual(sum(u.endswith("/searchDocuments") for u in cagrilar), 2)
        self.assertEqual(cagrilar[:2], [cagrilar[0]] * 2)
        self.assertEqual(sum(u.endswith("/getEmsalKarar") for u in cagrilar), 2)
        self.assertEqual(self.saat.uykular.count(30), 2)
        self.assertLessEqual({"emsal_engel.json", "engel.json"},
                             {p.name for p in (self.kok / "durum").glob("*engel.json")})   # + varsa tamamlayıcı
        self.assertTrue((self.kok / "durum" / "bekleme_hakki.json").is_file())
        self.assertTrue((self.kok / "durum" / "emsal_bekleme_hakki.json").is_file())
        self.saat.t += 31                                       # engel bitti, pencere sürüyor; yeni süreç
        for mahkeme, uc in ((["uyap_emsal"], "/getEmsalKarar"), (["danistay_ka"], "/getEmsalKarar"),
                            (["yargitay"], "/searchDocuments")):
            with self.subTest(mahkeme=mahkeme):
                i2, c2 = self.kur_istemci([])
                with self.assertRaises(ErisimSiniriHatasi):
                    i2.ara("tahliye", mahkeme=mahkeme, alaka_metin_sayisi=0, kaynak_sayfa_sayisi=1)
                # pencere içinde: kanal başına en çok bir istek, beklenmez (tamamlayıcı kaynak istekleri ayrı sayılır)
                self.assertLessEqual(sum(u.endswith(uc) for u in c2), 1)
                self.assertEqual(self.saat.uykular.count(30), 2)
                self.saat.t += 61

    def test_bir_kanalin_429u_otekini_kapatmaz(self):
        from test_karar_istemci import arama_yaniti
        i, cagrilar = self.kur_istemci([(429, {"Retry-After": "30"}, b""), (429, {"Retry-After": "30"}, b""),
                                        arama_yaniti()])
        s = i.ara("tahliye", mahkeme=["yargitay", "uyap_emsal"], alaka_metin_sayisi=0, kaynak_sayfa_sayisi=1)
        self.assertTrue(cagrilar[2].endswith("/getEmsalKarar"))     # karar kanalı kapalıyken emsal kanalı istek attı
        self.assertIn("ERİŞİLEMEDİ", " ".join(s.uyarilar))


class TarihliRetryAfter(Taban):
    def test_http_tarihi_sunucu_bildirdi(self):
        tarih = email.utils.formatdate(self.saat.t + 45, usegmt=True)
        e, _ = self.kur(cok(tarih), TAMAM)
        e.istek("GET", URL)
        self.assertIn("Retry-After 45 sn (sunucu bildirdi)", e.uyari_429)


if __name__ == "__main__":
    unittest.main()


class SureButcesindeYenidenDeneme(unittest.TestCase):
    """Süre bütçesi dolduysa zaman aşımı yeniden denenmez (MCP istemcisi sınırı); süre varsa bir kez denenir."""

    def kur(self, ilerle):
        from test_ag import Saat

        from hukukkit import ag
        from hukukkit.hatalar import ZamanAsimiHatasi
        saat, cagrilar = Saat(), []

        def tasiyici(*a):
            cagrilar.append(a[-1])
            saat.t += ilerle
            raise ZamanAsimiHatasi("ağ hatası: zaman aşımı")
        e = ag.Erisim("deneme", None, tasiyici=tasiyici, saat=saat.simdi, uyu=saat.uyu)
        e.son_an = saat.simdi() + 10
        return e, cagrilar, ZamanAsimiHatasi

    def test_sure_dolduysa_yenilenmez(self):
        e, cagrilar, hata = self.kur(12)
        with self.assertRaises(hata) as c:
            e.istek("GET", "https://ornek.test/a")
        self.assertEqual(len(cagrilar), 1)
        self.assertIn("süre bütçesi dolduğu için yeniden denenmedi", str(c.exception))

    def test_sure_varsa_bir_kez(self):
        e, cagrilar, hata = self.kur(2)
        with self.assertRaises(hata):
            e.istek("GET", "https://ornek.test/a")
        self.assertEqual(len(cagrilar), 2)
