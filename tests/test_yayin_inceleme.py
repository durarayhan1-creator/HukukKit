"""Son incelemede bulunan hataların gerileme testleri. AĞ YOK; künye ve kişisel veriler uydurmadır."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import contextlib
import io
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace as N
from unittest import mock

from hukukkit import kur
from hukukkit.dogrula.ayikla import (FIKRA_COZULEMEDI, NO_COZULEMEDI, atiflar, karar_atiflari, madde_atiflari,
                                     taninmayanlar, tarih_coz)
from hukukkit.dogrula.hizmet import dogrula
from hukukkit.dogrula.kaynak import ResmiKaynak
from hukukkit.mevzuat.ayristir import ayristir
from hukukkit.mevzuat.tipler import MaddeAnahtari


class Kaynak:
    """Her numarayı aynı uydurma kayda, her maddeyi bulunduya eşleyen sahte kaynak."""

    def karar_ara(self, atif):
        return {"adaylar": [{"mahkeme": "Yargıtay 3. Hukuk Dairesi", "daire": "3. Hukuk Dairesi", "esas": "2099/123",
                             "karar": "2099/999", "tarih": "01.02.2099", "kaynak": "sahte", "link": "https://ornek.invalid/1"}],
                "hata": None}

    def karar_metni(self, aday):
        return "OKUNDU", ""

    def madde(self, atif):
        return {"bulundu": True, "kimlik_tutarli": True, "kanun_adi": "UYDURMA", "durum": "OKUNDU", "sayfa_linki": "x"}


def sonuclar(metin):
    return [(k.aranan, k.sonuc) for k in dogrula(metin, Kaynak(), oku=False)]


class KararNumarasi(unittest.TestCase):
    def test_yaygin_yazimlar(self):
        for metin in ("Yargıtay 3. HD, E. 2099/123 K:2099/456", "Yargıtay 3. HD 2099/123 E, 2099/456 K",
                      "Yargıtay 3. HD, E 2099/123, K 2099/456", "Yargıtay 3. HD, E.:2099/123, K.:2099/456",
                      "Yargıtay 3. HD, E:2099/123, K:2099/456 sayılı kararı", "[Yargıtay 3. HD, 2099/123 E., 2099/456 K]",
                      "Yargıtay 3. HD'nin 2099/123 Esas, 2099/456 sayılı kararı"):
            with self.subTest(metin):
                a, = karar_atiflari(metin)
                self.assertEqual((a.esas, a.karar), ("2099/123", "2099/456"))
                self.assertNotEqual(sonuclar(metin)[0][1], "EŞLEŞTİ")        # resmî karar no 2099/999

    def test_okunamayan_numara_eslesti_olmaz(self):
        metin = "Yargıtay 3. HD'nin 2099/123 E. - 2099/456 ilamı"
        self.assertIn(NO_COZULEMEDI, karar_atiflari(metin)[0].uyarilar)
        self.assertEqual([s for _, s in sonuclar(metin)], ["KISMİ"])

    def test_yazilmayan_numara_soylenir(self):
        kart, = dogrula("Yargıtay 3. HD, E. 2099/123", Kaynak(), oku=False)
        self.assertEqual(kart.sonuc, "EŞLEŞTİ")
        self.assertTrue(any("karar numarası yoktu" in u for u in kart.uyarilar))

    def test_turu_yazilmamis_numara_raporlanir(self):
        self.assertEqual([s for _, s in sonuclar("Yargıtay 3. HD'nin 2099/123 sayılı ilamı")], ["DOĞRULANAMADI"])
        self.assertEqual(sonuclar("2099/5 sayılı Genelge"), [])

    def test_danistay_ekli_daire_ve_tireli_tarih(self):
        a, = karar_atiflari("Danıştay 6. Dairesinin 12-03-2099 tarih ve E:2099/1, K:2099/2 sayılı kararı")
        self.assertEqual((a.daire, a.tarih, a.esas, a.karar), ("6. Dairesi", "12.03.2099", "2099/1", "2099/2"))
        self.assertEqual(tarih_coz("2099-03-12"), "12.03.2099")


class MaddeYazimi(unittest.TestCase):
    def test_yazimlar(self):
        for metin, beklenen in (("6502 sayılı Kanun'un 73/A maddesi", "6502 m.73/A"),
                                ("6502 sayılı Kanun'un 73/1 maddesi", "6502 m.73/1"),
                                ("6502 sayılı Kanun'un 73/1. maddesi", "6502 m.73/1"), ("TBK MADDE 49", "TBK m.49"),
                                ("TBK M. 49", "TBK m.49"), ("HMK md 119", "HMK m.119"),
                                ("HMK GEÇİCİ MADDE 3", "HMK geçici m.3"), ("6100 S.K. m.107", "6100 m.107"),
                                ("KTK m.85", "KTK m.85"), ("GVK mükerrer m.80", "GVK mükerrer m.80"),
                                ("GVK'nın mükerrer 80. maddesi", "GVK mükerrer m.80"),
                                ("6098 sayılı Kanun'un 49. maddesinin 9. fıkrası", "6098 m.49/9"),
                                ("HMK m.119 f.9", "HMK m.119/9"), ("Türk Borçlar Kanunu m.49 f.9", "Türk Borçlar Kanunu m.49/9"),
                                ("TBK'nın 49. maddesinin birinci fıkrasının (a) bendi", "TBK m.49/1-a")):
            with self.subTest(metin):
                self.assertEqual([a.atif for a in madde_atiflari(metin)], [beklenen])
        self.assertEqual(madde_atiflari("6502 sayılı Kanun 84 maddeden oluşur"), [])
        self.assertEqual([a.atif for a in madde_atiflari("GVK m.70 ve mükerrer m.80")], ["GVK m.70", "GVK mükerrer m.80"])

    def test_okunamayan_fikra_uyarisi(self):
        self.assertEqual(madde_atiflari("TBK m.49 son fıkra")[0].uyarilar, (FIKRA_COZULEMEDI,))

    def test_baska_kaynagin_maddesi_onceki_kanuna_baglanmaz(self):
        for metin, kanun, kaynak in (("Anayasa m.36 ve AİHS m.6", "Anayasa m.36", "AİHS m.6"),
                                     ("TKHK m.73 ve Mesafeli Sözleşmeler Yönetmeliği m.9", "TKHK m.73",
                                      "Mesafeli Sözleşmeler Yönetmeliği m.9")):
            with self.subTest(metin):
                a = atiflar(metin)
                self.assertEqual([x.atif for x in a], [kanun])
                self.assertEqual([y for _, y, _ in taninmayanlar(metin, a)], [kaynak])
                self.assertEqual([s for _, s in sonuclar(metin)], ["EŞLEŞTİ", "DOĞRULANAMADI"])
        self.assertEqual([a.atif for a in madde_atiflari("TBK m.49 uyarınca, m. 52")], ["TBK m.49", "TBK m.52"])


class NumarasizFikra(unittest.TestCase):
    def test_satir_sayisindan_buyuk_fikra_yoktur(self):
        madde = N(metin="MADDE 49- Birinci fıkra.\nİkinci fıkra.", fikralar=(N(no=None),))
        ist = mock.Mock()
        ist.coz.return_value = (None, None)
        ist.belge.return_value = (None, None, None)
        ist.kimlik_dogrula.return_value = (True, "")
        ist.madde_getir.return_value = N(kimlik=None, kunye=None, uyarilar=(), notlar=(), madde=madde, bulundu=True)
        k = ResmiKaynak.__new__(ResmiKaynak)
        k.mevzuat_istemcisi, k._kanun_hatalari = ist, {}
        self.assertEqual([k.madde(madde_atiflari(f"TBK m.49/{f}")[0]).get("fikra_var") for f in (2, 9)], [None, False])


class MukerrerMadde(unittest.TestCase):
    def test_ayri_madde(self):
        html = "".join(f"<p>{x}</p>" for x in ("Kanun Numarası : 9999", "<b>Birinci başlık</b>", "Madde 80 – Birinci metin.",
                                               "<b>İkinci başlık</b>", "Mükerrer Madde 80 – İkinci metin.",
                                               "EK MADDE 1 – Ek metin.", "EK GEÇİCİ MADDE 5 – Üçüncü metin."))
        b = ayristir(html)
        self.assertEqual([m.anahtar.atif for m in b.maddeler], ["m.80", "mükerrer m.80", "ek m.1", "ek geçici m.5"])
        self.assertNotIn("İkinci", b.maddeler[0].metin)
        self.assertIn("Üçüncü metin", b.maddeler[3].metin)

    def test_girdi(self):
        for girdi, etiket in (("mükerrer 80", "MÜKERRER MADDE 80"), ("Mükerrer Madde 80", "MÜKERRER MADDE 80"),
                              ("MÜKERRER 20/B", "MÜKERRER MADDE 20/B"), ("ek geçici 5", "EK GEÇİCİ MADDE 5"),
                              ("GEÇİCİ 3", "GEÇİCİ MADDE 3"), ("ek 2", "EK MADDE 2"), ("80", "MADDE 80")):
            self.assertEqual(MaddeAnahtari.coz(girdi).etiket, etiket)


class Kur(unittest.TestCase):
    def test_bolum_icine_yazilan_baska_ayar_silinmez(self):
        yol = Path("config.toml")
        metin = kur._toml_yeni("", yol, ["hukukkit", "mcp"])
        karisik = metin.replace(kur.SON_IMI, "[mcp_servers.baska]\ncommand = \"x\"\n" + kur.SON_IMI)
        for komut in (None, ["yeni", "mcp"]):
            with self.assertRaises(kur.KurHatasi):
                kur._toml_yeni(karisik, yol, komut)
        self.assertEqual(kur._toml_yeni(metin, yol, None).strip(), "")


if __name__ == "__main__":
    unittest.main()
