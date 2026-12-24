"""anayasa.py (AYM Kararlar Bilgi Bankası) testleri: ağsız; sahte taşıyıcı ve sahte saat. Bütün kayıtlar uydurmadır
(yıl 2099). Kişi adı taşıyabilen alanlar (basvuruAdi, uyeler, raportorler, kararKonusu) uydurma yer tutucudur ve karta,
önbelleğe ya da künyeye geçmemelidir.

test_mcp.py bu dosyadan `AYM_METIN`, `aym_bb`, `aym_yaniti` alır."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _yol  # noqa: E402,F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import datetime
import os  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from test_karar_istemci import JSON_BASLIK, SahteSaat, SahteTasiyici  # noqa: E402

from hukukkit.karar.anayasa import UC, AnayasaIstemcisi  # noqa: E402
from hukukkit.karar.arama import istemci_kur  # noqa: E402
from hukukkit.karar.hatalar import ErisimSiniriHatasi, SorguReddedildi  # noqa: E402
from hukukkit.karar.hizmet import kart_getir, kartlar_uret  # noqa: E402
from hukukkit.karar.onbellek import Onbellek  # noqa: E402
from hukukkit.karar.tipler import Durum, aym_linki  # noqa: E402

_BUGUN = mock.patch("hukukkit.karar.kart.bugun", return_value=datetime.date(2100, 1, 1))


_TEK_PENCERE = mock.patch.dict(os.environ, {"HUKUKKIT_PENCERE_SAYISI": "1"})


def setUpModule():
    _BUGUN.start()
    _TEK_PENCERE.start()          # bu modül pencere dışı davranışı sınar; pencereli arama: test_karar_pencere


def tearDownModule():
    _TEK_PENCERE.stop()
    _BUGUN.stop()


UUID = "00000000-0000-4000-8000-000000000077"
UUID_ND = "00000000-0000-4000-8000-000000000088"

AYM_METIN = (
    "<html><body><h2>TÜRKİYE CUMHURİYETİ ANAYASA MAHKEMESİ</h2><h3>İKİNCİ BÖLÜM</h3>"
    "<p>UYDURMA BAŞVURUCU BAŞVURUSU</p><p>(Başvuru Numarası: 2099/77)</p><p>Karar Tarihi: 21/12/2099</p>"
    "<p>" + "Bu metin test için uydurulmuş bir bireysel başvuru kararıdır; adil yargılanma hakkına ilişkin genel bir "
    "değerlendirme içerir. " * 4 + "</p></body></html>")


def aym_bb(kimlik=UUID, basvuru="2099/77", tarih="2099-12-21", birim="İkinci Bölüm", icerik=None, **ek):
    d = {"id": kimlik, "basvuruNo": basvuru, "kararTarihi": tarih, "kararVerenBirimLabel": birim,
         "kararTuruBasvuruSonucuLabel": "İhlal", "basvuruAdi": "UYDURMA BAŞVURUCU", "uyeler": ["ÜYE ADI"],
         "raportorler": ["RAPORTÖR ADI"], "kararKonusu": "KONU METNİ"}
    if icerik is not None:
        d["icerik"] = icerik
    d.update(ek)
    return d


def aym_nd(kimlik=UUID_ND, esas="2099/5", karar="2099/9", tarih="2099-06-10", **ek):
    d = {"id": kimlik, "esasNo": esas, "kararNo": karar, "kararTarihi": tarih, "kararTuruDosyaSonucuLabel": "Ret",
         "uyeler": ["ÜYE ADI"]}
    d.update(ek)
    return d


def aym_yaniti(*kayitlar, total=None, durum=200, basliklar=None):
    govde = {"total": len(kayitlar) if total is None else total, "page": 1, "data": list(kayitlar)}
    return durum, dict(JSON_BASLIK if basliklar is None else basliklar), json.dumps(govde, ensure_ascii=False).encode("utf-8")


class Taban(unittest.TestCase):
    def setUp(self):
        g = tempfile.TemporaryDirectory()
        self.addCleanup(g.cleanup)
        self.kok = Path(g.name) / "o"
        self.saat = SahteSaat()

    def kur(self, *yanitlar, onbellek=True):
        t = SahteTasiyici(*yanitlar)
        depo = Onbellek(self.kok, saat=self.saat.simdi) if onbellek else None
        return AnayasaIstemcisi(depo, tasiyici=t, saat=self.saat.simdi, uyu=self.saat.uyu), t


class SorguBicimi(Taban):
    """"-" sunucuya gitmez (haric_yerel), sıralama parametresi yok, ifade aynen."""

    def test_haric_sunucuya_gitmez(self):
        i, t = self.kur(aym_yaniti(aym_bb()))
        s = i.arama('"adil yargılanma hakkı" -mülkiyet -"ifade özgürlüğü"', "aym_bb", sayfa_boyu=10)
        self.assertEqual(t.cagrilar[0][1]["query"], '"adil yargılanma hakkı"')
        self.assertEqual(s.haric_yerel, ("mülkiyet", "ifade özgürlüğü"))
        i2, t2 = self.kur()
        s2 = i2.arama('"adil yargılanma hakkı" -mülkiyet -"ifade özgürlüğü"', "aym_bb", sayfa_boyu=10)
        self.assertEqual((s2.onbellekten, s2.haric_yerel, t2.cagrilar), (True, ("mülkiyet", "ifade özgürlüğü"), []))

    def test_yalniz_haric_istek_atmaz(self):
        i, t = self.kur()
        with self.assertRaises(SorguReddedildi):
            i.arama("-mülkiyet", "aym_bb")
        self.assertEqual(t.cagrilar, [])

    def test_siralama_parametresi_gonderilmez(self):
        i, t = self.kur(aym_yaniti(aym_bb()), aym_yaniti(aym_nd()), onbellek=False)
        i.arama('"adil yargılanma"', "aym_bb", siralama="tarih")
        i.arama('+"mülkiyet hakkı"', "aym_norm", siralama="tarih")
        for _, govde, _ in t.cagrilar:
            self.assertEqual(set(govde), {"kararTipi", "query", "page", "size"})
        self.assertEqual(t.cagrilar[0][1]["query"], '"adil yargılanma"')
        self.assertEqual(t.cagrilar[1][1]["query"], '+"mülkiyet hakkı"')


class Arama(Taban):
    def test_istek_bicimi_ve_kunye(self):
        i, t = self.kur(aym_yaniti(aym_bb()))
        s = i.arama("+adil +yargılanma", "aym_bb", sayfa_boyu=10)
        url, govde, basliklar = t.cagrilar[0]
        self.assertEqual(url, UC)
        self.assertEqual(govde, {"kararTipi": "BireyselBasvuru", "query": "+adil +yargılanma", "page": 1, "size": 10})
        self.assertIn("yargılanma", t.son_govde.decode("utf-8"))           # ham UTF-8, kaçışsız
        self.assertTrue(basliklar["User-Agent"].startswith("hukukkit/"))
        (o,) = s.ogeler
        self.assertEqual((o.kimlik, o.mahkeme, o.basvuru_no, o.karar_tarihi, o.mahkeme_turu),
                         (f"aym-bb:{UUID}", "Anayasa Mahkemesi İkinci Bölüm", "2099/77", "21.12.2099", "aym_bb"))
        self.assertEqual(s.kaynak, "kararlarbilgibankasi.anayasa.gov.tr")
        self.assertIsNone(o.kunye_uyarisi)

    def test_norm_denetimi(self):
        i, t = self.kur(aym_yaniti(aym_nd()))
        (o,) = i.arama("mülkiyet", "aym_norm").ogeler
        self.assertEqual(t.cagrilar[0][1]["kararTipi"], "NormDenetimi")
        self.assertEqual((o.kimlik, o.esas_no, o.karar_no, o.karar_tarihi), (f"aym-nd:{UUID_ND}", "2099/5", "2099/9",
                                                                             "10.06.2099"))

    def test_gecersiz_kimlik_ve_tarih_atlanir_uyarilir(self):
        i, _ = self.kur(aym_yaniti(aym_bb(kimlik="yok"), aym_bb(tarih="6006-09-21")))
        (o,) = i.arama("adil", "aym_bb").ogeler
        self.assertIn("gelecekte", o.kunye_uyarisi)

    def test_tarih_suzgeci_istemcide(self):
        i, _ = self.kur(aym_yaniti(aym_bb(), aym_bb(kimlik=UUID_ND, tarih="2098-01-01")))
        s = i.arama("adil", "aym_bb", tarih_bas=datetime.date(2099, 1, 1))
        self.assertEqual([o.karar_tarihi for o in s.ogeler], ["21.12.2099"])

    def test_onbellek_ikinci_arama_aga_gitmez(self):
        i, t = self.kur(aym_yaniti(aym_bb()))
        i.arama("adil", "aym_bb")
        self.assertTrue(i.arama("adil", "aym_bb").onbellekten)
        self.assertEqual(len(t.cagrilar), 1)

    def test_gecersiz_argumanlar_istek_atmaz(self):
        i, t = self.kur()
        for cagri in (lambda: i.arama("", "aym_bb"), lambda: i.arama("!!!", "aym_bb"), lambda: i.arama("x", "yanlis"),
                      lambda: i.arama("x", "aym_bb", 0), lambda: i.arama("x", "aym_bb", sayfa_boyu=101),
                      lambda: i.getir("aym-bb:yanlis")):
            with self.assertRaises(SorguReddedildi):
                cagri()
        self.assertEqual(t.cagrilar, [])


class Engel(Taban):
    def test_html_ve_bozuk_yanit_engel_yineleme_yok(self):
        for yanit, neden in (((200, {"content-type": "text/html"}, b"<html>bakim</html>"), "JSON yerine HTML"),
                             ((200, {"content-type": "text/html"}, b'<div class="h-captcha"></div>'), "CAPTCHA"),
                             ((200, JSON_BASLIK, b'{"isDisplayCaptcha": true, "data": []}'), "CAPTCHA"),
                             ((200, JSON_BASLIK, b"{bozuk"), "beklenmeyen yanıt şeması"),
                             ((429, {}, b""), "çok fazla istek"), ((503, {}, b""), "sunucu hatası")):
            with self.subTest(neden=neden), tempfile.TemporaryDirectory() as g:
                self.kok = Path(g) / "o"
                yanitlar = (yanit, yanit) if yanit[0] == 429 else (yanit,)  # 429: Erisim bir kez bekleyip yineler (ikinci yanıt da 429)
                i, t = self.kur(*yanitlar)
                with self.assertRaises(ErisimSiniriHatasi) as c:
                    i.arama("adil", "aym_bb")
                self.assertIn(neden, c.exception.neden)
                with self.assertRaises(ErisimSiniriHatasi):
                    i.arama("başka", "aym_bb")
                self.assertEqual(len(t.cagrilar), len(yanitlar))

    def test_karar_metninde_captcha_sozcugu_engel_degil(self):
        metin = AYM_METIN.replace("değerlendirme", "recaptcha ve captcha sözcükleri geçen değerlendirme")
        i, t = self.kur(aym_yaniti(aym_bb(icerik=metin)))
        k = i.getir(f"aym-bb:{UUID}")
        self.assertIn("recaptcha", k.metin)


class Getir(Taban):
    def test_okundu_ve_kunye_yapisal_alandan(self):
        i, t = self.kur(aym_yaniti(aym_bb(icerik=AYM_METIN)))
        kart, karar = kart_getir(i, f"aym-bb:{UUID}")
        self.assertEqual(t.cagrilar[0][1], {"kararTipi": "BireyselBasvuru", "id": UUID, "page": 1, "size": 1})
        self.assertEqual(kart.durum, Durum.OKUNDU, kart.durum_nedeni)
        self.assertEqual(kart.kaynak, "kararlarbilgibankasi.anayasa.gov.tr")
        self.assertEqual(kart.resmi_link, aym_linki("BireyselBasvuru", UUID))
        self.assertNotIn("guncellik", kart.sozluk())
        self.assertNotIn("UYDURMA BAŞVURUCU", json.dumps(kart.sozluk(), ensure_ascii=False))

    def test_baska_kimlik_ya_da_bos_icerik(self):
        i, _ = self.kur(aym_yaniti(aym_bb(kimlik=UUID_ND, icerik=AYM_METIN)), aym_yaniti(aym_bb(icerik="  ")))
        self.assertIsNone(i.getir(f"aym-bb:{UUID}").metin)
        k = i.getir(f"aym-bb:{UUID}")
        self.assertIsNone(k.metin)
        self.assertIn("içeriği döndürmedi", k.neden)

    def test_link_bicimi(self):
        link = aym_linki("BireyselBasvuru", UUID)
        self.assertTrue(link.startswith("https://kararlarbilgibankasi.anayasa.gov.tr/kbb/pages/search/BireyselBasvuru?id="))
        self.assertTrue(link.endswith("&type=BireyselBasvuru"))


@mock.patch.dict(os.environ, _yol.ESKI_ARAMA)   # alaka-sıra öncesi akış (bkz. _yol)
class Birlesik(Taban):
    def test_aym_ve_bedesten_birlikte_kademe_ve_kart(self):
        from test_karar_istemci import arama_yaniti, oge
        bt, at = SahteTasiyici(arama_yaniti(oge("k1"))), SahteTasiyici(aym_yaniti(aym_bb()))
        ki = istemci_kur(Onbellek(self.kok, saat=self.saat.simdi), tasiyici=bt, aym_tasiyici=at, saat=self.saat.simdi,
                         uyu=self.saat.uyu)
        s = ki.ara("adil yargılanma", mahkeme=["yargitay", "aym"], adet=1)          # adet 1: VE dolgusu yok
        # ilk kademe tırnaklı ifade (karar.sorgu); iki kaynağa da tırnağıyla gider
        self.assertEqual(at.cagrilar[0][1]["query"], '+"adil yargılanma"')
        self.assertEqual(bt.cagrilar[0][1]["data"]["phrase"], '+"adil yargılanma"')
        kartlar = kartlar_uret(ki, s, "adil yargılanma")
        self.assertEqual({k.kaynak for k in kartlar}, {"bedesten.adalet.gov.tr/emsal-karar",
                                                       "kararlarbilgibankasi.anayasa.gov.tr"})
        self.assertEqual({k.bulma_kademesi for k in kartlar}, {"ifade"})


if __name__ == "__main__":
    unittest.main()
