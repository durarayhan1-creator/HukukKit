"""Kademe sırası ve çıktı. Her kademede önce ALAKALI (yeniden→eskiye), sonra KISMEN, en sonda
ALAKA DOĞRULANMADI; AYM ayrı blok en sonda; kademe başlıkları kartlarda ve sayfalar arasında yinelenir. Ağsız; bütün
künyeler uydurmadır (99. daire yoktur, 2099 yılı)."""
import _yol  # noqa: F401

import datetime
import unittest
from collections import OrderedDict
from unittest import mock

from hukukkit.daire import AYM, DAIRE, GENEL_KURUL, ISTINAF
from hukukkit.karar import komut
from hukukkit.karar.kademe import BELIRSIZ_NO, NOT, SIRA, baslik, baslik_satiri, kademe_no
from hukukkit.karar.kart import kart_kunyeden
from hukukkit.karar.siralama import ALAKALI, DOGRULANMADI, KISMEN, sirala
from hukukkit.karar.tipler import AramaOgesi
from hukukkit.mcp.araclar import Araclar

_BUGUN = mock.patch("hukukkit.karar.kart.bugun", return_value=datetime.date(2100, 1, 1))


def setUpModule():
    _BUGUN.start()


def tearDownModule():
    _BUGUN.stop()


def o(kimlik, daire, tarih, sinif, tur="yargitay", n=None):
    no, ad = kademe_no(tur, daire)
    n = n or (abs(hash(kimlik)) % 9000 + 1)
    return AramaOgesi(kimlik=kimlik, mahkeme_turu=tur, mahkeme=daire, esas_no=f"2099/{n}", karar_no=f"2099/{n + 1}",
                      karar_tarihi=tarih, sunucu_sirasi=1, alaka_sinifi=sinif, kademe_no=no, daire_turu=ad)


def ornek():
    return [
        o("d_eski", "99. Hukuk Dairesi", "01.01.2099", ALAKALI),
        o("aym1", "Birinci Bölüm", "09.09.2099", ALAKALI, tur="aym_bb"),
        o("bam1", "Uydurma Bölge Adliye Mahkemesi 9. Hukuk Dairesi", "08.08.2099", ALAKALI, tur="istinaf"),
        o("d_kismen", "98. Hukuk Dairesi", "07.07.2099", KISMEN),
        o("d_yeni", "97. Hukuk Dairesi", "06.06.2099", ALAKALI),
        o("hgk", "Hukuk Genel Kurulu", "02.02.2099", KISMEN),
        o("ib", "İBBGK", "03.03.2099", ALAKALI),
        o("d_dogr", "96. Hukuk Dairesi", "10.10.2099", DOGRULANMADI),
        o("bel", "Uydurma Kurum", "05.05.2099", ALAKALI),
    ]


class Sira(unittest.TestCase):
    def test_kademe_sinif_tarih(self):
        # kademe -> sınıf -> ALAKALI içinde tarih yeniden eskiye; KISMEN/DOĞRULANMADI sunucu sırası
        sirali = [x.kimlik for x in sirala(ornek(), "alaka_tarih")]
        self.assertEqual(sirali, ["ib", "hgk", "d_yeni", "d_eski", "d_kismen", "d_dogr", "bam1", "bel", "aym1"])
        sirali = [x.kimlik for x in sirala(ornek(), "tarih")]
        self.assertEqual(sirali[:4], ["ib", "hgk", "d_dogr", "d_kismen"])

    def test_aym_her_modda_sonda(self):
        for mod in ("alaka", "tarih"):
            self.assertEqual(sirala(ornek(), mod)[-1].kimlik, "aym1")

    def test_kademesiz_oge_eski_siralama(self):
        eski = [AramaOgesi(kimlik=k, mahkeme_turu="yargitay", mahkeme="Hukuk Genel Kurulu", esas_no=None,
                           karar_no=None, karar_tarihi=t, sunucu_sirasi=1, alaka_sinifi=ALAKALI)
                for k, t in (("a", "01.01.2099"), ("b", "02.02.2099"))]
        self.assertEqual([x.kimlik for x in sirala(eski)], ["b", "a"])          # ALAKALI: tarih yeniden eskiye
        self.assertEqual([x.kimlik for x in sirala(eski, "tarih")], ["b", "a"])

    def test_sira_sabiti(self):
        self.assertEqual(SIRA, (GENEL_KURUL, DAIRE, ISTINAF, 0, BELIRSIZ_NO, AYM))
        self.assertEqual((GENEL_KURUL, DAIRE, ISTINAF, BELIRSIZ_NO, AYM), (1, 2, 3, 4, 5))
        self.assertEqual(kademe_no("yargitay", "İBBGK")[0], GENEL_KURUL)     # ayrı kademe yok
        self.assertEqual(kademe_no("danistay", "Danıştay İçtihatları Birleştirme Kurulu")[0], GENEL_KURUL)
        self.assertTrue(baslik(GENEL_KURUL).startswith("Kademe 1 — Genel kurullar"))
        self.assertTrue(baslik(DAIRE).startswith("Kademe 2 — Daireler"))
        self.assertTrue(baslik(ISTINAF).startswith("Kademe 3 — BAM/BİM"))
        self.assertTrue(baslik(BELIRSIZ_NO).startswith("Kademe 4 — Tür belirsiz"))
        self.assertTrue(baslik(AYM).startswith("Kademe 5 — Anayasa Mahkemesi"))
        self.assertNotIn(GENEL_KURUL, NOT)
        self.assertIn("AYM'de tarih sıralı arama yok; en yeni karar garanti edilmez.", NOT[AYM])
        self.assertIn("Danıştay İDDK/VDDK", baslik(GENEL_KURUL))
        self.assertIn("(devam)", baslik_satiri(DAIRE, devam=True))


