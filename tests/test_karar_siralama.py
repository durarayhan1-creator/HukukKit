"""karar/siralama.py testleri: tarih ve alaka sırası, "neden bu sonuç". YALNIZ UYDURMA VERİ, ağ yok."""
import _yol  # noqa: F401

import copy
import dataclasses
import unittest

from hukukkit.karar.siralama import mahkeme_duzeyi, sirala, terim_eslesmesi, terimler
from hukukkit.karar.tipler import AramaOgesi
import datetime
from unittest import mock

# Uydurma künyeler 2099 yılındadır: gelecek tarih denetiminin dayanağı testte 2100'e çekilir.
_BUGUN = mock.patch("hukukkit.karar.kart.bugun", return_value=datetime.date(2100, 1, 1))


def setUpModule():
    _BUGUN.start()


def tearDownModule():
    _BUGUN.stop()



def oge(kimlik, sira, tarih="01.02.2099", tur="yargitay", mahkeme="3. Hukuk Dairesi") -> AramaOgesi:
    return AramaOgesi(kimlik, tur, mahkeme, "2099/1", "2099/2", tarih, sira)


def kimlikler(liste) -> list[str]:
    return [o.kimlik for o in liste]


class DuzeyTestleri(unittest.TestCase):
    def test_kurul(self):
        for ad, tur in (("Hukuk Genel Kurulu", "yargitay"), ("CEZA GENEL KURULU", "yargitay"),
                        ("Büyük Genel Kurul", "yargitay"), ("İçtihadı Birleştirme Kurulu", "yargitay"),
                        ("İÇTİHATLARI BİRLEŞTİRME KURULU", "danistay"), ("İdari Dava Daireleri Kurulu", "danistay"),
                        ("Vergi Dava Daireleri Kurulu", None)):
            self.assertEqual(mahkeme_duzeyi(oge("k", 1, tur=tur, mahkeme=ad)), (3, "kurul"), ad)

    def test_ture_gore(self):
        for tur, beklenen in (("yargitay", (2, "daire")), ("danistay", (2, "daire")), ("kyb", (2, "daire")),
                              ("istinaf", (1, "istinaf")), ("yerel", (0, "yerel"))):
            self.assertEqual(mahkeme_duzeyi(oge("k", 1, tur=tur, mahkeme="Birim")), beklenen)

    def test_tur_yoksa_ada_gore(self):
        self.assertEqual(mahkeme_duzeyi(oge("k", 1, tur=None, mahkeme="Bölge Adliye Mahkemesi 3. Hukuk Dairesi")),
                         (1, "istinaf"))
        self.assertEqual(mahkeme_duzeyi(oge("k", 1, tur=None, mahkeme="3. Hukuk Dairesi")), (2, "daire"))
        self.assertEqual(mahkeme_duzeyi(oge("k", 1, tur=None, mahkeme="Asliye Hukuk Mahkemesi")), (0, "bilinmiyor"))
        self.assertEqual(mahkeme_duzeyi(oge("k", 1, tur=None, mahkeme=None)), (0, "bilinmiyor"))


class TerimTestleri(unittest.TestCase):
    def test_terimler(self):
        self.assertEqual(terimler('"Haksız  Fiil" tazminat VE faiz a ile IŞIK tazminat'),
                         ["haksız fiil", "tazminat", "faiz", "ışık"])
        self.assertEqual(terimler("veya and or ile"), [])
        self.assertEqual(terimler(""), [])
        self.assertEqual(terimler("İSTİRDAT, (kira)"), ["istirdat", "kira"])

    def test_eslesme(self):
        metin = "Davacı HAKSIZ\n  FİİL nedeniyle tazminatın tahsilini istemiştir."
        self.assertEqual(terim_eslesmesi('"haksız fiil" tazminat faiz', metin), (2, 3))
        self.assertEqual(terim_eslesmesi("tazminat faiz", None), (0, 2))
        self.assertEqual(terim_eslesmesi("", metin), (0, 0))


