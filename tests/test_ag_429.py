"""ag.Erisim: 429'da Retry-After (yoksa 120 sn, en çok 300 sn) beklenir, istek bir kez yinelenir; bekleme hakkı
kaynak başına 10 dakikada birdir. Ağsız; sahte taşıyıcı ve sahte saat/uyu. İleti, disk kaydı ve ağ hatası sınamaları
test_ag_hata_iletileri.py'dedir."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import email.utils
import unittest

from hukukkit import ag
from hukukkit.hatalar import ErisimSiniriHatasi

from test_ag import TAMAM, Saat, Tasiyici

URL = "https://ornek.test/a"


def cok(retry_after=None):
    return (429, {} if retry_after is None else {"Retry-After": retry_after}, b"")


class Bekle429(unittest.TestCase):
    def setUp(self):
        self.saat = Saat()

    def kur(self, *yanitlar, **ek):
        t = Tasiyici(*yanitlar)
        return ag.Erisim("deneme", None, tasiyici=t, saat=self.saat.simdi, uyu=self.saat.uyu, **ek), t

    def istek_denetle(self, e):
        durum, b, govde = e.istek("GET", URL)
        e.durum_denetle(durum, b)
        return durum, govde

    def test_retry_after_saniye_bekler_ve_yineler(self):
        e, t = self.kur(cok("30"), TAMAM)
        self.assertIsNone(e.son_429_beklemesi)
        self.assertEqual(self.istek_denetle(e), (200, b"<p>ok</p>"))
        self.assertEqual(self.saat.uykular, [30.0])                    # 30 sn sonra hız sınırı ayrıca uyutmaz
        self.assertEqual((len(t.cagrilar), e.istek_sayisi), (2, 2))
        self.assertEqual(t.cagrilar[0], t.cagrilar[1])                  # aynı istek
        self.assertEqual(e.son_429_beklemesi, 30.0)

    def test_retry_after_yoksa_120(self):
        e, _ = self.kur(cok(), TAMAM)
        self.assertEqual(self.istek_denetle(e)[0], 200)
        self.assertEqual(self.saat.uykular, [120.0])
        self.assertEqual(e.son_429_beklemesi, 120.0)

    def test_retry_after_ust_sinir_300(self):
        e, _ = self.kur(cok("900"), TAMAM)
        self.assertEqual(self.istek_denetle(e)[0], 200)
        self.assertEqual(self.saat.uykular, [300.0])

    def test_retry_after_http_tarihi(self):
        tarih = email.utils.formatdate(self.saat.t + 45, usegmt=True)
        e, _ = self.kur(cok(tarih), TAMAM)
        self.assertEqual(self.istek_denetle(e)[0], 200)
        self.assertEqual(self.saat.uykular, [45.0])

    def test_ikinci_istek_yine_429_erisilemedi(self):
        e, t = self.kur(cok("30"), cok("30"))
        with self.assertRaises(ErisimSiniriHatasi) as c:
            self.istek_denetle(e)
        self.assertEqual((c.exception.durum_kodu, c.exception.neden), (429, "çok fazla istek"))
        self.assertIn("ikinci 429: kaynak ERİŞİLEMEDİ, 30 sn sonra deneyin", str(c.exception))
        self.assertNotIn("istek yinelenmedi", str(c.exception))
        self.assertEqual((len(t.cagrilar), e.istek_sayisi), (2, 2))
        with self.assertRaises(ErisimSiniriHatasi):
            e.istek("GET", URL)                                         # engel: ağa gidilmez
        self.assertEqual(len(t.cagrilar), 2)

    def test_hak_kullanildiktan_sonra_bekleme_yok(self):
        e, t = self.kur(cok("30"), TAMAM, cok("30"))
        self.istek_denetle(e)
        self.saat.uykular.clear()
        self.saat.t += 10
        durum, b, _ = e.istek("GET", "https://ornek.test/b")           # yeni istek: 429 hemen döner
        self.assertEqual(durum, 429)
        with self.assertRaises(ErisimSiniriHatasi) as c:
            e.durum_denetle(durum, b)
        self.assertEqual((c.exception.durum_kodu, c.exception.bekle_sn), (429, 30))
        self.assertIn("istek yinelenmedi", str(c.exception))
        self.assertEqual(self.saat.uykular, [])
        self.assertEqual(len(t.cagrilar), 3)

    def test_pencere_dolunca_hak_yeniden_dogar(self):
        e, t = self.kur(cok("30"), TAMAM, cok("40"), TAMAM)
        self.istek_denetle(e)
        self.saat.uykular.clear()
        self.saat.t += ag.PENCERE_429
        durum, b, _ = e.istek("GET", "https://ornek.test/b")
        self.assertEqual(durum, 200)
        self.assertEqual(self.saat.uykular, [40.0])                     # pencere doldu: yine bekledi
        self.assertEqual((len(t.cagrilar), e.istek_sayisi, e.son_429_beklemesi), (4, 4, 40.0))

    def test_bekle_429_false_eski_davranis(self):
        e, t = self.kur(cok("30"), TAMAM, bekle_429=False)
        durum, b, _ = e.istek("GET", URL)
        self.assertEqual(durum, 429)
        with self.assertRaises(ErisimSiniriHatasi) as c:
            e.durum_denetle(durum, b)
        self.assertEqual((c.exception.durum_kodu, c.exception.bekle_sn), (429, 30))
        self.assertIn("istek yinelenmedi", str(c.exception))
        self.assertEqual((self.saat.uykular, len(t.cagrilar), e.son_429_beklemesi), ([], 1, None))

    def test_403_ve_5xx_yinelenmez(self):
        for kod in (403, 500, 503):
            with self.subTest(kod=kod):
                self.saat = Saat()
                e, t = self.kur((kod, {"Retry-After": "30"}, b""), TAMAM)
                durum, b, _ = e.istek("GET", URL)
                self.assertEqual(durum, kod)
                with self.assertRaises(ErisimSiniriHatasi):
                    e.durum_denetle(durum, b)
                self.assertEqual((self.saat.uykular, len(t.cagrilar), e.son_429_beklemesi), ([], 1, None))

    def test_hiz_siniri_yinelemede_gecerli(self):
        e, _ = self.kur(cok("0"), TAMAM)                                # Retry-After 0 -> en az 1 sn
        self.assertEqual(self.istek_denetle(e)[0], 200)
        # 429 beklemesi (1 sn) + uyarlamalı yavaşlama: 429'dan sonra istek aralığı 2 sn (1 sn daha beklenir)
        self.assertEqual(self.saat.uykular, [1.0, 1.0])
        e, _ = self.kur(cok("0"), TAMAM, bekleme=5)
        self.saat.uykular.clear()
        self.saat.t += 100
        self.assertEqual(self.istek_denetle(e)[0], 200)
        self.assertEqual(self.saat.uykular, [1.0, 4.0])                 # 429 beklemesi + hız sınırının kalanı


if __name__ == "__main__":
    unittest.main()
