"""AYM sonuç sözlüğü. Norm denetimi (E./K.) ile bireysel başvuru (B. No) ayrı sözlüktür; İHLAL
yalnız bireysel başvuruda çıkar. Ağsız; metin ve künyeler uydurmadır."""
import _yol  # noqa: F401

import datetime
import unittest
from unittest import mock

from hukukkit.daire import AYM, DAIRE
from hukukkit.karar.hizmet import kartlar_uret
from hukukkit.karar.kademe import (AYM_BIREYSEL, AYM_NORM, SONUC_YOK, aym_kayit_turu, sonuc_coz)
from hukukkit.karar.tipler import AramaOgesi, AramaSonucu, KararMetni, Kunye

_BUGUN = mock.patch("hukukkit.karar.kart.bugun", return_value=datetime.date(2100, 1, 1))


def setUpModule():
    _BUGUN.start()


def tearDownModule():
    _BUGUN.stop()


def norm_metni(hukum: str, ek: str = "") -> str:
    """Uydurma norm denetimi metni: gerekçede "ihlal" sözcüğü geçer, hüküm "VI. HÜKÜM" başlığı altındadır."""
    return ("ESAS SAYISI: 2099/1\nI. İPTAL TALEBİNİN KONUSU\nUydurma kuralın iptaline karar verilmesi talebidir.\n"
            "II. ESAS İNCELEME\nBaşvuru kararında mülkiyet hakkının ihlal edildiğine ve eşitlik ilkesinin ihlal "
            "edildiğine ilişkin iddialar ileri sürülmüştür. " + "Uydurma gerekçe. " * 300
            + "\nVI. HÜKÜM\n" + hukum + "\n1/1/2099 tarihinde karar verildi.\n" + ek)


KARSI_OY = ("\nKARŞIOY GEREKÇESİ\nKural kişisel hakkı ihlal etmektedir; ihlal edildiğine ve İPTALİNE karar verilmesi "
            "gerekir.\n")


class KayitTuru(unittest.TestCase):
    def test_kunyeden(self):
        def kunye(esas=None, karar=None, basvuru=None, tur=None):
            return Kunye("Anayasa Mahkemesi", esas, karar, "01.01.2099", tur, None, basvuru)

        self.assertEqual(aym_kayit_turu(kunye(basvuru="2099/3", tur="aym_bb")), AYM_BIREYSEL)
        self.assertEqual(aym_kayit_turu(kunye("2099/1", "2099/2", tur="aym_norm")), AYM_NORM)
        self.assertEqual(aym_kayit_turu(kunye("2099/1", "2099/2", tur="aym_bb")), AYM_NORM)      # künye belirler
        self.assertEqual(aym_kayit_turu(kunye(basvuru="2099/3", tur="aym_norm")), AYM_BIREYSEL)
        self.assertEqual(aym_kayit_turu(kunye(tur="aym_bb")), AYM_BIREYSEL)
        self.assertEqual(aym_kayit_turu(kunye()), AYM_NORM)


class NormSozlugu(unittest.TestCase):
    def coz(self, hukum, ek=""):
        return sonuc_coz(norm_metni(hukum, ek), aym=AYM_NORM)

    def test_etiketler(self):
        tablo = [
            ("Uydurma kuralın Anayasa'ya aykırı olduğuna ve İPTALİNE, OYBİRLİĞİYLE,", ("İPTAL", None)),
            ("Uydurma kurallara yönelik itirazın REDDİNE, OYBİRLİĞİYLE,", ("İPTAL TALEBİNİN REDDİ", None)),
            ("Kuralın Anayasa'ya aykırı olmadığına ve iptal talebinin REDDİNE, OYBİRLİĞİYLE,",
             ("ANAYASAYA AYKIRI DEĞİL", "İPTAL TALEBİNİN REDDİ")),
            ("Kuralın Anayasa’ya aykırı olmadığına, OYBİRLİĞİYLE,", ("ANAYASAYA AYKIRI DEĞİL", None)),
            ("A. Birinci fıkranın İPTALİNE,\nB. İkinci fıkraya yönelik iptal taleplerinin REDDİNE,",
             ("KISMEN İPTAL", "İPTAL + İPTAL TALEBİNİN REDDİ")),
            ("A. Birinci fıkranın Anayasa'ya aykırı olmadığına,\nB. İkinci fıkranın İPTALİNE,",
             ("KISMEN İPTAL", "ANAYASAYA AYKIRI DEĞİL + İPTAL")),
        ]
        for hukum, beklenen in tablo:
            with self.subTest(beklenen=beklenen):
                self.assertEqual(self.coz(hukum), beklenen)

    def test_diger_metindeki_ifade(self):
        self.assertEqual(self.coz("Başvuru hakkında KARAR VERİLMESİNE YER OLMADIĞINA, OYBİRLİĞİYLE,"),
                         ("DİĞER: «Başvuru hakkında KARAR VERİLMESİNE YER OLMADIĞINA»", None))
        self.assertEqual(self.coz("Mahkemenin yetkisizliği nedeniyle başvurunun REDDİNE, OYBİRLİĞİYLE,"),
                         ("DİĞER: «Mahkemenin yetkisizliği nedeniyle başvurunun REDDİNE»", None))
        self.assertEqual(self.coz("Yürürlüğün durdurulması talebinin REDDİNE,")[0],
                         "DİĞER: «Yürürlüğün durdurulması talebinin REDDİNE»")

    def test_ifade_yoksa_tahmin_yok(self):
        self.assertEqual(self.coz("Uydurma açıklama."), (SONUC_YOK, None))

    def test_ihlal_etiketi_normda_cikmaz(self):
        for hukum in ("Hakkın ihlal edildiğine ilişkin itirazın REDDİNE,", "Hakkın ihlal edildiğine,",
                      "Hakkın ihlal edilmediğine,"):
            with self.subTest(hukum=hukum):
                ana, ayrinti = self.coz(hukum)
                etiket = ana.split(":")[0] + " " + (ayrinti or "")
                self.assertNotIn("İHLAL", etiket.split("«")[0])

    def test_karsi_oy_hukmu_degistirmez(self):
        self.assertEqual(self.coz("Uydurma kurala yönelik itirazın REDDİNE, OYÇOKLUĞUYLA,", KARSI_OY),
                         ("İPTAL TALEBİNİN REDDİ", None))

    def test_hukum_icindeki_karsioy_satiri_kesmez(self):
        hukum = ("A. Birinci fıkranın İPTALİNE, Üye X'in\nKarşıoyuyla ve OYÇOKLUĞUYLA,\n"
                 "B. İkinci fıkraya yönelik itirazın REDDİNE,")
        self.assertEqual(self.coz(hukum)[0], "KISMEN İPTAL")

    def test_yurutme_ve_iptale_iliskin_ifadeler(self):
        self.assertEqual(self.coz("İptaline karar verilmesi talebine ilişkin itirazın REDDİNE,"),
                         ("İPTAL TALEBİNİN REDDİ", None))


