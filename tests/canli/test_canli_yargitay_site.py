"""CANLI ölçüm: Yargıtay Karar Arama (karararama-services.yargitay.gov.tr) ile Bedesten (mahkeme=yargitay)
karşılaştırması. Olağan koşuya DAHİL DEĞİLDİR. Yalnız HUKUKKIT_CANLI=1:
    HUKUKKIT_CANLI=1 .venv/bin/python -m unittest tests.canli.test_canli_yargitay_site -v
Kurallar: genel hukuk terimleri; kaynak başına en az 1 sn; en çok `BUTCE` istek (site + Bedesten); HUKUKKIT_CANLI_SAYAC
verilirse her istek o dosyaya. CAPTCHA/oturum/erişim sınırında durulur. Yanıt gövdesi yazılmaz; yalnız sayılar,
tarihler ve künyeler depo dışındaki geçici klasöre `yargitay-site-ozet.json` olarak yazılır.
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

BUTCE = 40
SORGULAR = ("kira tespit davası", "ihtiyati tedbir", "haksız fesih tazminat")


def _gun(t):
    try:
        return datetime.datetime.strptime(t, "%d.%m.%Y").date()
    except (TypeError, ValueError):
        return None


def _anahtar(o):
    return (o.esas_no, o.karar_no, o.karar_tarihi)


@unittest.skipUnless(_yol.CANLI, "canlı test: HUKUKKIT_CANLI=1 ile çalışır")
class CanliYargitaySite(unittest.TestCase):
    def test_karsilastirma(self):
        from hukukkit import ag
        from hukukkit.hatalar import KararHatasi
        from hukukkit.karar.arama import istemci_kur
        from hukukkit.karar.hizmet import kart_getir
        from hukukkit.karar.onbellek import Onbellek

        sayac = {"n": 0}
        gercek = ag.genel_tasiyici

        def kayitli(yontem, url, govde, basliklar, zaman_asimi, **ek):
            if sayac["n"] >= BUTCE:
                raise AssertionError("canlı istek üst sınırı doldu")
            sayac["n"] += 1
            p = urllib.parse.urlsplit(url)
            _yol.sayaca_ekle(f"{datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S')}\tkarar\t{p.hostname}\t"
                             f"{yontem} {p.path} (Yargıtay sitesi karşılaştırması)")
            return gercek(yontem, url, govde, basliklar, zaman_asimi, **ek)

        sonuc = {"sorgular": [], "metin": []}
        ag.genel_tasiyici = kayitli
        try:
            with _yol.ag_ac(), tempfile.TemporaryDirectory() as g:
                ki = istemci_kur(Onbellek(Path(g)), bekleme=1.0, onbellek_kullan=False)
                y, b = ki.yargitay_site, ki.bedesten
                for sorgu in SORGULAR:
                    kayit = {"sorgu": sorgu}
                    try:
                        st = y.arama(sorgu, 1, sayfa_boyu=50, siralama="tarih")
                        s20 = y.arama(sorgu, 1, sayfa_boyu=1, tarih_bas=datetime.date(2020, 1, 1))
                        bt = b.arama("+" + " +".join(sorgu.split()), ["yargitay"], None, None, 1, sayfa_boyu=50,
                                     siralama="tarih")
                        b20 = b.arama("+" + " +".join(sorgu.split()), ["yargitay"], datetime.date(2020, 1, 1), None, 1,
                                      sayfa_boyu=1, siralama="tarih")
                    except KararHatasi as h:
                        kayit["hata"] = str(h)[:200]
                        sonuc["sorgular"].append(kayit)
                        break
                    sg = [d for d in (_gun(o.karar_tarihi) for o in st.ogeler) if d]
                    bg = [d for d in (_gun(o.karar_tarihi) for o in bt.ogeler) if d]
                    sa, ba = {_anahtar(o) for o in st.ogeler}, {_anahtar(o) for o in bt.ogeler}
                    yalniz_site = [o for o in st.ogeler if _anahtar(o) not in ba]
                    kayit.update({
                        "site_toplam": st.toplam_bildirilen, "site_2020_sonrasi": s20.toplam_bildirilen,
                        "bedesten_toplam": bt.toplam_bildirilen, "bedesten_2020_sonrasi": b20.toplam_bildirilen,
                        "site_en_yeni": max(sg).strftime("%d.%m.%Y") if sg else None,
                        "bedesten_en_yeni": max(bg).strftime("%d.%m.%Y") if bg else None,
                        "ilk50_ortak": len(sa & ba), "ilk50_yalniz_site": len(yalniz_site),
                        "site_ilk3": [(o.mahkeme, o.esas_no, o.karar_no, o.karar_tarihi) for o in st.ogeler[:3]],
                        "bedesten_ilk3": [(o.mahkeme, o.esas_no, o.karar_no, o.karar_tarihi) for o in bt.ogeler[:3]],
                        "site_daha_yeni_sayisi": sum(1 for d in sg if bg and d > max(bg)),
                    })
                    # sitede olup Bedesten'in ilk 50'sinde olmayan en yeni 2 karar Bedesten'de esas+karar ile aranır
                    denetim = []
                    for o in yalniz_site[:2]:
                        if not (o.esas_no and o.karar_no):
                            continue
                        try:
                            r = b.arama("", ["yargitay"], None, None, 1, sayfa_boyu=10, siralama="alaka",
                                        esas=o.esas_no, karar=o.karar_no)
                            denetim.append({"kunye": (o.mahkeme, o.esas_no, o.karar_no, o.karar_tarihi),
                                            "bedesten_bulunan": len(r.ogeler)})
                        except KararHatasi as h:
                            denetim.append({"kunye": (o.esas_no, o.karar_no), "hata": str(h)[:120]})
                    kayit["yalniz_site_bedesten_denetimi"] = denetim
                    sonuc["sorgular"].append(kayit)
                    if sorgu == SORGULAR[0] and st.ogeler:
                        kart, karar = kart_getir(ki, st.ogeler[0].kimlik)
                        metin = karar.metin if karar else None
                        sonuc["metin"].append({"durum": kart.durum.value, "neden": kart.durum_nedeni[:160],
                                               "uzunluk": len(metin or ""), "link": kart.resmi_link})
        finally:
            ag.genel_tasiyici = gercek
        sonuc["istek_sayisi"] = sayac["n"]
        yol = Path(tempfile.gettempdir()) / "yargitay-site-ozet.json"
        yol.write_text(json.dumps(sonuc, ensure_ascii=False, indent=2), encoding="utf-8")
        print(yol)
        self.assertLessEqual(sayac["n"], BUTCE)


if __name__ == "__main__":
    unittest.main()
