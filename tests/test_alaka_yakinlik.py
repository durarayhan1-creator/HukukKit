"""alaka_olc ölçütü: ifade sözcükleri sırayla, kök + ek serbest,
sözcükler arasında en çok ARALIK_SOZCUK (varsayılan 4) sözcük; ilk 2000 karakterde ya da gövdede yan atıf dışında
geçiş = ALAKALI.
Bütün metinler sentetiktir (gerçek karar metni ya da künyesi yoktur). Ağ erişimi yoktur."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import os
import unittest
from unittest import mock

from hukukkit.karar.siralama import (ALAKALI, ARALIK_SOZCUK, DOGRULANMADI, KISMEN, alaka_olc, aralik_coz,
                                     parca_yan_atif)

SORGU = "kira tespit davası"


def dolgu(n: int, sozcuk: str = "dolgu") -> str:
    return " ".join([sozcuk] * n)


class Olcut(unittest.TestCase):
    def test_varsayilan_aralik(self):
        self.assertEqual(ARALIK_SOZCUK, 4)
        with mock.patch.dict(os.environ, {"HUKUKKIT_ALAKA_ARALIK": "3"}):
            self.assertEqual(aralik_coz(), 3)
        with mock.patch.dict(os.environ, {"HUKUKKIT_ALAKA_ARALIK": "x"}):
            self.assertEqual(aralik_coz(), 4)                      # geçersiz ortam değeri yok sayılır
        self.assertEqual(aralik_coz(2), 2)
        with self.assertRaises(ValueError):
            aralik_coz(-1)

    def test_ek_serbest_sira_ve_aralik(self):
        self.assertEqual(alaka_olc(SORGU, "Taraflar arasındaki KİRA bedelinin TESPİTİ DAVASI").sinif, ALAKALI)
        self.assertEqual(alaka_olc(SORGU, f"kira {dolgu(4)} tespit davası").sinif, ALAKALI)
        self.assertEqual(alaka_olc(SORGU, f"kira {dolgu(5)} tespit davası").sinif, DOGRULANMADI)
        self.assertEqual(alaka_olc(SORGU, f"kira {dolgu(5)} tespit davası", aralik=5).sinif, ALAKALI)
        self.assertEqual(alaka_olc(SORGU, f"kira {dolgu(4)} tespit davası", aralik=3).sinif, DOGRULANMADI)
        self.assertEqual(alaka_olc(SORGU, "tespit davası ve kira").sinif, DOGRULANMADI)     # sıra bozuk

    def test_uzak_sozcukler_kismen_degil(self):
        # sözcükler dağınık geçerse ALAKA DOĞRULANMADI
        metin = f"Kira ödendi. {dolgu(40)}. Bedel tespit edildi. {dolgu(10)}. Dava reddedildi."
        self.assertEqual(alaka_olc(SORGU, metin).sinif, DOGRULANMADI)
        self.assertEqual(alaka_olc(SORGU, "yalnız tespit davası geçiyor").sinif, DOGRULANMADI)

    def test_ascii_buyuk_i(self):
        self.assertEqual(alaka_olc(SORGU, "KIRA TESPIT DAVASI").sinif, ALAKALI)

    def test_yan_atif_basligi_govdede_sayilmaz(self):
        govde = dolgu(2500, "y") + " Nafaka, kira tespiti ve tahliye davalarında ücret başlıklı 9. madde"
        m = alaka_olc('"kira tespiti"', govde)
        self.assertEqual((m.sinif, m.gecis), (KISMEN, 0))
        self.assertIn("yalnız yan atıfta", m.not_)
        tarife = dolgu(2500, "z") + " Avukatlık Asgari Ücret Tarifesinin 9. maddesinde kira tespiti"
        self.assertEqual(alaka_olc("kira tespit", tarife).sinif, KISMEN)
        # ilk 2000 karakterdeki geçiş her zaman sayılır
        self.assertEqual(alaka_olc('"kira tespiti"', "kira tespiti başlıklı").sinif, ALAKALI)

    def test_iki_tirnakli_ifade_birlikte(self):
        q = '+"kira tespit davası" +"davanın reddine"'
        self.assertEqual(alaka_olc(q, "kira tespit davası ... davanın reddine karar").sinif, ALAKALI)
        self.assertEqual(alaka_olc(q, "kira tespit davası ... bozulmasına").sinif, KISMEN)

    def test_haric_terim(self):
        self.assertEqual(alaka_olc("kira tespit -tahliye", "kira tespit davası, tahliye").sinif, KISMEN)

    def test_metin_yok(self):
        self.assertEqual(alaka_olc(SORGU, None).sinif, DOGRULANMADI)
        self.assertIsNone(alaka_olc(SORGU, "  ").gecis)

    def test_snippet_yan_atif(self):
        self.assertTrue(parca_yan_atif('"kira tespiti"', "Nafaka, kira tespiti ve tahliye davalarında ücret başlıklı"))
        self.assertFalse(parca_yan_atif('"kira tespiti"', "kira tespiti davası açılmıştır"))
        self.assertFalse(parca_yan_atif('"kira tespiti"', None))
        self.assertFalse(parca_yan_atif('"kira tespiti"', "başka konu başlıklı"))   # geçiş yok: elenmez


if __name__ == "__main__":
    unittest.main()
