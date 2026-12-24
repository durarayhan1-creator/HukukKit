"""kunye_metinle_uyum: künyedeki kurum öneki ("Yargıtay") karar metninin başında yoksa (UYAP Emsal metni "3. Hukuk
Dairesi" ile başlar) daire uyuşmazlığı sayılmaz; daire numarası/türü yine uyuşmalıdır. YALNIZ UYDURMA METİN; ağ yok."""
import _yol  # noqa: F401

import unittest

from hukukkit.karar.kart import kunye_metinle_uyum
from hukukkit.karar.tipler import Kunye

GOVDE = ("Uydurma gerekçe metni. " * 30) + "Karar tarihi 08.10.2099 olup esas 2098/1234 karar 2099/567 sayılıdır."


def metin(baslik: str) -> str:
    return f"{baslik}\nESAS NO: 2098/1234\nKARAR NO: 2099/567\n{GOVDE}"


class KurumOneki(unittest.TestCase):
    def kunye(self, mahkeme):
        return Kunye(mahkeme, "2098/1234", "2099/567", "08.10.2099")

    def test_yargitay_oneki_metin_basinda_yoksa_uyar(self):
        for ad in ("Yargıtay 3. Hukuk Dairesi", "3. Hukuk Dairesi"):
            with self.subTest(ad=ad):
                ok, neden = kunye_metinle_uyum(self.kunye(ad), metin("3. HUKUK DAİRESİ"))
                self.assertTrue(ok, neden)

    def test_oneki_metinde_varsa_yine_uyar(self):
        ok, neden = kunye_metinle_uyum(self.kunye("Yargıtay 3. Hukuk Dairesi"), metin("T.C. YARGITAY 3. HUKUK DAİRESİ"))
        self.assertTrue(ok, neden)

    def test_farkli_daire_no_uyusmaz(self):
        ok, neden = kunye_metinle_uyum(self.kunye("Yargıtay 4. Hukuk Dairesi"), metin("3. HUKUK DAİRESİ"))
        self.assertFalse(ok)
        self.assertIn("daire", neden)

    def test_farkli_daire_turu_uyusmaz(self):
        ok, _ = kunye_metinle_uyum(self.kunye("Yargıtay 3. Hukuk Dairesi"), metin("3. CEZA DAİRESİ"))
        self.assertFalse(ok)

    def test_farkli_kurum_uyusmaz(self):
        ok, neden = kunye_metinle_uyum(self.kunye("Danıştay 3. Dairesi"), metin("T.C. YARGITAY 3. HUKUK DAİRESİ"))
        self.assertFalse(ok)
        self.assertIn("daire", neden)


if __name__ == "__main__":
    unittest.main()