class BireyselSozlugu(unittest.TestCase):
    def test_ihlal_ve_karsi_oy(self):
        metin = ("VI. HÜKÜM\nA. Mülkiyet hakkının İHLAL EDİLMEDİĞİNE,\n1/1/2099 tarihinde karar verildi.\n"
                 "KARŞI OY GEREKÇESİ\nHakkın ihlal edildiğine karar verilmeliydi.\n")
        self.assertEqual(sonuc_coz(metin, aym=AYM_BIREYSEL), ("İHLAL YOK", None))

    def test_genel_sozlukte_ihlal_yok(self):
        self.assertEqual(sonuc_coz("HÜKÜM: hakkın ihlal edildiğine"), (SONUC_YOK, None))
        self.assertEqual(sonuc_coz("HÜKÜM: hükmün bozulmasına, ihlal edilmediğine"), ("BOZMA", None))

    def test_bilinmeyen_tur(self):
        with self.assertRaises(ValueError):
            sonuc_coz("metin", aym="baska")


class Regresyon2022_120(unittest.TestCase):
    """Norm denetimi kartında "İHLAL" etiketi çıkmamalı. Metin SENTETİKTİR (gerçek karar metni
    depoda yoktur): gövdede "ihlal" geçer, hüküm iptal talebinin reddi ya da iptaldir."""

    def _kart(self, hukum, kademe=AYM):
        metin = norm_metni(hukum, KARSI_OY)

        class Istemci:
            metin_bellek = {"aym-x": KararMetni("aym-x", metin, None, "2099-01-01", False)}
            saat = staticmethod(lambda: datetime.datetime(2099, 1, 1, tzinfo=datetime.timezone.utc))

        oge = AramaOgesi("aym-x", "aym_norm", "Anayasa Mahkemesi", "2022/120", "2023/107", "01.06.2023", 1,
                         kademe_no=kademe, alaka_sinifi="ALAKALI")
        sonuc = AramaSonucu((oge,), None, 1, 10, "alaka", "2099-01-01T00:00:00Z", False)
        return kartlar_uret(Istemci(), sonuc, "uydurma")[0]

    def test_ret(self):
        k = self._kart("Uydurma kurala yönelik itirazın REDDİNE, OYBİRLİĞİYLE,")
        self.assertTrue(k.karar_sonucu.startswith("İPTAL TALEBİNİN REDDİ"), k.karar_sonucu)
        self.assertNotIn("İHLAL", f"{k.karar_sonucu} {k.karar_sonucu_ayrinti}")

    def test_iptal(self):
        k = self._kart("Uydurma kuralın Anayasa'ya aykırı olduğuna ve İPTALİNE, OYÇOKLUĞUYLA,")
        self.assertTrue(k.karar_sonucu.startswith("İPTAL"), k.karar_sonucu)
        self.assertNotIn("İHLAL", f"{k.karar_sonucu} {k.karar_sonucu_ayrinti}")

    def test_aym_kademesi_disinda_da_ihlal_yok(self):
        k = self._kart("Uydurma kurala yönelik itirazın REDDİNE,", kademe=DAIRE)
        self.assertNotIn("İHLAL", f"{k.karar_sonucu} {k.karar_sonucu_ayrinti}")


if __name__ == "__main__":
    unittest.main()
