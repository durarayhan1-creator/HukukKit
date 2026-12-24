"""CANLI ölçüm: Bedesten, UYAP Emsal, Danıştay Karar Arama ve AYM'ye gerçek istek atar. Olağan koşuya DAHİL DEĞİLDİR.

Yalnız HUKUKKIT_CANLI=1 ile çalışır. Çalıştırma (depo kökünde):
    HUKUKKIT_CANLI=1 .venv/bin/python -m unittest tests.canli.test_canli_karar -v
    (yalnız siteler: ... tests.canli.test_canli_karar.CanliKarar.test_siteler)

Kurallar: yalnız genel hukuk terimleri; kaynak başına istekler arası en az 1 sn; EN ÇOK `BUTCE` istek; HUKUKKIT_CANLI_SAYAC
verilirse her istek için o dosyaya bir satır (tarih, tür, kaynak, amaç). Erişim sınırı/CAPTCHA görülen kaynakta durulur,
yineleme yok. Yanıt gövdesi ve karar metni depoya ve ekrana yazılmaz; yalnız sayılar, künye alanlarının varlığı ve durumlar
geçici klasöre (depo dışı) özet olarak yazılır.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _yol  # noqa: E402  (src yolu, ayar yalıtımı; ağ yalnız ag_ac() içinde açılır)

import contextlib  # noqa: E402
import datetime  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
import urllib.parse  # noqa: E402

BUTCE = 20


class _Bitti(Exception):
    pass


@unittest.skipUnless(_yol.CANLI, "canlı test: HUKUKKIT_CANLI=1 ile çalışır")
class CanliKarar(unittest.TestCase):
    def test_olcum(self):
        self._olc(tam=True)

    def test_siteler(self):
        """Yalnız UYAP Emsal ve Danıştay Karar Arama (Bedesten emsal-karar ucu): en çok 4 istek."""
        self._olc(tam=False)

    def _olc(self, tam: bool):
        from hukukkit import ag
        from hukukkit.hatalar import KararHatasi
        from hukukkit.karar.arama import istemci_kur
        from hukukkit.karar.hizmet import kart_getir, kartlar_uret
        from hukukkit.karar.onbellek import Onbellek

        cikti = Path(tempfile.mkdtemp(prefix="hukukkit-canli-"))     # depo dışı geçici klasör
        self.assertFalse(str(cikti.resolve()).startswith(str(_yol.KOK)), "çıktı depo dışında olmalı")
        sayac = {"n": 0}
        gercek = ag.genel_tasiyici

        def kayitli(yontem, url, govde, basliklar, zaman_asimi, **ek):
            if sayac["n"] >= BUTCE:
                raise AssertionError("canlı istek bütçesi doldu")
            sayac["n"] += 1
            parca = urllib.parse.urlsplit(url)
            _yol.sayaca_ekle(f"{datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S')}\tkarar\t{parca.hostname}\t"
                             f"{yontem} {parca.path} (karar ölçümü)")
            return gercek(yontem, url, govde, basliklar, zaman_asimi, **ek)

        ozet: dict = {"istekler": [], "bulgular": []}

        ag.genel_tasiyici = kayitli
        try:
            with contextlib.suppress(_Bitti), _yol.ag_ac(), tempfile.TemporaryDirectory() as g:
                ki = istemci_kur(Onbellek(Path(g)), bekleme=1.0)

                def ara(etiket, sorgu, **kw):
                    try:
                        s = ki.ara(sorgu, **kw)
                    except KararHatasi as h:
                        ozet["istekler"].append({"etiket": etiket, "hata": str(h)[:200]})
                        return None
                    kartlar = kartlar_uret(ki, s, sorgu)
                    ozet["istekler"].append({
                        "etiket": etiket, "toplam": s.toplam_bildirilen, "adet": len(s.ogeler),
                        "listeler": [{k: v for k, v in l.items() if k in ("ad", "kademe", "gonderilen_sorgu", "toplam",
                                                                         "durum", "neden")} for l in s.listeler],
                        "ilk5_alaka": [o.kimlik for o in sorted(s.ogeler, key=lambda o: o.alaka_sirasi or 0)[:5]],
                        "ilk5_tarih_sirasi": [k.kimlik for k in kartlar[:5]],
                        "tarihler_ilk5": [k.kunye.karar_tarihi for k in kartlar[:5]],
                        "kunye_uyarili": sum(1 for k in kartlar if k.kunye_uyarisi),
                        "kunye_uyarilari": sorted({k.kunye_uyarisi for k in kartlar if k.kunye_uyarisi})[:5],
                        "linkler_ilk2": [k.resmi_link for k in kartlar[:2]],
                        "kaynaklar": sorted({k.kaynak for k in kartlar})})
                    return s, kartlar

                def getir(etiket, kimlik):
                    kart, karar = kart_getir(ki, kimlik)
                    ozet["istekler"].append({"etiket": etiket, "durum": kart.durum.value, "neden": kart.durum_nedeni[:200],
                                             "metin_uzunlugu": len(karar.metin) if karar and karar.metin else 0,
                                             "mime": karar.mime if karar else None, "link": kart.resmi_link,
                                             "kunye_uyarisi": kart.kunye_uyarisi})
                    return kart

                r1 = r2 = None
                if tam:
                    r1 = ara("bedesten kira tespit davası (alaka_tarih)", "kira tespit davası", adet=50)
                    ara("bedesten kira tespit davası (tarih: + ve sortFields birlikte)", "kira tespit davası", adet=10,
                        siralama="tarih")
                    ara("bedesten kira tespit davası (VEYA işleci, + yok)", "kira OR tespit OR davası", adet=10)
                    r2 = ara("bedesten ihtiyati tedbir (alaka_tarih)", "ihtiyati tedbir", adet=50)
                    if r1 and r1[1]:
                        getir("bedesten getir: kira ilk kart", r1[1][0].kimlik)
                    if r2 and r2[1]:
                        getir("bedesten getir: tedbir ilk kart", r2[1][0].kimlik)
                    if r1 and r2:
                        a = [k.kimlik for k in r1[1][:5]]
                        b = [k.kimlik for k in r2[1][:5]]
                        ozet["bulgular"].append({"kira_ve_tedbir_ilk5_ortak": len(set(a) & set(b)), "ilk5_ayni": a == b})
                # UYAP Emsal
                r3 = ara("emsal kira tespit davası", "kira tespit davası", mahkeme=["uyap_emsal"], adet=20)
                if r3 and r3[1]:
                    getir("emsal getir: ilk kart", r3[1][0].kimlik)
                # Danıştay Karar Arama + Bedesten Danıştay
                r4 = ara("danistay_ka imar planı iptal", "imar planı iptal", mahkeme=["danistay_ka"], adet=20)
                if r4 and r4[1]:
                    getir("danistay_ka getir: ilk kart", r4[1][0].kimlik)
                if not tam:
                    ozet["istek_sayisi"] = sayac["n"]
                    raise _Bitti
                ara("bedesten danistay imar planı iptal", "imar planı iptal", mahkeme=["danistay"], adet=20)
                # AYM
                r5 = ara("aym_bb bireysel başvuru adil yargılanma hakkı", "bireysel başvuru adil yargılanma hakkı",
                         mahkeme=["aym_bb"], adet=20)
                if r5 and r5[1]:
                    getir("aym getir: ilk kart", r5[1][0].kimlik)
        finally:
            ag.genel_tasiyici = gercek
        ozet["istek_sayisi"] = sayac["n"]
        (cikti / ("canli-karar-ozet.json" if tam else "canli-karar-siteler.json")).write_text(json.dumps(ozet, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\ncanlı istek: {sayac['n']}; özet klasörü: {cikti}")


if __name__ == "__main__":
    unittest.main()
