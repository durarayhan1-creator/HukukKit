"""CANLI test: gerçek kaynağa (mevzuat.gov.tr) istek atar. Olağan test koşusuna DAHİL DEĞİLDİR.

Yalnız HUKUKKIT_CANLI=1 ile çalışır ve EN FAZLA 8 istek atar. Çalıştırma:
    HUKUKKIT_CANLI=1 .venv/bin/python -I -m unittest discover -s tests/canli -p 'test_canli_mevzuat.py' -v

Örnekler (yalnız genel, kamuya açık kanunlar): HMK m.1 (numarayla: 6100), TBK m.49 (kısaltmayla), Tebligat Kanunu m.21
(numarayla: 7201, tertip 3 kayıt tablosundan), Harçlar Kanunu m.1 (numarayla: 492) ve Tebligat Kanunu resmî PDF'inin
metne çevrilmesi (PDF yedek yolu). Varsayılan kart ek istek atmaz (PDF HEAD ve RG denetimi kapalı).
Kurallar: istekler arası en az 1 sn; zaman aşımında bir yeniden deneme; erişim sınırı ya da engel belirtisinde test BAŞARISIZ olur ve yineleme yapılmaz.
Her istek için `HUKUKKIT_CANLI_SAYAC` verilirse o dosyaya bir satır eklenir.
Önbellek geçici klasördedir; yanıt gövdesi depoya yazılmaz. Ekrana madde metni yazılmaz (yalnız sayılar, kimlikler ve
ilk satırın var olup olmadığı). Madde metni, süre ya da sınır varsayılmaz.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _yol  # noqa: E402

import datetime  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402
import unittest  # noqa: E402

from hukukkit import ag  # noqa: E402
from hukukkit.karar.onbellek import Onbellek  # noqa: E402
from hukukkit.karar.tipler import Durum  # noqa: E402
from hukukkit.mevzuat.istemci import MevzuatIstemcisi  # noqa: E402
from hukukkit.mevzuat.kart import kart_uret  # noqa: E402
from hukukkit.mevzuat.tipler import Kimlik  # noqa: E402

EN_COK_ISTEK = 8
BEKLEME = 3.0

class SayacliTasiyici:
    def __init__(self, amac: str):
        self.sayi, self.cagrilar, self.amac = 0, [], amac

    def __call__(self, yontem, url, govde, basliklar, zaman_asimi):
        if self.sayi >= EN_COK_ISTEK:
            raise RuntimeError(f"canlı test istek sınırı aşıldı ({EN_COK_ISTEK})")
        self.sayi += 1
        alan = url.split("/")[2]
        _yol.sayaca_ekle(f"{datetime.datetime.now().isoformat(timespec='seconds')}\tmevzuat\t{alan}\t{self.amac} "
                         f"({yontem} {url.rsplit('/', 1)[-1][:70]})")
        t0 = time.monotonic()
        durum, b, icerik = ag.genel_tasiyici(yontem, url, govde, basliklar, zaman_asimi)
        konum = {str(k).lower(): v for k, v in b.items()}.get("location", "")
        self.cagrilar.append((yontem, alan, url.rsplit("/", 1)[-1][:90], durum, len(icerik), konum[:40],
                              round(time.monotonic() - t0, 2)))
        return durum, b, icerik


@unittest.skipUnless(_yol.CANLI, "canlı test: yalnız HUKUKKIT_CANLI=1 ile çalışır")
class CanliMevzuat(unittest.TestCase):
    def test_ornekler(self):
        tasiyici = SayacliTasiyici("canlı test: dört madde + PDF yolu")
        sonuclar = []
        with tempfile.TemporaryDirectory() as gecici, _yol.ag_ac():
            istemci = MevzuatIstemcisi(Onbellek(Path(gecici)), tasiyici=tasiyici, bekleme=BEKLEME)
            try:
                for kanun, madde, no in (("6100", "1", "6100"), ("TBK", "49", "6098"), ("7201", "21", "7201"),
                                         ("492", "1", "492")):
                    once, t0 = tasiyici.sayi, time.monotonic()
                    kart = kart_uret(istemci, kanun, madde)
                    s = istemci.madde_getir(kanun, madde)                       # bellekten: yeni istek yok
                    sonuclar.append((kanun, madde, kart.durum.value, kart.kimlik, kart.yol, bool(s.ilk_satir),
                                     bool(kart.kenar_basligi), kart.rg_linki, tasiyici.sayi - once,
                                     round(time.monotonic() - t0, 2)))
                    self.assertEqual(kart.durum, Durum.OKUNDU, kart.durum_nedeni)
                    self.assertEqual(kart.kanun_no, no)
                    self.assertTrue(s.ilk_satir)
                    self.assertTrue(kart.sayfa_linki and kart.pdf_linki and kart.rg_linki and kart.alinma_zamani)
                    self.assertNotIn("guncellik", kart.sozluk())
                once = tasiyici.sayi
                belge, _ = istemci._pdf_getir(Kimlik(1, 3, 7201))                  # PDF yedek yolu (pypdf)
                m = belge.madde("21")
                sonuclar.append(("7201 PDF", "21", belge.kunye.numara, len(belge.maddeler), m is not None,
                                 len(belge.dipnotlar), tasiyici.sayi - once))
                self.assertEqual(belge.kunye.numara, "7201")
                self.assertIsNotNone(m)
            finally:
                for c in tasiyici.cagrilar:
                    print("istek:", c, file=sys.stderr)
                for s in sonuclar:
                    print("sonuç:", s, file=sys.stderr)
                print(f"toplam istek: {tasiyici.sayi}", file=sys.stderr)
        self.assertLessEqual(tasiyici.sayi, EN_COK_ISTEK)


if __name__ == "__main__":
    unittest.main()
