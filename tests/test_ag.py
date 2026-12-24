"""ag.py (ortak erişim çekirdeği) testleri: ağsız; sahte taşıyıcı ve sahte saat."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import tempfile
import unittest
from pathlib import Path

from hukukkit import __version__, ag
from hukukkit.karar.hatalar import AgHatasi, ErisimSiniriHatasi
from hukukkit.karar.onbellek import Onbellek


class Saat:
    def __init__(self):
        self.t, self.uykular = 1_000_000.0, []

    def simdi(self):
        return self.t

    def uyu(self, sn):
        self.uykular.append(sn)
        self.t += sn


class Tasiyici:
    def __init__(self, *yanitlar):
        self.yanitlar, self.cagrilar = list(yanitlar), []

    def __call__(self, yontem, url, govde, basliklar, zaman_asimi):
        self.cagrilar.append((yontem, url, govde, basliklar))
        y = self.yanitlar.pop(0)
        if isinstance(y, BaseException):
            raise y
        return y


TAMAM = (200, {"Content-Type": "text/html", "Last-Modified": "x"}, b"<p>ok</p>")


class ErisimTesti(unittest.TestCase):
    def setUp(self):
        g = tempfile.TemporaryDirectory()
        self.addCleanup(g.cleanup)
        self.kok, self.saat = Path(g.name) / "o", Saat()

    def kur(self, *yanitlar, ad="deneme", onbellek=True, **ek):
        t = Tasiyici(*yanitlar)
        depo = Onbellek(self.kok, saat=self.saat.simdi) if onbellek else None
        return ag.Erisim(ad, depo, tasiyici=t, saat=self.saat.simdi, uyu=self.saat.uyu, **ek), t

    def test_istek_ve_basliklar_kucuk_harf(self):
        e, t = self.kur(TAMAM)
        durum, b, govde = e.istek("GET", "https://ornek.test/a", basliklar={"User-Agent": ag.kullanici_araci("deneme")})
        self.assertEqual((durum, govde, b["last-modified"]), (200, b"<p>ok</p>", "x"))
        self.assertEqual(t.cagrilar[0][:3], ("GET", "https://ornek.test/a", None))
        self.assertEqual(t.cagrilar[0][3]["User-Agent"], f"hukukkit/{__version__} (deneme; resmi kaynak istemcisi)")
        self.assertEqual(e.istek_sayisi, 1)

    def test_hiz_siniri_ve_alt_sinir(self):
        e, _ = self.kur(TAMAM, TAMAM, TAMAM)
        e.istek("GET", "https://ornek.test/a")
        e.istek("GET", "https://ornek.test/a")
        self.assertEqual(self.saat.uykular, [1.0])
        self.saat.t += 10
        e.istek("GET", "https://ornek.test/a")
        self.assertEqual(self.saat.uykular, [1.0])                               # yeterince beklenmişse uyku yok
        self.assertEqual(self.kur(bekleme=0.1)[0].bekleme, 1.0)
        self.assertEqual(self.kur(bekleme=7)[0].bekleme, 7.0)
        for kotu in ("2", None, float("nan")):
            with self.assertRaises(ValueError):
                self.kur(bekleme=kotu)

    def test_kaynaklar_ayri_durum_tutar_ayni_kaynak_paylasir(self):
        a, _ = self.kur(TAMAM, ad="bir")
        b, _ = self.kur(TAMAM, ad="iki")
        c, _ = self.kur(TAMAM, ad="bir")
        a.istek("GET", "https://ornek.test/a")
        b.istek("GET", "https://ornek.test/a")
        self.assertEqual(self.saat.uykular, [])                                  # farklı kaynak: bekleme yok
        c.istek("GET", "https://ornek.test/a")
        self.assertEqual(self.saat.uykular, [1.0])                               # aynı kaynak, ayrı nesne: bekler
        self.assertEqual(sorted(p.name for p in (self.kok / "durum").glob("*.json")), ["bir_son_istek.json", "iki_son_istek.json"])

    def test_durum_denetle_engel_koyar_yineleme_yok(self):
        # bekle_429=False: durum_denetle engel süreleri eski davranışla sınanır (429 bekle-yinele: test_ag_429.py)
        for kod, neden, baslik, bekle in ((403, "erişim reddedildi", {}, 300), (401, "erişim reddedildi", {}, 300),
                                          (429, "çok fazla istek", {"retry-after": "1800"}, 1800),
                                          (429, "çok fazla istek", {"retry-after": "30"}, 30),
                                          (429, "çok fazla istek", {}, 120),
                                          (503, "sunucu hatası (geçici olabilir)", {}, 60),
                                          (503, "sunucu hatası (geçici olabilir)", {"retry-after": "600"}, 600),
                                          (302, "beklenmeyen yönlendirme", {}, 300),
                                          (404, "beklenmeyen HTTP durumu", {}, 300)):
            with self.subTest(kod=kod, baslik=baslik):
                self.kok = self.kok.parent / f"o{kod}{len(self.kok.name)}{bekle}"
                e, t = self.kur((kod, baslik, b""), bekle_429=False)
                durum, b, _ = e.istek("GET", "https://ornek.test/a")
                with self.assertRaises(ErisimSiniriHatasi) as c:
                    e.durum_denetle(durum, b)
                self.assertEqual((c.exception.neden, c.exception.durum_kodu, c.exception.bekle_sn), (neden, kod, bekle))
                with self.assertRaises(ErisimSiniriHatasi) as c2:
                    e.istek("GET", "https://ornek.test/a")                      # ağa gitmeden
                self.assertIn("geçici olarak kapalı", str(c2.exception))
                self.assertEqual(len(t.cagrilar), 1)
                yeni, t2 = self.kur(TAMAM)                                      # aynı klasör, yeni nesne: engel sürer
                with self.assertRaises(ErisimSiniriHatasi):
                    yeni.istek("GET", "https://ornek.test/a")
                self.assertEqual(t2.cagrilar, [])
                self.saat.t += bekle + 1
                self.assertEqual(yeni.istek("GET", "https://ornek.test/a")[0], 200)

    def test_izinli_durumlar_engel_koymaz(self):
        e, t = self.kur((404, {}, b""), TAMAM)
        durum, b, _ = e.istek("HEAD", "https://ornek.test/a")
        e.durum_denetle(durum, b, izinli=(200, 404))
        self.assertEqual(e.istek("GET", "https://ornek.test/a")[0], 200)

    def test_zaman_asimi_bir_kez_yeniden_denenir(self):
        e, t = self.kur(AgHatasi("ağ hatası: zaman aşımı"), TAMAM)
        self.assertEqual(e.istek("GET", "https://ornek.test/a")[0], 200)
        self.assertEqual((len(t.cagrilar), e.istek_sayisi), (2, 2))
        self.assertEqual(t.cagrilar[0][:3], t.cagrilar[1][:3])                 # aynı istek
        self.assertEqual(self.saat.uykular, [1.0])                              # yeniden denemede de hız sınırı
        self.assertIsNone(e._durum_oku("engel"))

    def test_zaman_asimi_sinifi_da_yeniden_denenir(self):
        from hukukkit.hatalar import ZamanAsimiHatasi
        e, t = self.kur(ZamanAsimiHatasi("ağ hatası: zaman aşımı (TimeoutError)"), TAMAM)
        self.assertEqual(e.istek("GET", "https://ornek.test/a")[0], 200)
        self.assertEqual(len(t.cagrilar), 2)

    def test_iki_zaman_asimi_sonra_durur(self):
        e, t = self.kur(AgHatasi("ağ hatası: zaman aşımı"), AgHatasi("ağ hatası: zaman aşımı"), TAMAM)
        with self.assertRaises(AgHatasi) as c:
            e.istek("GET", "https://ornek.test/a")
        self.assertIn("bir kez yeniden denendi", str(c.exception))
        self.assertEqual(len(t.cagrilar), 2)                                    # ikinci yeniden deneme yok
        with self.assertRaises(AgHatasi) as c:                                  # aynı istek kısa süre atılmaz
            e.istek("GET", "https://ornek.test/a")
        self.assertIn("yeniden atılmadı", str(c.exception))
        self.assertEqual(len(t.cagrilar), 2)
        self.assertEqual(e.istek("GET", "https://ornek.test/b")[0], 200)       # bağımsız istek serbest
        self.assertEqual(len(t.cagrilar), 3)

    def test_baglanti_hatasi_yeniden_denenmez(self):
        e, t = self.kur(AgHatasi("ağ hatası: bağlantı kurulamadı (OSError)"), TAMAM)
        with self.assertRaises(AgHatasi) as c:
            e.istek("GET", "https://ornek.test/a")
        self.assertNotIn("yeniden denendi", str(c.exception))
        self.assertEqual(len(t.cagrilar), 1)
        with self.assertRaises(AgHatasi):
            e.istek("GET", "https://ornek.test/a")
        self.assertEqual(len(t.cagrilar), 1)

    def test_ag_hatasi_sonrasi_ayni_istek_sure_dolunca(self):
        e, t = self.kur(AgHatasi("ağ hatası: zaman aşımı"), AgHatasi("ağ hatası: zaman aşımı"), TAMAM)
        with self.assertRaises(AgHatasi):
            e.istek("GET", "https://ornek.test/a")
        self.saat.t += ag.KISA_ENGEL_SURESI + 1
        self.assertEqual(e.istek("GET", "https://ornek.test/a")[0], 200)
        self.assertEqual(len(t.cagrilar), 3)

    def test_engel_sureleri(self):
        self.assertEqual((ag.KISA_ENGEL_SURESI, ag.ENGEL_RET, ag.ENGEL_429, ag.ENGEL_BEKLENMEYEN), (60, 300, 120, 300))
        self.assertFalse(hasattr(ag, "ENGEL_SURESI"))                            # eski 900 sn kaldırıldı
        self.assertEqual(ag.VARSAYILAN_BEKLEME, 1.0)
        # bekle_429=False: engel süresi eski davranışla sınanır (429 bekle-yinele: test_ag_429.py)
        for kod, bekle in ((500, 60), (502, 60), (503, 60), (401, 300), (403, 300), (429, 120), (301, 300), (307, 300)):
            with self.subTest(kod=kod):
                self.kok = self.kok.parent / f"k{kod}"
                e, t = self.kur((kod, {}, b""), TAMAM, bekle_429=False)
                durum, b, _ = e.istek("GET", "https://ornek.test/a")
                with self.assertRaises(ErisimSiniriHatasi) as c:
                    e.durum_denetle(durum, b)
                self.assertEqual(c.exception.bekle_sn, bekle)
                self.saat.t += bekle - 1
                with self.assertRaises(ErisimSiniriHatasi):
                    e.istek("GET", "https://ornek.test/b")                       # bağımsız istek de engelli
                self.saat.t += 2
                self.assertEqual(e.istek("GET", "https://ornek.test/b")[0], 200)
                self.assertEqual(len(t.cagrilar), 2)

    def test_retry_after_bicimleri(self):
        self.assertEqual(ag.retry_after("90", 0), 90)
        self.assertEqual(ag.retry_after(" 0 ", 0), 1)
        self.assertIsNone(ag.retry_after(None, 0))
        self.assertIsNone(ag.retry_after("yarın", 0))
        self.assertIsNone(ag.retry_after("-5", 0))
        self.assertEqual(ag.retry_after("Thu, 01 Jan 1970 00:02:00 GMT", 0), 120)
        self.assertEqual(ag.retry_after("Thu, 01 Jan 1970 00:02:00 GMT", 500), 1)   # geçmiş tarih: en az 1 sn

    def test_retry_after_cok_uzun_rakam_engel_kaydeder(self):
        self.assertEqual(ag.retry_after("9" * 5000, 0), ag.EN_COK_ENGEL)
        e, t = self.kur((429, {"retry-after": "9" * 5000}, b""), TAMAM, bekle_429=False)   # engel süresi sınanır
        durum, b, _ = e.istek("GET", "https://ornek.test/a")
        with self.assertRaises(ErisimSiniriHatasi) as c:
            e.durum_denetle(durum, b)
        self.assertEqual(c.exception.bekle_sn, ag.EN_COK_ENGEL)
        with self.assertRaises(ErisimSiniriHatasi):
            e.istek("GET", "https://ornek.test/a")
        self.assertEqual(len(t.cagrilar), 1)

    def test_zaman_asimi_kaynagi_kapatmaz_ayni_govde_yinelenmez(self):
        z = AgHatasi("ağ hatası: zaman aşımı")
        e, t = self.kur(z, z, TAMAM, TAMAM)
        with self.assertRaises(AgHatasi):
            e.istek("POST", "https://ornek.test/a", b'{"q": 1}')                 # ilk + bir yeniden deneme
        with self.assertRaises(AgHatasi):
            e.istek("POST", "https://ornek.test/a", b'{"q": 1}')                   # aynı çağrı: ağa gitmez
        self.assertEqual(e.istek("POST", "https://ornek.test/a", b'{"q": 2}')[0], 200)   # farklı gövde: bağımsız
        self.assertEqual(e.istek("GET", "https://ornek.test/a")[0], 200)
        self.assertEqual(len(t.cagrilar), 4)
        self.assertIsNone(e._durum_oku("engel"))

    def test_yanitsiz_kayit_ust_sinir_ve_sure_temizligi(self):
        z = AgHatasi("ağ hatası: zaman aşımı")
        e, t = self.kur(z, z, TAMAM, z, z)
        with self.assertRaises(AgHatasi):
            e.istek("GET", "https://ornek.test/ilk")                        # gerçek yoldan kayıt
        n = ag.EN_COK_YANITSIZ + 5
        for i in range(n):                                                  # hız sınırı saati ilerletmesin diye doğrudan
            self.saat.t += 0.001
            e._yanitsiz_kaydet(f"ozet{i}", "zaman aşımı")
        self.assertEqual(len(e._yanitsiz), ag.EN_COK_YANITSIZ)              # sınır aşılmaz, en eskiler düşer
        self.assertNotIn("ozet0", e._yanitsiz)
        self.assertIn(f"ozet{n - 1}", e._yanitsiz)
        self.assertEqual(e.istek("GET", "https://ornek.test/ilk")[0], 200)  # düşen en eski istek yeniden atılabilir
        self.saat.t += ag.KISA_ENGEL_SURESI + 1
        with self.assertRaises(AgHatasi):
            e.istek("GET", "https://ornek.test/yeni")
        self.assertEqual(len(e._yanitsiz), 1)                               # süresi geçenler temizlendi
        self.assertEqual(len(t.cagrilar), 5)

    def test_yanitsiz_kayit_surec_ici_yeni_erisim_ayni_istegi_atar(self):
        # Bilinçli: kayıt diske yazılmaz; yeni süreç (yeni Erisim, aynı önbellek dizini) aynı isteği hemen atabilir.
        z = AgHatasi("ağ hatası: zaman aşımı")
        e, t = self.kur(z, z)
        with self.assertRaises(AgHatasi):
            e.istek("GET", "https://ornek.test/a")
        e2, t2 = self.kur(TAMAM)
        self.assertEqual(e2.istek("GET", "https://ornek.test/a")[0], 200)
        self.assertEqual(len(t2.cagrilar), 1)

    def test_bozuk_tasiyici_yaniti_engel(self):
        e, _ = self.kur(("200", {}, b""))
        with self.assertRaises(ErisimSiniriHatasi):
            e.istek("GET", "https://ornek.test/a")

    def test_onbelleksiz_bellekte_durum(self):
        e, t = self.kur(TAMAM, (429, {}, b""), onbellek=False, bekle_429=False)   # 429 bekle-yinele: test_ag_429.py
        e.istek("GET", "https://ornek.test/a")
        durum, b, _ = e.istek("GET", "https://ornek.test/a")
        self.assertEqual(self.saat.uykular, [1.0])
        with self.assertRaises(ErisimSiniriHatasi):
            e.durum_denetle(durum, b)
        with self.assertRaises(ErisimSiniriHatasi):
            e.istek("GET", "https://ornek.test/a")
        self.assertEqual(len(t.cagrilar), 2)

    def test_genel_tasiyici_yalniz_https_ve_bilinen_yontem(self):
        with self.assertRaises(AgHatasi):
            ag.genel_tasiyici("GET", "http://ornek.test/a", None, {}, 5)
        with self.assertRaises(ValueError):
            ag.genel_tasiyici("DELETE", "https://ornek.test/a", None, {}, 5)
        with self.assertRaises(RuntimeError) as c:                               # test ağ engeli: gerçek istek atılamaz
            ag.genel_tasiyici("GET", "https://www.mevzuat.gov.tr/a", None, {}, 5)
        self.assertIn("ağ erişimi yasak", str(c.exception))

    def test_genel_tasiyici_yalniz_resmi_alan(self):
        for kotu in ("https://ornek.test/a", "https://bedesten.adalet.gov.tr.ornek.test/a", "https://x@www.mevzuat.gov.tr/a",
                     "http://emsal.uyap.gov.tr/aramalist", "https://emsal.uyap.gov.tr.ornek.test/a",
                     "https://uyap.gov.tr/a", "http://karararama.yargitay.gov.tr/a", "https://karararama.yargitay.gov.tr.ornek.test/a",
                     "https://www.mevzuat.gov.tr:8443/a", "https://evil.gov.tr/a", "https://www.mevzuat.gov.tr\\@ornek.test/"):
            with self.subTest(url=kotu), self.assertRaises(AgHatasi) as c:
                ag.genel_tasiyici("GET", kotu, None, {}, 5)
            self.assertTrue("resmî kaynak listesinde değil" in str(c.exception) or "yalnız https" in str(c.exception))
        for iyi in ("https://bedesten.adalet.gov.tr/emsal-karar/x", "https://kararlarbilgibankasi.anayasa.gov.tr/api",
                    "https://WWW.MEVZUAT.GOV.TR/a?b=1", "https://www.resmigazete.gov.tr/18.11.2026",
                    "https://karararama.yargitay.gov.tr/aramadetaylist", "https://emsal.uyap.gov.tr/a",
                    "https://karararama.danistay.gov.tr/a"):
            self.assertTrue(ag.alan_izinli(iyi), iyi)

    def test_kullanici_araci_kutuphane_belirteci_yok(self):
        ua = ag.kullanici_araci("deneme")
        self.assertTrue(ua.startswith("hukukkit/"))
        self.assertNotIn("urllib", ua.lower())
        self.assertNotIn("mozilla", ua.lower())

    def test_gecersiz_kaynak_adi(self):
        for kotu in ("", "Mevzuat", "a_b", "a1", "şey"):
            with self.assertRaises(ValueError):
                ag.Erisim(kotu)


if __name__ == "__main__":
    unittest.main()
