"""Kesinleşme alanının sadeleştirilmesi (ağsız)."""
import _yol  # noqa: F401

import unittest

from hukukkit.karar.istemci import kesinlesme_coz


class KesinlesmeTestleri(unittest.TestCase):
    def test_bos_ve_null_yazilmaz(self):
        for v in (None, "", "  ", "null", "NULL", "None", "-", 5.5, {"a": 1}):
            self.assertIsNone(kesinlesme_coz(v), v)

    def test_durum_korunur(self):
        self.assertEqual(kesinlesme_coz("KESİNLEŞTİ"), "KESİNLEŞTİ")
        self.assertEqual(kesinlesme_coz(" Kesinleşmedi "), "Kesinleşmedi")
        self.assertEqual(kesinlesme_coz("KESİN"), "KESİN")

    def test_anahtar_sozcukler_atilir(self):
        self.assertIsNone(kesinlesme_coz("imar planı, iptal, düzenleme ortaklık payı"))

    def test_uzun_metinden_yalniz_durum(self):
        self.assertEqual(kesinlesme_coz("imar planı, iptal, ruhsat, yapı kayıt belgesi, KESİNLEŞTİ, tadilat"),
                         "KESİNLEŞTİ")


    def test_olumsuz_bicim_kesin_sayilmaz(self):
        for v in ("Bu karar henüz kesin olmayıp temyiz yoluna açıktır", "Karar kesin olmayıp, temyiz edilebilir",
                  "imar, iptal, karar kesin değildir, ruhsat"):
            with self.subTest(v=v):
                self.assertEqual(kesinlesme_coz(v), "kesin değil")
        self.assertEqual(kesinlesme_coz("Kesin olmayan karar"), "Kesin olmayan karar")
        self.assertEqual(kesinlesme_coz("Kesin değil"), "Kesin değil")
        self.assertEqual(kesinlesme_coz("imar, iptal, KESİNLEŞMEMİŞ, ruhsat"), "KESİNLEŞMEMİŞ")
        self.assertEqual(kesinlesme_coz("imar, iptal, kesinleşmedi, ruhsat"), "kesinleşmedi")
        for v in ("Bu karar henüz kesin olmayıp temyiz yoluna açıktır", "Karar kesin olmayıp, temyiz edilebilir",
                  "Kesin olmayan karar", "KESİNLEŞMEMİŞ"):
            with self.subTest(v=v):
                self.assertNotIn(kesinlesme_coz(v).lower(), ("kesin", "kesinleşti"))

    def test_kesinti_eslesmez(self):
        for v in ("KESİNTİ", "kesintisiz", "vergi kesintisi, iade", "Kesintili ödeme"):
            with self.subTest(v=v):
                self.assertIsNone(kesinlesme_coz(v))
        self.assertEqual(kesinlesme_coz("imar, kesinti, KESİNLEŞTİ, tadilat"), "KESİNLEŞTİ")


class OrtukIfadeTestleri(unittest.TestCase):
    def test_bicimler(self):
        from hukukkit.karar.sorgu import ortuk_ifade
        self.assertEqual(ortuk_ifade("kira tespit davası"), '+"kira tespit davası"')
        self.assertEqual(ortuk_ifade("kira tespit -ceza"), '+"kira tespit" -ceza')
        for q in ("kira", '"kira tespit" dava', "kira AND tespit", ""):
            self.assertIsNone(ortuk_ifade(q), q)


if __name__ == "__main__":
    unittest.main()
