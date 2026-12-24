"""CANLI test: gerçek kaynağa (bedesten) istek atar. Olağan test koşusuna DAHİL DEĞİLDİR.

Yalnız HUKUKKIT_CANLI=1 ile çalışır ve EN FAZLA 4 istek atar (bu koşuda beklenen: 2). Çalıştırma:
    HUKUKKIT_CANLI=1 python3 -I -m unittest discover -s tests/canli -v

Kurallar: istekler arası en az 2 sn; erişim sınırı ya da engel belirtisinde test BAŞARISIZ olur ve yineleme yapılmaz.
Önbellek geçici klasördedir; yanıt gövdesi depoya yazılmaz. Ekrana karar metni ya da künye yazılmaz.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _yol  # noqa: E402  (src yolu, ayar yalıtımı; ağ yalnız ag_ac() içinde açılır)

import re  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hukukkit.karar.hizmet import kartlar_uret  # noqa: E402
from hukukkit.karar.istemci import BedestenIstemcisi, varsayilan_tasiyici  # noqa: E402
from hukukkit.karar.onbellek import Onbellek  # noqa: E402
from hukukkit.karar.tipler import Durum  # noqa: E402

EN_COK_ISTEK = 4
SORGU = '"kira tespiti"'          # genel hukuk terimi; kişisel veri yok


class SayacliTasiyici:
    """Gerçek taşıyıcıyı sarar; EN_COK_ISTEK aşılacaksa ağa gitmeden hata verir."""

    def __init__(self):
        self.sayi = 0

    def __call__(self, url, govde, basliklar, zaman_asimi):
        if self.sayi >= EN_COK_ISTEK:
            raise RuntimeError(f"canlı test istek sınırı aşıldı ({EN_COK_ISTEK})")
        self.sayi += 1
        return varsayilan_tasiyici(url, govde, basliklar, zaman_asimi)


@unittest.skipUnless(_yol.CANLI, "canlı test: yalnız HUKUKKIT_CANLI=1 ile çalışır")
class CanliBedesten(unittest.TestCase):
    def test_arama_ve_tek_karar(self):
        tasiyici = SayacliTasiyici()
        with tempfile.TemporaryDirectory() as gecici, _yol.ag_ac():
            istemci = BedestenIstemcisi(Onbellek(Path(gecici)), tasiyici=tasiyici)
            sonuc = istemci.arama(SORGU, ["yargitay"], sayfa_boyu=3)                       # 1. istek
            self.assertFalse(sonuc.onbellekten)
            self.assertTrue(sonuc.ogeler, "arama sonuç döndürmedi")
            for oge in sonuc.ogeler:
                self.assertEqual(oge.mahkeme_turu, "yargitay")
                self.assertRegex(oge.esas_no or "", r"^\d{4}/\d+$")
                self.assertRegex(oge.karar_no or "", r"^\d{4}/\d+$")
                self.assertRegex(oge.karar_tarihi or "", r"^\d{2}\.\d{2}\.\d{4}$")
                self.assertTrue(oge.mahkeme)
            kartlar = kartlar_uret(istemci, sonuc, SORGU, oku=1)                           # 2. istek
            self.assertEqual(len(kartlar), len(sonuc.ogeler))
            self.assertIn(kartlar[0].durum, (Durum.OKUNDU, Durum.YALNIZ_KUNYE), kartlar[0].durum_nedeni)
            self.assertTrue(all(k.durum is Durum.YALNIZ_KUNYE for k in kartlar[1:]))
            self.assertTrue(all(k.resmi_link and k.neden_bu_sonuc for k in kartlar))
            tekrar = istemci.arama(SORGU, ["yargitay"], sayfa_boyu=3)                      # önbellekten; istek yok
            self.assertTrue(tekrar.onbellekten)
            self.assertEqual(tasiyici.sayi, 2)
            self.assertEqual(istemci.istek_sayisi, 2)
        maskeli = re.sub(r"\d", "#", kartlar[0].durum_nedeni)
        print(f"\ncanlı: istek={tasiyici.sayi} ilk kart durumu={kartlar[0].durum.value} ({maskeli})", file=sys.stderr)


if __name__ == "__main__":
    unittest.main()
