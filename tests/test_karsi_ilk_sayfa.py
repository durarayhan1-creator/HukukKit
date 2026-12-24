"""Karşı görüş çağrısında (karsi_gorus=true) ALAKALI ve KISMEN kartlar yanıtın ilk
sayfasında. Liste aşaması (iki karşı sorgu × dönem pencereleri + yenilik geçişi + öteki kaynaklar) süre
bütçesini tüketirse alaka denetimine süre kalmaz; bu yüzden karşı görüşte liste aşaması kalan sürenin en çok yarısını kullanır
(hizmet.KARSI_LISTE_PAYI). Ağsız; künye ve metinler sentetiktir (99. daire yoktur, 2099 yılı)."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import os
import unittest
from collections import OrderedDict
from unittest import mock

from test_karar_alaka import ILGILI, SahteAym, SahteSite, Taban
from test_karar_istemci import oge
from test_sure_devam import KarsiBedesten, liste_kur

from hukukkit.karar import hizmet
from hukukkit.mcp.araclar import Araclar

SORGU = {"sorgu": "kira tespit davası", "kol": "hukuk"}


class KarsiIlkSayfa(Taban):
    def setUp(self):
        super().setUp()
        os.environ.pop("HUKUKKIT_PENCERE_SAYISI", None)      # canlıdaki gibi varsayılan dönem pencereleri

    def araclar(self):
        liste, metinler = liste_kur(40)
        karsi = [oge(f"z{i}", f"{i + 1:02d}.02.2099", daire="99. Hukuk Dairesi", esasNo=f"2099/{500 + i}",
                     kararNo=f"2099/{900 + i}") for i in range(30)]
        # ALAKALI = konu ifadesi + karşı terim metinde; yalnız konu ifadesi KISMEN (kart gösterilmez)
        metinler.update({f"z{i}": ILGILI + " Davanın reddine karar verilmiştir." for i in range(3)})   # 3 ALAKALI
        metinler.update({f"z{i}": ILGILI for i in range(3, 5)})       # 2 KISMEN (karşı terim yok)
        istemci = self.kur(bedesten=KarsiBedesten(karsi=karsi, liste=liste, metinler=metinler), emsal=SahteSite(),
                           aym=SahteAym())
        a = Araclar.__new__(Araclar)
        a._sayac, a._kartlar = 0, OrderedDict()
        a._karar = lambda: istemci
        return a

    def karsi(self, **ek):
        a = self.araclar()
        a.karar_ara(dict(SORGU))                                       # ana arama önce (önbelleğe)
        return a.karar_ara({**SORGU, "karsi_gorus": True, **ek})

    def ilk_sayfa(self, y):
        self.assertEqual(y["cikti"]["sayfa"], 1)
        return [k["alaka_sinifi"] for k in y["kartlar"] if k["karsi_gorus"]]

    def test_kisa_butcede_bes_kart_ilk_sayfada(self):
        # Bedesten aralığı 4 sn (ag.KAYNAK_ARALIGI): 15 sn'de 2 liste + 5 metin sığmaz; kısa bütçe 25 sn
        y = self.karsi(sure_butcesi=25)
        self.assertEqual(self.ilk_sayfa(y), ["ALAKALI"] * 3)                # KISMEN listelenmez, sayılır
        blok = y["arama"]["karsi_gorus"]["siniflar"]
        self.assertEqual((blok["ALAKALI"], blok["KISMEN"]), (3, 2))

    def test_varsayilan_cagri_bes_kart_ilk_sayfada(self):
        y = self.karsi()
        self.assertEqual(self.ilk_sayfa(y), ["ALAKALI"] * 3)
        self.assertEqual(y["arama"]["karsi_gorus"]["siniflar"]["KISMEN"], 2)

    def test_kok_neden_liste_payi_olmadan_kart_eksik(self):
        with mock.patch.object(hizmet, "KARSI_LISTE_PAYI", 1.0):      # eski davranış: liste aşaması bütün süreyi kullanır
            y = self.karsi(sure_butcesi=15)
        self.assertLess(len(self.ilk_sayfa(y)), 3)
        self.assertTrue(y["arama"]["karsi_gorus"]["siniflar"]["ALAKA DOĞRULANMADI"])   # blokta yalnız sayı

    def test_liste_payi_gecersiz(self):
        with self.assertRaises(ValueError):
            self.araclar()._karar().ara("kira", liste_payi=0, sure_butcesi=10)


if __name__ == "__main__":
    unittest.main()
