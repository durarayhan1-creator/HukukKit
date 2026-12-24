"""İçtihadı birleştirme atıf notu. Okunmuş karar metninde içtihadı birleştirme
kararına atıf varsa kartta tek satır ("içtihadı birleştirme kararına atıf var"); okunmamış metinde not yok, ek istek
yok; not alaka sınıfını, sırayı ve kademeyi değiştirmez. Ağsız; künye ve metinler sentetiktir."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import datetime
import unittest
from collections import OrderedDict

from hukukkit.daire import DAIRE
from hukukkit.karar import komut
from hukukkit.karar.hizmet import kartlar_uret
from hukukkit.karar.kademe import IB_ATIF_NOTU, ib_atif_var
from hukukkit.karar.tipler import AramaOgesi, AramaSonucu, Kart, KararMetni
from hukukkit.mcp.araclar import Araclar, _kademe_alanlari

ATIFLI = ("uydurma kira tespit davası. Davacı, 01.01.2090 tarihli ve E. 2089/1, K. 2090/1 sayılı İçtihadı "
          "Birleştirme Kararına dayanmıştır. SONUÇ: hükmün BOZULMASINA")
ATIFSIZ = "uydurma kira tespit davası. SONUÇ: temyiz itirazlarının reddiyle hükmün ONANMASINA"


class Kaliplar(unittest.TestCase):
    def test_atif_cumleleri(self):
        for metin in (ATIFLI,
                      "Yargıtay İçtihadı Birleştirme Büyük Genel Kurulunun uydurma kararı uyarınca itirazın reddine",
                      "Danıştay İçtihatları Birleştirme Kurulunun uydurma kararı doğrultusunda",
                      "İÇTİHADI BİRLEŞTİRME BÜYÜK GENEL KURULU\nuydurma gövde"):
            self.assertTrue(ib_atif_var(metin), metin)

    def test_ret_ve_yok_sayma_cumleleri_atif_degil(self):
        for metin in (ATIFSIZ, None, "",
                      "uydurma gövde. İçtihadı birleştirme yoluna gidilmesine yer olmadığına karar verildi.",
                      "uydurma gövde. İçtihadı birleştirme talebinin reddine.",
                      "uydurma gövde. İçtihadı birleştirme kararı verilmesine gerek olmadığına.",
                      "uydurma gövde. Bu konuda içtihadı birleştirme kararı bulunmadığından."):
            self.assertFalse(ib_atif_var(metin), metin)


class Istemci:
    def __init__(self, metinler):
        self.metin_bellek = {k: KararMetni(k, v, None, "2099-01-01", False) for k, v in metinler.items()}
        self.getir_cagrisi = 0

    def getir(self, kimlik):                    # ek istek atılmamalı
        self.getir_cagrisi += 1
        raise AssertionError("ek metin isteği")

    saat = staticmethod(lambda: datetime.datetime(2099, 1, 1, tzinfo=datetime.timezone.utc))


def ogeler():
    return (AramaOgesi("atifli", "yargitay", "99. Hukuk Dairesi", "2099/1", "2099/2", "01.01.2099", 1,
                       kademe_no=DAIRE, alaka_sinifi="KISMEN"),
            AramaOgesi("atifsiz", "yargitay", "98. Hukuk Dairesi", "2099/3", "2099/4", "02.01.2099", 2,
                       kademe_no=DAIRE, alaka_sinifi="ALAKALI"),
            AramaOgesi("okunmadi", "yargitay", "97. Hukuk Dairesi", "2099/5", "2099/6", "03.01.2099", 3,
                       kademe_no=DAIRE, alaka_sinifi="ALAKALI"))


class KartNotu(unittest.TestCase):
    def kartlar(self):
        self.istemci = Istemci({"atifli": ATIFLI, "atifsiz": ATIFSIZ})
        sonuc = AramaSonucu(ogeler(), None, 1, 10, "alaka_tarih", "2099-01-01T00:00:00Z", False)
        return kartlar_uret(self.istemci, sonuc, "kira tespit")

    def test_yalniz_okunmus_atifli_metinde_not(self):
        k = {x.kimlik: x for x in self.kartlar()}
        self.assertEqual(k["atifli"].ib_atif, IB_ATIF_NOTU)
        self.assertIsNone(k["atifsiz"].ib_atif)
        self.assertIsNone(k["okunmadi"].ib_atif)              # okunmamış metinde not yazılmaz
        self.assertEqual(self.istemci.getir_cagrisi, 0)       # ek istek yok

    def test_not_sinif_sira_ve_kademeyi_degistirmez(self):
        kartlar = self.kartlar()
        from hukukkit.karar.siralama import sirala
        self.assertEqual([x.kimlik for x in kartlar], [o.kimlik for o in sirala(ogeler(), "alaka_tarih", "kira tespit")])
        self.assertEqual(kartlar[-1].kimlik, "atifli")                     # KISMEN, notla öne geçmez
        k = {x.kimlik: x for x in kartlar}
        self.assertEqual((k["atifli"].alaka_sinifi, k["atifli"].kademe_no), ("KISMEN", DAIRE))

    def test_cli_mcp_ve_kayit(self):
        k = {x.kimlik: x for x in self.kartlar()}
        self.assertIn(IB_ATIF_NOTU, komut._kademe_satiri(k["atifli"]))
        self.assertNotIn(IB_ATIF_NOTU, komut._kademe_satiri(k["atifsiz"]))
        self.assertEqual(_kademe_alanlari(k["atifli"])["ib_atif"], IB_ATIF_NOTU)
        self.assertNotIn("ib_atif", _kademe_alanlari(k["atifsiz"]))
        self.assertEqual(Kart.sozlukten(k["atifli"].sozluk()).ib_atif, IB_ATIF_NOTU)
        a = Araclar.__new__(Araclar)
        a._sayac, a._kartlar = 0, OrderedDict()
        paket = a._sinirli(list(k.values()), None, 1, {"kaynak": "x"})
        self.assertEqual(sum(1 for x in paket["kartlar"] if x.get("ib_atif") == IB_ATIF_NOTU), 1)


if __name__ == "__main__":
    unittest.main()
