"""AYM atıfları: başvuru numarasıyla KISMİ ve alt alta atıfların ayrılması (ağsız, sentetik künyeler)."""
import _yol  # noqa: F401

import unittest

from hukukkit.dogrula.ayikla import karar_atiflari
from hukukkit.dogrula.karsilastir import ESLESMEDI, ESLESTI, KISMI, karsilastir


class AymKismiTestleri(unittest.TestCase):
    def test_basvuru_no_tutar_tarih_farkli_kismi(self):
        sonuc, _ = karsilastir({"başvuru no": "2099/11751", "tarih": "30.03.2098"},
                               {"başvuru no": "2099/11751", "tarih": "30.03.2099", "daire": "Birinci Bölüm"})
        self.assertEqual(sonuc, KISMI)

    def test_basvuru_no_ve_tarih_tutar_eslesti(self):
        sonuc, _ = karsilastir({"başvuru no": "2099/11751", "tarih": "30.03.2099"},
                               {"başvuru no": "2099/11751", "tarih": "30.03.2099"})
        self.assertEqual(sonuc, ESLESTI)

    def test_basvuru_no_farkli_eslesmedi(self):
        sonuc, _ = karsilastir({"başvuru no": "2099/11752", "tarih": "30.03.2099"},
                               {"başvuru no": "2099/11751", "tarih": "30.03.2099"})
        self.assertEqual(sonuc, ESLESMEDI)

    def test_yargitay_tek_esas_tutarsa_hala_eslesmedi(self):
        # Esas/karar kuralı değişmedi: tek numara tutup öteki alanlar farklıysa KISMİ için iki alan gerekir.
        sonuc, _ = karsilastir({"esas": "2099/1", "karar": "2099/9", "tarih": "01.01.2098"},
                               {"esas": "2099/1", "karar": "2099/2", "tarih": "01.01.2099"})
        self.assertEqual(sonuc, ESLESMEDI)


class AltAltaAtifTestleri(unittest.TestCase):
    def test_bb_ve_norm_ayri_atif(self):
        t = ("Anayasa Mahkemesi Genel Kurul, B. No: 2099/37428, 23.01.2099 tarihli karar.\n"
             "Anayasa Mahkemesi, E. 2099/176, K. 2099/42, 11.02.2099 tarihli norm denetimi kararı.")
        a = karar_atiflari(t)
        self.assertEqual(len(a), 2)
        self.assertEqual((a[0].basvuru_no, a[0].esas, a[0].tarih), ("2099/37428", None, "23.01.2099"))
        self.assertEqual((a[1].esas, a[1].karar, a[1].basvuru_no, a[1].tarih), ("2099/176", "2099/42", None, "11.02.2099"))

    def test_satir_sonunda_biten_cumle_ayirir(self):
        t = "Yargıtay 3. HD, E. 2099/1 sayılı dosya.\nYargıtay 4. HD, K. 2099/4, 02.01.2099."
        a = karar_atiflari(t)
        self.assertEqual(len(a), 2)

    def test_tek_satirda_esas_karar_birlikte(self):
        a = karar_atiflari("Yargıtay 3. HD, Esas No: 2099/1. Karar No: 2099/2, 01.01.2099.")
        self.assertEqual(len(a), 1)
        self.assertEqual((a[0].esas, a[0].karar), ("2099/1", "2099/2"))


class GruplamaGerilemeTestleri(unittest.TestCase):
    """Satır sonu kuralı yalnız gerçek cümle sonunda ayırır; B/E/K bitişikse tek AYM atfı."""

    def ozet(self, t):
        return [(a.mahkeme_turu, a.daire, a.esas, a.karar, a.basvuru_no) for a in karar_atiflari(t)]

    def test_noktalama_ve_satir_sonu_bolmez(self):
        for t in ("Yargıtay 3. HD, E. 2099/1;\nK. 2099/2", "Yargıtay 3. HD, E. 2099/1.\nK. 2099/2",
                  "Yargıtay 3. HD, Esas No: 2099/1.\nKarar No: 2099/2", "Yargıtay 3. HD, E. 2099/1 ve\nK. 2099/2",
                  "Yargıtay 3. HD, E. 2099/1,\n K. 2099/2"):
            with self.subTest(t=t):
                self.assertEqual(self.ozet(t), [("yargitay", "3. Hukuk Dairesi", "2099/1", "2099/2", None)])

    def test_bitisik_b_e_k_tek_aym_bb(self):
        a = karar_atiflari("AYM, B. No: 2099/123, E. 2099/5, K. 2099/6, T. 01.02.2099")
        self.assertEqual(len(a), 1)
        self.assertEqual((a[0].mahkeme_turu, a[0].basvuru_no, a[0].esas, a[0].karar, a[0].tarih),
                         ("aym_bb", "2099/123", "2099/5", "2099/6", "01.02.2099"))

    def test_b_ile_ek_arasinda_ikinci_mahkeme_ayirir(self):
        o = self.ozet("AYM, B. No: 2099/123, Danıştay 4. Daire E. 2099/5, K. 2099/6")
        self.assertEqual(len(o), 2)
        self.assertEqual(o[0][0], "aym_bb")
        self.assertEqual(o[1][:4], ("danistay", "4. Dairesi", "2099/5", "2099/6"))

    def test_ayni_cumlede_ayrilan_atif_mahkemeyi_tasir(self):
        o = self.ozet("Anayasa Mahkemesi E. 2099/1, K. 2099/2 ve E. 2099/3, K. 2099/4 sayılı kararları")
        self.assertEqual([x[0] for x in o], ["aym_norm", "aym_norm"])
        o = self.ozet("Yargıtay 3. HD E. 2099/1 K. 2099/2, E. 2099/3 K. 2099/4 kararları")
        self.assertEqual([x[:2] for x in o], [("yargitay", "3. Hukuk Dairesi")] * 2)
        o = self.ozet("Yargıtay 3. HD E. 2099/1 K. 2099/2 sayılı karar.\nE. 2099/3 K. 2099/4 başka dosyadır")
        self.assertEqual(o[1][:2], (None, None))                   # cümle bitti: bağlam taşınmaz

    def test_yalin_karar_sozcugu_satir_asmaz(self):
        o = self.ozet("Yargıtay 3. HD, E. 2099/1 K. 2099/2 tarihli karar.\n2099/3 E. 2099/4 K.")
        self.assertEqual([x[2:4] for x in o], [("2099/1", "2099/2"), ("2099/3", "2099/4")])
        o = self.ozet("Yargıtay 3. HD, Esas: 2099/1 Karar: 2099/2")
        self.assertEqual([x[2:4] for x in o], [("2099/1", "2099/2")])


if __name__ == "__main__":
    unittest.main()