class TarihModuTestleri(unittest.TestCase):
    def test_yeniden_eskiye_esitlik_ve_tarihsiz(self):
        girdi = [oge("eski", 1, "01.02.2098"), oge("tarihsiz-b", 6, None), oge("yeni-b", 5, "03.02.2099"),
                 oge("orta", 2, "01.12.2098"), oge("tarihsiz-a", 3, "bozuk"), oge("yeni-a", 4, "03.02.2099"),
                 oge("olmayan-gun", 7, "31.02.2099")]
        sonuc = sirala(girdi, mod="tarih")
        self.assertEqual(kimlikler(sonuc), ["yeni-a", "yeni-b", "orta", "eski", "tarihsiz-a", "tarihsiz-b", "olmayan-gun"])
        self.assertEqual(sonuc[0].neden, "tarih sırası (yeni→eski): 03.02.2099; alaka sırası 4 (sunucu sırası)")
        self.assertEqual(sonuc[4].neden, "tarih bilinmiyor ya da makul değil; sona alındı; alaka sırası 3 (sunucu sırası)")
        self.assertTrue(all(o.neden for o in sonuc))

    def test_varsayilan_mod_sunucu_sirasi_tarih_modu_tarih(self):
        # alaka_tarih = kademe -> sınıf -> ALAKALI katmanında tarih yeniden eskiye -> sunucu sırası
        girdi = [oge("a", 1, "01.01.2098"), oge("b", 2, "01.01.2099")]
        self.assertEqual(kimlikler(sirala(girdi)), ["b", "a"])
        self.assertEqual(kimlikler(sirala(girdi, mod="tarih")), ["b", "a"])
        self.assertTrue(sirala(girdi)[0].neden.startswith("sıra: kademe → sınıf → tarih (yeni→eski: 01.01.2099) → "
                                                          "kaynak sunucu sırası; "))

    def test_makul_olmayan_tarih_sona(self):
        girdi = [oge("bozuk-yil", 1, "21.09.6006"), oge("eski", 2, "01.01.1899"), oge("uyarili", 3, "01.01.2099"),
                 oge("iyi", 4, "01.01.2098")]
        girdi[2] = dataclasses.replace(girdi[2], kunye_uyarisi="karar no yılı uyuşmuyor")
        sonuc = sirala(girdi, mod="tarih")
        self.assertEqual(kimlikler(sonuc), ["iyi", "bozuk-yil", "eski", "uyarili"])
        self.assertTrue(all("makul değil" in o.neden for o in sonuc[1:]))

    def test_esit_tarihte_alaka_sirasi_belirler_ve_kademe_yazilir(self):
        a = dataclasses.replace(oge("a", 7, "01.01.2099"), alaka_sirasi=2, kademe="VE", gonderilen_sorgu="+kira +tespit")
        b = dataclasses.replace(oge("b", 3, "01.01.2099"), alaka_sirasi=1, kademe="VEYA", gonderilen_sorgu="kira tespit")
        sonuc = sirala([a, b], mod="tarih")
        self.assertEqual(kimlikler(sonuc), ["b", "a"])
        self.assertEqual(sonuc[1].neden, "bulma kademesi: VE (+kira +tespit); tarih sırası (yeni→eski): 01.01.2099; "
                                         "alaka sırası 2 (kendi listesinde sunucu sırası 7)")


class AlakaModuTestleri(unittest.TestCase):
    def test_sunucu_sirasi(self):
        girdi = [oge("c", 30, "01.01.2099"), oge("a", 10, "01.01.2097"), oge("b", 20, None)]
        sonuc = sirala(girdi, mod="alaka", sorgu="tazminat")
        self.assertEqual(kimlikler(sonuc), ["a", "b", "c"])        # tarih etkisiz
        self.assertEqual(sonuc[0].neden, "alaka sırası 10 (sunucu sırası)")

    def test_birlesik_alaka_sirasi_onceliklidir(self):
        girdi = [dataclasses.replace(oge("x", 1), alaka_sirasi=3), dataclasses.replace(oge("y", 5), alaka_sirasi=1),
                 dataclasses.replace(oge("z", 2), alaka_sirasi=2, kademe="ifade", gonderilen_sorgu='+"kira tespiti"')]
        sonuc = sirala(girdi, mod="alaka")
        self.assertEqual(kimlikler(sonuc), ["y", "z", "x"])
        self.assertEqual(sonuc[1].neden, 'bulma kademesi: ifade (+"kira tespiti"); alaka sırası 2 (sunucu sırası)')
        self.assertIn("kendi listesinde sunucu sırası 5", sonuc[0].neden)

    def test_metin_ve_hiyerarsi_siralamaya_katilmaz(self):
        girdi = [oge("d", 1), oge("kurul", 2, mahkeme="Hukuk Genel Kurulu")]
        sonuc = sirala(girdi, mod="alaka", sorgu="tazminat", metinler={"kurul": "tazminat"})
        self.assertEqual(kimlikler(sonuc), ["d", "kurul"])


class GenelTestler(unittest.TestCase):
    def test_her_ogede_neden_dolu_ve_girdi_degismez(self):
        girdi = [oge("a", 2, None), oge("b", 1), oge("c", 3, "05.05.2098", tur=None, mahkeme=None)]
        kopya = copy.deepcopy(girdi)
        for mod in ("alaka_tarih", "tarih", "alaka"):
            sonuc = sirala(girdi, mod=mod, sorgu="tazminat")
            self.assertIsNot(sonuc, girdi)
            self.assertEqual(len(sonuc), 3)
            self.assertTrue(all(o.neden.strip() for o in sonuc), mod)
            self.assertEqual(girdi, kopya)
            self.assertTrue(all(o.neden == "" for o in girdi))

    def test_bos_ve_uretec_girdi(self):
        self.assertEqual(sirala([]), [])
        self.assertEqual(sirala([], mod="alaka"), [])
        self.assertEqual(kimlikler(sirala(o for o in [oge("a", 1)])), ["a"])

    def test_gecersiz_mod(self):
        with self.assertRaises(ValueError) as c:
            sirala([oge("a", 1)], mod="rastgele")
        self.assertIn("geçersiz sıralama modu", str(c.exception))


if __name__ == "__main__":
    unittest.main()
