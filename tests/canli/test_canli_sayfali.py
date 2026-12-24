"""CANLI ölçüm: UYAP Emsal, Danıştay Karar Arama ve AYM'de kaynak başına 3 sayfa. Olağan koşuya DAHİL DEĞİLDİR.

Yalnız HUKUKKIT_CANLI=1 ile çalışır:
    HUKUKKIT_CANLI=1 .venv/bin/python -m unittest tests.canli.test_canli_sayfali -v
Kurallar: genel hukuk terimleri; kaynak başına en az 1 sn; en çok `BUTCE` istek; HUKUKKIT_CANLI_SAYAC verilirse her istek o dosyaya.
Erişim sınırı/CAPTCHA görülen kaynakta durulur, yineleme yok. Yanıt gövdesi yazılmaz; yalnız sayılar ve tarihler, depo
dışındaki geçici klasöre `sayfali-ozet.json` olarak.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _yol  # noqa: E402

import datetime  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
import urllib.parse  # noqa: E402

BUTCE = 30
SORGULAR = (("imar planı iptal", "danistay_ka"), ("bireysel başvuru adil yargılanma hakkı", "aym_bb"),
            ("kira tespit davası", "uyap_emsal"))


def _gun(t):
    try:
        return datetime.datetime.strptime(t, "%d.%m.%Y").date()
    except (TypeError, ValueError):
        return None


@unittest.skipUnless(_yol.CANLI, "canlı test: HUKUKKIT_CANLI=1 ile çalışır")
class CanliSayfali(unittest.TestCase):
    def test_uc_kaynak_uc_sayfa(self):
        from hukukkit import ag
        from hukukkit.hatalar import KararHatasi
        from hukukkit.karar.arama import istemci_kur
        from hukukkit.karar.hizmet import kartlar_uret
        from hukukkit.karar.onbellek import Onbellek

        sayac = {"n": 0}
        gercek = ag.genel_tasiyici

        def kayitli(yontem, url, govde, basliklar, zaman_asimi, **ek):
            if sayac["n"] >= BUTCE:
                raise AssertionError("canlı istek üst sınırı doldu")
            sayac["n"] += 1
            p = urllib.parse.urlsplit(url)
            _yol.sayaca_ekle(f"{datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S')}\tkarar\t{p.hostname}\t"
                             f"{yontem} {p.path} (sayfalı arama)")
            return gercek(yontem, url, govde, basliklar, zaman_asimi, **ek)

        ozet = []
        ag.genel_tasiyici = kayitli
        try:
            with _yol.ag_ac(), tempfile.TemporaryDirectory() as g:
                ki = istemci_kur(Onbellek(Path(g)), bekleme=1.0, onbellek_kullan=False)
                for sorgu, mahkeme in SORGULAR:
                    once = sayac["n"]
                    try:
                        s = ki.ara(sorgu, mahkeme=[mahkeme], adet=50)
                    except KararHatasi as h:
                        ozet.append({"sorgu": sorgu, "mahkeme": mahkeme, "hata": str(h)[:200], "istek": sayac["n"] - once})
                        continue
                    kartlar = kartlar_uret(ki, s, sorgu)
                    gunler = [d for d in (_gun(k.kunye.karar_tarihi) for k in kartlar) if d]
                    ozet.append({
                        "sorgu": sorgu, "mahkeme": mahkeme, "istek": sayac["n"] - once, "tekil_sonuc": len(kartlar),
                        "toplam_bildirilen": s.toplam_bildirilen,
                        "sayfalar": [(p["sayfa"], p["durum"], p.get("sonuc")) for l in s.listeler for p in l.get("sayfalar", [])],
                        "kademe": [l.get("kademe") for l in s.listeler], "durum": [l.get("durum") for l in s.listeler],
                        "en_yeni": max(gunler).strftime("%d.%m.%Y") if gunler else None,
                        "en_eski": min(gunler).strftime("%d.%m.%Y") if gunler else None,
                        "sonrasi_2020": sum(1 for d in gunler if d.year >= 2020),
                        "ilk5": [(k.kunye.karar_tarihi, k.kaynak_sayfa) for k in kartlar[:5]],
                        "uyarilar": list(s.uyarilar)})
        finally:
            ag.genel_tasiyici = gercek
        yol = Path(tempfile.gettempdir()) / "sayfali-ozet.json"
        yol.write_text(json.dumps({"istek_sayisi": sayac["n"], "sonuclar": ozet}, ensure_ascii=False, indent=2), encoding="utf-8")
        print(yol)
        self.assertLessEqual(sayac["n"], BUTCE)


if __name__ == "__main__":
    unittest.main()