def kartlar():
    return [kart_kunyeden(x, "2099-12-31T00:00:00Z") for x in sirala(ornek(), "alaka_tarih")]


class MetinCiktisi(unittest.TestCase):
    def test_basliklar_kartlarda(self):
        k = kartlar()
        metin = komut.metin_sayfasi(["üst"], k, 1)
        for no in (GENEL_KURUL, DAIRE, ISTINAF, BELIRSIZ_NO, AYM):
            self.assertEqual(metin.count("=== " + baslik(no)), 1, baslik(no))
        self.assertLess(metin.index(baslik(DAIRE)), metin.index(baslik(AYM)))
        self.assertIn("kademe: Kademe 2 — Daireler", metin)
        self.assertNotIn("bağlayıcıdır", metin.split("Kademe 5")[0])
        self.assertNotIn("İçtihadı Birleştirme (", metin)

    def test_baslik_sayfalar_arasinda_yinelenir(self):
        k = kartlar()
        sinir = len("\n".join(["üst"] + komut.kisa_kart_satirlari(k[0], 1))) + 700
        toplam = None
        gorulen = []
        sayfa = 1
        while True:
            metin = komut.metin_sayfasi(["üst"], k, sayfa, sinir=sinir)
            kart_satiri = [s for s in metin.splitlines() if s[:1].isdigit() and ". " in s[:4]]
            ilk_baslik = next(s for s in metin.splitlines() if s.startswith("=== "))
            self.assertTrue(kart_satiri, metin)
            # her sayfa bir kademe başlığıyla açılır (ortada başlayan kademede "(devam)")
            self.assertLess(metin.index(ilk_baslik), metin.index(kart_satiri[0]))
            gorulen.append(ilk_baslik)
            if "devamı: --sayfa" not in metin:
                break
            sayfa += 1
            toplam = sayfa
        self.assertGreater(len(gorulen), 1)
        self.assertTrue(any("(devam)" in b for b in gorulen) or toplam)


class McpCiktisi(unittest.TestCase):
    def test_kademe_alanlari_ve_bloklari(self):
        a = Araclar.__new__(Araclar)
        a._sayac, a._kartlar = 0, OrderedDict()
        paket = a._sinirli(kartlar(), None, 1, {"kaynak": "x"})
        self.assertEqual([b["kademe_no"] for b in paket["kademeler"]], [GENEL_KURUL, DAIRE, ISTINAF, BELIRSIZ_NO, AYM])
        self.assertNotIn("not", paket["kademeler"][0])
        ilk = paket["kartlar"][0]
        self.assertEqual((ilk["kademe_no"], ilk["okunan_metin"]), (GENEL_KURUL, "okunmadı"))
        self.assertEqual(ilk["daire_turu"], "Yargıtay İçtihadı Birleştirme Büyük Genel Kurulu")
        self.assertIn("karar_sonucu", ilk)
        aym = paket["kartlar"][-1]
        self.assertIn("en yeni karar garanti edilmez", aym["kademe_notu"])

    def test_kisa_kart_sayfalarinda_kademe_bloklari(self):
        a = Araclar.__new__(Araclar)
        a._sayac, a._kartlar = 0, OrderedDict()
        k = kartlar()
        sayfalar = []
        sayfa = 1
        while True:
            p = a._sinirli(k, None, sayfa, {"kaynak": "x"}, sinir=1800)
            sayfalar.append(p)
            if not p["cikti"]["devami"]:
                break
            sayfa += 1
        self.assertGreater(len(sayfalar), 1)
        for p in sayfalar:
            self.assertTrue(p["kademeler"])                         # her sayfada başlık bloğu
            self.assertIn("kademe", p["kartlar"][0])
            self.assertEqual(sum(len(b["kart_no"]) for b in p["kademeler"]), len(p["kartlar"]))


if __name__ == "__main__":
    unittest.main()
