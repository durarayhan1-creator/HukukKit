"""CANLI test: kaynak doğrulama (dogrula) gerçek kaynaklara istek atar. Olağan test koşusuna DAHİL DEĞİLDİR.

Yalnız HUKUKKIT_CANLI=1 ile çalışır. En çok 12 istek; istekler arası en az 1 sn. Çalıştırma:
    HUKUKKIT_CANLI=1 .venv/bin/python -I -m unittest discover -s tests/canli -p test_canli_dogrula.py -v

Akış: (1) genel bir hukuk terimiyle karar araması yapılır ve künye bu aramanın sonucundan alınır (hafızadan künye yazılmaz);
(2) bu künye taslak metne konup doğrulanır (EŞLEŞTİ ve resmî link beklenir); (3) aynı künye yanlış tarihle doğrulanır
(önbellekten; KISMİ beklenir); (4) iki kanun maddesi doğrulanır. HUKUKKIT_CANLI_SAYAC verilirse
her istek o dosyaya bir satır yazılır. Erişim sınırı ya da engelde yineleme yok.
Önbellek geçici klasördedir; yanıt gövdesi depoya yazılmaz; karar metni ekrana yazılmaz.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _yol  # noqa: E402

import datetime as _dt  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from hukukkit.dogrula.hizmet import dogrula, rapor  # noqa: E402
from hukukkit.dogrula.karsilastir import ESLESTI, KISMI  # noqa: E402
from hukukkit.dogrula.kaynak import ResmiKaynak  # noqa: E402
from hukukkit.karar import Onbellek  # noqa: E402

EN_COK_ISTEK = 12
BEKLEME = 3.0
SORGU = '"kira tespiti"'          # genel hukuk terimi


def sayaca_yaz(adet: int, kaynak: str, amac: str) -> None:
    zaman = _dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    for i in range(adet):
        _yol.sayaca_ekle(f"{zaman}\tdogrula\t{kaynak}\t{amac} ({i + 1}/{adet})")


@unittest.skipUnless(_yol.CANLI, "canlı test: yalnız HUKUKKIT_CANLI=1 ile çalışır")
class CanliDogrula(unittest.TestCase):
    def test_arama_kunyesini_dogrula(self):
        with tempfile.TemporaryDirectory() as gecici, _yol.ag_ac():
            k = ResmiKaynak.kur(Onbellek(Path(gecici)), bekleme=BEKLEME)
            k.en_cok_arama = 1
            kist = k.karar_istemcisi

            def adim(ad, kaynak, islev):
                once = k.istek_sayisi
                if once >= EN_COK_ISTEK:
                    self.skipTest("bütçe doldu")
                try:
                    return islev()
                finally:
                    sayaca_yaz(k.istek_sayisi - once, kaynak, ad)
                    print(f"{ad}: {k.istek_sayisi - once} istek (toplam {k.istek_sayisi})", file=sys.stderr)

            sonuc = adim("genel arama (künye kaynağı)", "bedesten.adalet.gov.tr",
                         lambda: kist.ara(SORGU, mahkeme=["yargitay"], adet=5))
            oge = next((o for o in sonuc.ogeler if o.esas_no and o.karar_no and o.karar_tarihi and o.mahkeme), None)
            self.assertIsNotNone(oge, "aramada tam künyeli Yargıtay kararı yok")
            metin = f"Yargıtay {oge.mahkeme}, E. {oge.esas_no} K. {oge.karar_no}, {oge.karar_tarihi} tarihli karar."
            print("künye (aramadan):", metin, file=sys.stderr)

            kart = adim("künye doğrulama + tam metin", "bedesten.adalet.gov.tr", lambda: dogrula(metin, k)[0])
            print(rapor([kart]), file=sys.stderr)
            self.assertEqual(kart.sonuc, ESLESTI, kart.neden)
            self.assertTrue(kart.resmi_link and kart.resmi_link.startswith("https://"))

            g, a, y = oge.karar_tarihi.split(".")
            yanlis = f"{(int(g) % 28) + 1:02d}.{a}.{y}"
            metin2 = metin.replace(oge.karar_tarihi, yanlis)
            kart2 = adim("yanlış tarihli künye (önbellek)", "bedesten.adalet.gov.tr",
                         lambda: dogrula(metin2, k, oku=False)[0])
            self.assertEqual(kart2.sonuc, KISMI, kart2.neden)
            self.assertIn("tarih ✘", kart2.alanlar)

            kartlar = adim("madde doğrulama", "www.mevzuat.gov.tr", lambda: dogrula("HMK m.1 ve TBK m.49", k))
            print(rapor(kartlar), file=sys.stderr)
            self.assertEqual([x.sonuc for x in kartlar], [ESLESTI, ESLESTI], [x.neden for x in kartlar])
            self.assertTrue(all("mevzuat.gov.tr" in (x.resmi_link or "") and x.pdf_link for x in kartlar))
            print(f"toplam istek: {k.istek_sayisi}", file=sys.stderr)
        self.assertLessEqual(k.istek_sayisi, EN_COK_ISTEK)


if __name__ == "__main__":
    unittest.main()
