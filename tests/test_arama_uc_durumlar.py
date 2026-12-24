"""Arama akışının uçtan uca ve sınır durumları. Başka dosyalardaki testler yinelenmez (tırnaklı öğe biçimi
test_karar_siteler, varyantlar test_karar_yargitay_site, 4 sn aralık test_karar_istemci, tamamlama tablosu test_kol).
Ağsız: sahte taşıyıcılar, sahte saat; künye ve metinler uydurmadır (99. daire yoktur, 2099 yılı)."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import datetime
import json
import os
import types
import unittest
import urllib.parse
from unittest import mock

from test_karar_alaka import ILGILI, SahteAym, SahteSite, Taban, Yonlendirici, so
from test_karar_istemci import SahteSaat, SahteTasiyici, arama_yaniti, oge  # noqa: F401
from test_karar_yargitay_site import JSON, U1, U2, sayfa, soge

from hukukkit.karar.arama import KararIstemcisi
from hukukkit.karar.emsal import DanistayIstemcisi, EmsalIstemcisi
from hukukkit.karar.hatalar import ErisimSiniriHatasi
from hukukkit.karar.istemci import BedestenIstemcisi
from hukukkit.karar.onbellek import Onbellek
from hukukkit.karar.siralama import (ALAKALI, DOGRULANMADI, KISMEN, alaka_olc, parca_yan_atif, olcut_katla,
                                     yan_atif_mi)
from hukukkit.karar.tipler import KAYNAK_AYM, KAYNAK_DANISTAY, KAYNAK_EMSAL, Durum, Kunye
from hukukkit.karar.yargitay_site import YargitaySiteIstemcisi
from hukukkit.mcp.araclar import kart_suz

_BUGUN = mock.patch("hukukkit.karar.kart.bugun", return_value=datetime.date(2100, 1, 1))
U3 = "00000000-0000-4000-8000-0000000000a3"
YAN = "Nafaka, kira tespiti ve tahliye davalarında ücret başlıklı 9. madde"


def setUpModule():
    _BUGUN.start()


def tearDownModule():
    _BUGUN.stop()


def dolgu(n: int) -> str:
    return " ".join(["dolgu"] * n)


# ------------------------------------------------------------------ boşluk toleransı (N=3 / N=4) ve yan atıf
class Aralik(unittest.TestCase):
    Q = "kira tespit davası"

    def test_uc_ve_dort_araya_giren_sozcuk(self):
        uc, dort, bes = (f"kira {dolgu(n)} tespit davası" for n in (3, 4, 5))
        self.assertEqual(alaka_olc(self.Q, uc, aralik=3).sinif, ALAKALI)
        self.assertEqual(alaka_olc(self.Q, uc, aralik=4).sinif, ALAKALI)
        self.assertEqual(alaka_olc(self.Q, dort, aralik=3).sinif, DOGRULANMADI)
        self.assertEqual(alaka_olc(self.Q, dort, aralik=4).sinif, ALAKALI)
        self.assertEqual(alaka_olc(self.Q, bes, aralik=4).sinif, DOGRULANMADI)
        self.assertEqual(alaka_olc(self.Q, dort).sinif, ALAKALI)                  # varsayılan 4

    def test_aralik_her_sozcuk_ciftinde_ayri(self):
        metin = f"kira {dolgu(4)} tespit {dolgu(4)} davası"
        self.assertEqual(alaka_olc(self.Q, metin, aralik=4).sinif, ALAKALI)
        self.assertEqual(alaka_olc(self.Q, f"kira {dolgu(3)} tespit {dolgu(4)} davası", aralik=3).sinif, DOGRULANMADI)

    def test_ortam_degiskeni_olcumu_degistirir(self):
        dort = f"kira {dolgu(4)} tespit davası"
        with mock.patch.dict(os.environ, {"HUKUKKIT_ALAKA_ARALIK": "3"}):
            self.assertEqual(alaka_olc(self.Q, dort).sinif, DOGRULANMADI)
            self.assertEqual(alaka_olc(self.Q, dort, aralik=4).sinif, ALAKALI)    # argüman ortamdan önce

    def test_ayipli_dort_sozcuk_ara_n4(self):
        # sentetik: "ayıplı" ile "mal" arasında 4 sözcük
        metin = "davacıya teslim edilen ayıplı olduğu iddia edilen tohum malları"
        self.assertEqual(alaka_olc("ayıplı mal", metin, aralik=4).sinif, ALAKALI)
        self.assertEqual(alaka_olc("ayıplı mal", metin, aralik=3).sinif, DOGRULANMADI)


class YanAtif(unittest.TestCase):
    def test_baslikli_60_karakter_siniri(self):
        k = olcut_katla("kira tespiti " + "x" * 40 + " başlıklı")
        self.assertTrue(yan_atif_mi(k, 0, len("kira tespiti")))
        k2 = olcut_katla("kira tespiti " + "x" * 70 + " başlıklı")
        self.assertFalse(yan_atif_mi(k2, 0, len("kira tespiti")))

    def test_tarife_ve_madde_birlikte_gerekir(self):
        for once, beklenen in (("avukatlık asgari ücret tarifesinin 9 maddesinde ", True),
                               ("avukatlık asgari ücret tarifesinde ", False),        # madde yok
                               ("kanunun 9 maddesinde ", False)):                    # tarife yok
            k = olcut_katla(once + "kira tespiti")
            with self.subTest(once=once):
                self.assertEqual(yan_atif_mi(k, len(k) - len("kira tespiti"), len(k)), beklenen)

    def test_tarife_150_karakter_oncesi(self):
        k = olcut_katla("tarife madde " + "y" * 160 + " kira tespiti")
        self.assertFalse(yan_atif_mi(k, len(k) - len("kira tespiti"), len(k)))

    def test_snippet_tarife_madde(self):
        self.assertTrue(parca_yan_atif("kira tespit", "Avukatlık Asgari Ücret Tarifesinin 9. maddesinde kira tespiti"))
        self.assertFalse(parca_yan_atif("kira tespit", "Tarife dışı; kira tespiti davasında"))     # madde yok

    def test_yan_atif_ve_gecerli_gecis_birlikte_alakali(self):
        metin = ("y " * 1100) + YAN + " " + ("z " * 50) + "davacı kira tespiti istemiştir"
        m = alaka_olc('"kira tespiti"', metin)
        self.assertEqual(m.sinif, ALAKALI)
        self.assertIn("yan atıf 1", m.not_)


# ------------------------------------------------------------------ KISMEN gizleme ve özet sayısı
def _kart(kimlik, sinif, tarih="01.01.2099", kn=2):
    return types.SimpleNamespace(kimlik=kimlik, alaka_sinifi=sinif, kademe_no=kn, karsi_gorus=False,
                                 resmi_link=None, durum=Durum.OKUNDU, alaka_notu="",
                                 kunye=Kunye("99. Hukuk Dairesi", "2099/1", "2099/2", tarih, "yargitay"))


class KismenGizleme(unittest.TestCase):
    def test_kismen_listelenmez_sayilir(self):
        kartlar = [_kart("a", ALAKALI), _kart("b", KISMEN), _kart("c", KISMEN), _kart("d", DOGRULANMADI)]
        gosterilen, ozet = kart_suz(kartlar)
        self.assertEqual([k.kimlik for k in gosterilen], ["a"])
        self.assertIn("gösterilmeyen: KISMEN 2, ALAKA DOĞRULANMADI 1", ozet["ozet_satiri"])
        self.assertEqual(ozet["gosterilmeyen"][KISMEN], 2)
        gosterilen, ozet = kart_suz(kartlar, dogrulanmadi=True)          # dogrulanmadi=true KISMEN'i açmaz
        self.assertEqual([k.kimlik for k in gosterilen], ["a", "d"])
        self.assertIn("gösterilmeyen: KISMEN 2, ALAKA DOĞRULANMADI 0", ozet["ozet_satiri"])

    def test_metinsiz_eleme_sayisi_ozette(self):
        _, ozet = kart_suz([_kart("a", ALAKALI)], elenen={"yan_atif": 2, "fuzzy_only": 3})
        self.assertIn("metin okunmadan elenen: yan atıf 2, FUZZY_ONLY 3", ozet["ozet_satiri"])


# ------------------------------------------------------------------ Yargıtay KA uçtan uca: tırnak, "+" yok, FUZZY_ONLY
class YargitayYonlendirici:
    """Yargıtay KA sahte taşıyıcısı: liste isteği -> aynı sayfa; /karar/<uuid> -> metin."""

    def __init__(self, ogeler, metinler, toplam=40):
        self.ogeler, self.metinler, self.toplam = ogeler, metinler, toplam
        self.cagrilar = []

    def __call__(self, yontem, url, govde, basliklar, zaman_asimi):
        self.cagrilar.append(url)
        yol = urllib.parse.urlsplit(url).path
        if "/karar/" in yol:
            u = yol.rsplit("/", 1)[-1]
            o = next(x for x in self.ogeler if x["id"] == u)
            return 200, dict(JSON), json.dumps({**o, "kvtcontent": f"<p>{self.metinler[u]}</p>"}).encode()
        return sayfa(*self.ogeler, toplam=self.toplam)

    def aramalar(self):
        return [dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(u).query)) for u in self.cagrilar
                if "/karar/" not in urllib.parse.urlsplit(u).path]


class YargitayKAAkis(Taban):
    def kur_ysite(self, t):
        b = BedestenIstemcisi(Onbellek(self.kok, saat=self.saat.simdi), tasiyici=Yonlendirici(), saat=self.saat.simdi,
                              uyu=self.saat.uyu)
        ys = YargitaySiteIstemcisi(None, tasiyici=t, saat=self.saat.simdi, uyu=self.saat.uyu)
        return KararIstemcisi(b, SahteAym(kaynak=KAYNAK_AYM), saat=self.saat.simdi,
                              emsal=SahteSite(kaynak=KAYNAK_EMSAL), yargitay_site=ys)

    def test_tirnak_korunur_arti_gitmez_bulanik_ve_yan_atif_elenir(self):
        ogeler = [dict(soge(U1, esas=(2099, 1)), matchType="PHRASE", snippet="davacı <em>kira tespit davası</em>"),
                  dict(soge(U2, esas=(2099, 3), karar=(2099, 4)), matchType="FUZZY_ONLY"),
                  dict(soge(U3, esas=(2099, 5), karar=(2099, 6)), matchType="PHRASE",
                       snippet="Nafaka, <em>kira tespit davası</em> ve tahliye davalarında ücret başlıklı")]
        t = YargitayYonlendirici(ogeler, {U1: ILGILI, U2: ILGILI, U3: ILGILI})
        s = self.kur_ysite(t).ara("kira tespit davası", mahkeme=["yargitay_site"])
        aramalar = t.aramalar()
        self.assertTrue(aramalar)
        for q in aramalar:
            self.assertNotIn("+", q["searchText"])
            self.assertNotRegex(q["searchText"], r"\b(AND|OR|NOT)\b")
        self.assertEqual(aramalar[0]["searchText"], '"kira tespit davası"')
        self.assertNotIn("sortOrder", aramalar[0])                                  # sunucu alaka sırası
        tarihli = [q for q in aramalar if q.get("sortOrder") == "tarih_desc"]
        self.assertTrue(tarihli and all(q["searchText"].startswith('"') for q in tarihli))   # en yeni: tırnaklı
        self.assertEqual({o.kimlik for o in s.ogeler}, {f"yargitay-site:{U1}"})
        e = s.alaka["elenen_metinsiz"]
        self.assertGreaterEqual(e["fuzzy_only"], 1)
        self.assertGreaterEqual(e["yan_atif"], 1)
        okunan = [u for u in t.cagrilar if "/karar/" in u]
        self.assertFalse(any(U2 in u or U3 in u for u in okunan))                   # elenenlerin metni okunmaz


# ------------------------------------------------------------------ UYAP Emsal / Danıştay KA / Bedesten: tırnak akışta
class TirnakAkista(Taban):
    def test_emsal_ve_danistay_tek_oge_tirnakli(self):
        t = SahteTasiyici(arama_yaniti(), arama_yaniti())
        b = BedestenIstemcisi(None, tasiyici=t, saat=self.saat.simdi, uyu=self.saat.uyu)
        EmsalIstemcisi(b).arama('+"kira tespit davası"')
        DanistayIstemcisi(b).arama('+"imar planı iptal"')
        for (_, govde, _), ifade in zip(t.cagrilar, ("kira tespit davası", "imar planı iptal")):
            d = govde["data"]
            self.assertEqual(d["andKelimeler"], [f'"{ifade}"'])
            self.assertEqual((d["orKelimeler"], d["notKelimeler"]), ([], []))
            self.assertEqual((d["sortFieldKod"], d["sortDirection"]), (2, "DESC"))

    def test_bedesten_ilk_kademe_tirnakli_phrase(self):
        liste = [oge(f"k{i}", esasNoSira=i + 1, kararNoSira=100 + i) for i in range(10)]
        bt = Yonlendirici(liste=liste, metinler={o["documentId"]: ILGILI for o in liste})
        self.kur(bedesten=bt).ara("kira tespit davası", mahkeme=["yargitay"])
        phrases = [d["phrase"] for _, d in bt.cagrilar]
        self.assertEqual(phrases[0], '+"kira tespit davası"')
        self.assertTrue(all("*" not in p for p in phrases))
        self.assertFalse(any(d.get("sortDirection") == "asc" for _, d in bt.cagrilar))
        self.assertNotIn("kira tespit davası", phrases)                            # düz (VEYA) sorgu gönderilmez


# ------------------------------------------------------------------ getEmsalKarar ayrı engel kaydı (429)
class AyriEngel(Taban):
    def kur_b(self, *yanitlar):
        t = SahteTasiyici(*yanitlar)
        return BedestenIstemcisi(Onbellek(self.kok, saat=self.saat.simdi), tasiyici=t, saat=self.saat.simdi,
                                 uyu=self.saat.uyu), t

    def test_searchdocuments_429_emsali_kapatmaz(self):
        b, t = self.kur_b((429, {"Retry-After": "3"}, b""), (429, {"Retry-After": "3"}, b""),
                          arama_yaniti(oge("E1", tur="ISTINAFHUKUK", daire="Uydurma BAM 3. Hukuk Dairesi")))
        with self.assertRaises(ErisimSiniriHatasi):
            b.arama("kira")
        with self.assertRaises(ErisimSiniriHatasi):                              # engel kaydı: istek atılmaz
            b.arama("tahliye")
        self.assertEqual(len(t.cagrilar), 2)
        s = EmsalIstemcisi(b).arama("+kira")
        self.assertEqual([o.kimlik for o in s.ogeler], ["emsal:E1"])
        self.assertTrue(t.cagrilar[-1][0].endswith("/getEmsalKarar"))
        self.assertTrue((self.kok / "durum" / "engel.json").is_file())
        self.assertFalse((self.kok / "durum" / "emsal_engel.json").exists())

    def test_emsal_429_bedesteni_kapatmaz(self):
        b, t = self.kur_b((429, {"Retry-After": "3"}, b""), (429, {"Retry-After": "3"}, b""),
                          arama_yaniti(oge("k1")))
        with self.assertRaises(ErisimSiniriHatasi):
            DanistayIstemcisi(b).arama("+imar")
        with self.assertRaises(ErisimSiniriHatasi):
            EmsalIstemcisi(b).arama("+kira")                                       # aynı kanal: kapalı
        self.assertEqual(len(t.cagrilar), 2)
        self.assertEqual([o.kimlik for o in b.arama("kira").ogeler], ["k1"])
        self.assertTrue(t.cagrilar[-1][0].endswith("/searchDocuments"))
        self.assertTrue((self.kok / "durum" / "emsal_engel.json").is_file())
        self.assertFalse((self.kok / "durum" / "engel.json").exists())


# ------------------------------------------------------------------ tamamlama sırası (akış)
class Bozuk(Yonlendirici):
    def __call__(self, url, govde, basliklar, zaman_asimi):
        if url.endswith("/searchDocuments"):
            return 503, {}, b""
        return super().__call__(url, govde, basliklar, zaman_asimi)


class Tamamlama(Taban):
    def kur_d(self, bedesten, danistay):
        self.bt = bedesten
        b = BedestenIstemcisi(Onbellek(self.kok, saat=self.saat.simdi), tasiyici=bedesten, saat=self.saat.simdi,
                              uyu=self.saat.uyu)
        return KararIstemcisi(b, SahteAym(kaynak=KAYNAK_AYM), saat=self.saat.simdi, emsal=SahteSite(kaynak=KAYNAK_EMSAL),
                              danistay=danistay, yargitay_site=SahteSite())

    def test_danistay_bedesten_sonra_danistay_ka(self):
        d = SahteSite(kaynak=KAYNAK_DANISTAY,
                      sayfalar=[[so("danistay-ka:D1", "01.01.2099", tur="danistay", kaynak=KAYNAK_DANISTAY,
                                    daire="99. Daire")]],
                      metinler={"danistay-ka:D1": "Uydurma. İmar planı iptal davası açılmıştır."})
        s = self.kur_d(Bozuk(), d).ara("imar planı iptal", kol="idare")
        self.assertTrue(any("ERİŞİLEMEDİ; Danıştay Karar Arama ile tamamlandı" in u for u in s.uyarilar), s.uyarilar)
        self.assertIn("danistay-ka:D1", [o.kimlik for o in s.ogeler])
        sira = [(x.get("tur"), x.get("durum")) for x in s.listeler]
        self.assertEqual(sira[:2], [("bedesten", "ERİŞİLEMEDİ"), ("danistay_ka", "bulundu")])   # Bedesten -> Danıştay KA

    def test_yargitay_bedesten_once_sonra_yargitay_ka(self):
        # Bedesten çalışıyorsa Yargıtay KA tamamlama uyarısı yok; Bedesten listesi ilk istektir
        liste = [oge(f"k{i}", esasNoSira=i + 1, kararNoSira=100 + i) for i in range(10)]
        bt = Yonlendirici(liste=liste, metinler={o["documentId"]: ILGILI for o in liste})
        site = SahteSite(sayfalar=[[so("yargitay-site:y1", "01.01.2099")]], metinler={"yargitay-site:y1": ILGILI})
        s = self.kur(bedesten=bt, site=site).ara("kira tespit davası", kol="hukuk")
        self.assertFalse(any("tamamlan" in u for u in s.uyarilar))
        turler = [x.get("tur") for x in s.listeler]
        self.assertLess(turler.index("bedesten"), turler.index("yargitay_site"))          # Bedesten önce

    def test_istinaf_uyap_emsal_ile_tamamlanir(self):
        emsal = SahteSite(kaynak=KAYNAK_EMSAL, sayfalar=[[so("emsal:E1", "01.01.2099", tur="istinaf",
                                                             kaynak=KAYNAK_EMSAL, daire="Uydurma BAM 3. HD")]],
                          metinler={"emsal:E1": ILGILI})
        site = SahteSite(sayfalar=[[so("yargitay-site:y1", "01.01.2099")]], metinler={"yargitay-site:y1": ILGILI})
        s = self.kur(bedesten=Bozuk(), site=site, emsal=emsal).ara("kira tespit davası", kol="hukuk")
        for ad in ("Yargıtay Karar Arama", "UYAP Emsal"):
            self.assertTrue(any(f"ERİŞİLEMEDİ; {ad} ile tamamlandı" in u for u in s.uyarilar), s.uyarilar)
        kim = [o.kimlik for o in s.ogeler]
        self.assertIn("emsal:E1", kim)
        self.assertIn("yargitay-site:y1", kim)
        sira = [x.get("tur") for x in s.listeler]
        self.assertEqual(sira[0], "bedesten")
        self.assertLess(sira.index("yargitay_site"), len(sira))
        self.assertIn("uyap_emsal", sira)


# ------------------------------------------------------------------ sorgu_denetle yokluğu
class SorguDenetimiYok(unittest.TestCase):
    def test_modullerde_oznitelik_yok(self):
        import hukukkit.dogrula.komut as dk
        import hukukkit.hatalar as h
        import hukukkit.karar as k
        import hukukkit.mcp.araclar as ma
        from hukukkit.karar import anayasa, arama, emsal, hizmet, istemci, komut, sorgu, yargitay_site
        for m in (sorgu, istemci, arama, emsal, yargitay_site, anayasa, hizmet, komut, ma, dk, h, k):
            with self.subTest(modul=m.__name__):
                self.assertFalse(hasattr(m, "sorgu_denetle"))
                self.assertFalse([x for x in dir(m) if "denetle" in x.lower() and "sorgu" in x.lower()])

    def test_kisisel_veri_kalibi_yargitay_ka_ve_emsale_gider(self):
        saat = SahteSaat()
        t = YargitayYonlendirici([], {}, toplam=10)
        ys = YargitaySiteIstemcisi(None, tasiyici=t, saat=saat.simdi, uyu=saat.uyu)
        tel = "kira 0555 000 00 00"
        ys.arama(tel)
        self.assertEqual(t.aramalar()[0]["searchText"], tel)
        ta = SahteTasiyici(arama_yaniti())
        b = BedestenIstemcisi(None, tasiyici=ta, saat=saat.simdi, uyu=saat.uyu)
        on_bir = "karar " + "1" * 11
        EmsalIstemcisi(b).arama(on_bir)
        d = ta.cagrilar[0][1]["data"]
        self.assertIn("1" * 11, d["andKelimeler"] + d["orKelimeler"])


if __name__ == "__main__":
    unittest.main()
