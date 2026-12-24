"""Ortak daire/kurul normalleştirmesi (hukukkit.daire) ve kaynaklar arası künye tekilleştirmesi (dogrula + karar/arama).
Ağsız: sahte istemciler. Bütün künyeler uydurmadır (2099, 98./99. daire)."""
import _yol  # noqa: F401

import datetime as dt
import tempfile
import unittest
from pathlib import Path

from hukukkit import daire
from hukukkit.dogrula import ayikla as dk
from hukukkit.dogrula.hizmet import dogrula, link_blogu, rapor
from hukukkit.dogrula.karsilastir import BELIRSIZ, ESLESTI, daire_norm
from hukukkit.dogrula.kaynak import ResmiKaynak
from hukukkit.karar.arama import rrf_birlestir, tekil_anahtarlar
from hukukkit.karar.tipler import KAYNAK_DANISTAY, KAYNAK_EMSAL, KAYNAK_YARGITAY_SITE

from tests.test_dogrula_kaynak import SahteKararIstemcisi, oge, sonuc

BEDESTEN = "bedesten.adalet.gov.tr/emsal-karar"
U1 = "00000000-0000-4000-8000-0000000000d1"
U2 = "00000000-0000-4000-8000-0000000000d2"
ATIF = "Yargıtay 98. HD, E. 2099/970, K. 2099/3821, T. 25.11.2099"


class SahteSite:
    def __init__(self, *sonuclar):
        self.sonuclar, self.cagrilar = list(sonuclar), []

    def numara_ara(self, esas=None, karar=None, **_):
        self.cagrilar.append((esas, karar))
        return self.sonuclar.pop(0) if self.sonuclar else sonuc()


def bedesten_oge(**k):
    d = dict(kimlik="b98", mahkeme="98. Hukuk Dairesi", esas="2099/970", karar="2099/3821", tarih="25.11.2099",
             tur="yargitay", kaynak=BEDESTEN)
    d.update(k)
    return oge(**d)


def site_oge(**k):
    d = dict(kimlik=f"yargitay-site:{U1}", mahkeme="Yargıtay 98. Hukuk Dairesi", esas="2099/970", karar="2099/3821",
             tarih="25.11.2099", tur="yargitay_site", kaynak=KAYNAK_YARGITAY_SITE)
    d.update(k)
    return oge(**d)


def site_kaynagi(*site_ogeleri, bedesten=None, **kw):
    ist = SahteKararIstemcisi([sonuc(*(bedesten or [bedesten_oge()]))])
    ist.yargitay_site = SahteSite(sonuc(*site_ogeleri))
    return ResmiKaynak(ist, yargitay_site=True, **kw)


class DaireNormTestleri(unittest.TestCase):
    def test_hukuk_dairesi_yazimlari_esdeger(self):
        beklenen = daire.daire_norm("3. Hukuk Dairesi")
        for yazim in ("3. HD", "3.Hukuk Dairesi", "YARGITAY 3. HUKUK DAİRESİ", "Yargıtay 3. Hukuk Dairesi.",
                      "3 HD", "3.HD", "Yargıtay 3. Hukuk Dairesi", "T.C. Yargıtay 3. Hukuk Dairesi",
                      "(Kapatılan) 3. Hukuk Dairesi", "  yargıtay   3.  hukuk  dairesi "):
            with self.subTest(yazim=yazim):
                self.assertEqual(daire.daire_norm(yazim), beklenen)
        self.assertNotEqual(daire.daire_norm("13. Hukuk Dairesi"), beklenen)
        self.assertNotEqual(daire.daire_norm("3. Ceza Dairesi"), beklenen)

    def test_ceza_kurul_bam_danistay(self):
        esit = [("3. CD", "Yargıtay 3. Ceza Dairesi"), ("HGK", "Yargıtay Hukuk Genel Kurulu"),
                ("YHGK", "Hukuk Genel Kurulu"), ("CGK", "Ceza Genel Kurulu"),
                ("İDDK", "Danıştay İdari Dava Daireleri Kurulu"), ("VDDK", "Vergi Dava Daireleri Kurulu"),
                ("Danıştay 4. D.", "4. Daire"), ("DANIŞTAY 4. DAİRESİ", "4. Daire"),
                ("İstanbul BAM 12. HD", "İstanbul Bölge Adliye Mahkemesi 12. Hukuk Dairesi"),
                ("Anayasa Mahkemesi Genel Kurul", "Genel Kurul")]
        for a, b in esit:
            with self.subTest(a=a, b=b):
                self.assertEqual(daire.daire_norm(a), daire.daire_norm(b))
        self.assertNotEqual(daire.daire_norm("İstanbul BAM 12. HD"), daire.daire_norm("Ankara BAM 12. HD"))
        self.assertNotEqual(daire.daire_norm("HGK"), daire.daire_norm("CGK"))

    def test_karsilastir_ortak_islevi_kullanir(self):
        self.assertIs(daire_norm, daire.daire_norm)

    def test_tarih_bicimleri(self):
        gun = dt.date(2099, 11, 25)
        for yazim in ("25.11.2099", "25/11/2099", "2099-11-25", "2099-11-25T00:00:00Z", "2099-11-25T03:00:00+03:00",
                      "2099-11-25 00:00:00", " 25.11.2099 ", "25-11-2099"):
            with self.subTest(yazim=yazim):
                self.assertEqual(daire.tarih_coz(yazim), gun)
        for kotu in (None, "", "32.13.2099", "yarın", "2099/11/25x"):
            with self.subTest(kotu=kotu):
                self.assertIsNone(daire.tarih_coz(kotu))

    def test_kurum_ailesi(self):
        self.assertEqual(daire.kurum_ailesi("yargitay"), daire.kurum_ailesi("yargitay_site"))
        self.assertEqual(daire.kurum_ailesi("danistay"), daire.kurum_ailesi("danistay_ka"))
        self.assertEqual({daire.kurum_ailesi(t) for t in ("istinaf", "yerel", "uyap_emsal")}, {"adli"})
        self.assertNotEqual(daire.kurum_ailesi("aym_bb"), daire.kurum_ailesi("aym_norm"))
        self.assertNotEqual(daire.kurum_ailesi("yargitay"), daire.kurum_ailesi("danistay"))

    def test_kunye_anahtari(self):
        a = daire.kunye_anahtari("yargitay", "98. HD", "2099/970", "2099/3821", "25.11.2099")
        b = daire.kunye_anahtari("yargitay_site", "Yargıtay 98. Hukuk Dairesi", " 2099/970 ", "2099/03821",
                                 "2099-11-25T00:00:00Z")
        self.assertEqual(a, b)
        self.assertEqual(a[-1], dt.date(2099, 11, 25))
        self.assertIsNone(daire.kunye_anahtari("yargitay", "98. HD", "2099/970", None, "25.11.2099"))
        self.assertIsNone(daire.kunye_anahtari("yargitay", "98. HD", "2099/970", "2099/3821", "çözülemez"))


class DogrulaTekilTestleri(unittest.TestCase):
    def test_hata_yeniden_uretimi_site_acik_yine_eslesti_iki_link(self):
        kapali = dogrula(ATIF, ResmiKaynak(SahteKararIstemcisi([sonuc(bedesten_oge())])), oku=False)[0]
        self.assertEqual(kapali.sonuc, ESLESTI, kapali.neden)
        acik = dogrula(ATIF, site_kaynagi(site_oge()), oku=False)
        k = acik[0]
        self.assertEqual(k.sonuc, ESLESTI, k.neden)
        self.assertEqual(k.resmi_link, kapali.resmi_link)                                  # ilk bulunan (Bedesten) kalır
        site_linki = f"https://karararama.yargitay.gov.tr/kararlar/{U1}"
        self.assertEqual([e["link"] for e in k.ek_linkler], [site_linki])
        blok = link_blogu(acik)
        satirlar = [s for s in blok.splitlines() if s.startswith("- ")]
        self.assertEqual(len(satirlar), 1)                                                 # bir atıf, bir satır
        self.assertIn(kapali.resmi_link, satirlar[0])
        self.assertIn(f"ayrıca: {site_linki} ({KAYNAK_YARGITAY_SITE})", satirlar[0])
        self.assertTrue(satirlar[0].startswith(f"- {k.bulunan} — {kapali.resmi_link}"))
        r = rapor(acik)
        self.assertIn(f"- Ayrıca ({KAYNAK_YARGITAY_SITE}): {site_linki}", r)

    def test_esdeger_daire_yazimlari_eslesti(self):
        for yazim in ("98. HD", "98.Hukuk Dairesi", "YARGITAY 98. HUKUK DAİRESİ", "Yargıtay 98. Hukuk Dairesi."):
            with self.subTest(yazim=yazim):
                k = dogrula(ATIF, site_kaynagi(site_oge(mahkeme=yazim)), oku=False)[0]
                self.assertEqual(k.sonuc, ESLESTI, k.neden)
                self.assertEqual(len(k.ek_linkler), 1)

    def test_tarih_bicimi_farki_eslesti(self):
        for tarih in ("2099-11-25", "2099-11-25T00:00:00Z"):
            with self.subTest(tarih=tarih):
                k = dogrula(ATIF, site_kaynagi(site_oge(tarih=tarih)), oku=False)[0]
                self.assertEqual(k.sonuc, ESLESTI, k.neden)
                self.assertEqual(len(k.ek_linkler), 1)

    def test_numara_sifir_ve_daire_eki_farki_eslesti(self):
        k = dogrula(ATIF, site_kaynagi(site_oge(karar="2099/03821")), oku=False)[0]
        self.assertEqual(k.sonuc, ESLESTI, k.neden)

    def test_yerel_kayit_eklenince_dusmez(self):
        with tempfile.TemporaryDirectory() as g:                                            # kayıt önceden yüklü
            kaynak = site_kaynagi(site_oge(), yargitay_kayit=Path(g))
            kayit_adaylari = [{"kimlik": "yargitay-site:" + U2, "mahkeme": "Yargıtay 98. Hukuk Dairesi",
                               "daire": "98. Hukuk Dairesi", "esas": "2099/970", "karar": "2099/3821",
                               "tarih": "25.11.2099", "başvuru no": None, "link": None,
                               "kaynak": "kullanıcı kaydı", "mahkeme_turu": "yargitay", "kunye_uyarisi": None,
                               "_yerel": ("YALNIZ_KÜNYE", "uydurma")}]
            kaynak._kayit_adaylari, kaynak._kayit_notlari = kayit_adaylari, ["kayıt dizini: 1 dosya okundu"]
            k = dogrula(ATIF, kaynak, oku=False)[0]
        self.assertEqual(k.sonuc, ESLESTI, k.neden)
        self.assertEqual(sum("aynı karar ayrıca" in u for u in k.uyarilar), 2)            # site + yerel kayıt
        self.assertNotIn("resmî kaynak doğrulaması değildir", " ".join(k.uyarilar))       # birincil kayıt resmî

    def test_gercekten_farkli_kararlar_belirsiz(self):
        atif = "Yargıtay E. 2099/970, K. 2099/3821"                                         # daire ve tarih yok
        for fark in ({"mahkeme": "Yargıtay 99. Hukuk Dairesi"}, {"tarih": "26.11.2099"},
                     {"mahkeme": "Yargıtay 98. Ceza Dairesi"}):
            with self.subTest(fark=fark):
                k = dogrula(atif, site_kaynagi(site_oge(**fark)), oku=False)[0]
                self.assertEqual(k.sonuc, BELIRSIZ, k.neden)
                self.assertEqual(len(k.adaylar), 2)

    def test_hizmet_ayni_kunyeli_tamlari_birlestirir(self):
        """Kaynak tekilleştirmesi kaçırsa da (sahte kaynak) aynı künyeli iki tam kayıt BELİRSİZ'e düşürmez."""
        class Kaynak:
            istek_sayisi = 0

            def karar_ara(self, atif):
                return {"adaylar": [
                    {"kimlik": "b98", "mahkeme": "Yargıtay 98. Hukuk Dairesi", "daire": "98. Hukuk Dairesi",
                     "esas": "2099/970", "karar": "2099/3821", "tarih": "25.11.2099", "link": "https://x.invalid/1",
                     "kaynak": BEDESTEN, "mahkeme_turu": "yargitay"},
                    {"kimlik": "s98", "mahkeme": "YARGITAY 98. HUKUK DAİRESİ", "daire": "YARGITAY 98. HUKUK DAİRESİ",
                     "esas": "2099/970", "karar": "2099/3821", "tarih": "2099-11-25", "link": "https://x.invalid/2",
                     "kaynak": KAYNAK_YARGITAY_SITE, "mahkeme_turu": "yargitay_site"}]}

            def karar_metni(self, aday):
                return "YALNIZ_KÜNYE", "sahte"
        k = dogrula(ATIF, Kaynak(), oku=False)[0]
        self.assertEqual(k.sonuc, ESLESTI, k.neden)
        self.assertEqual(k.resmi_link, "https://x.invalid/1")
        self.assertEqual([e["link"] for e in k.ek_linkler], ["https://x.invalid/2"])

    def test_danistay_ka_ve_bedesten_danistay(self):
        b = oge(kimlik="d98", mahkeme="4. Daire", esas="2099/50", karar="2099/60", tarih="03.04.2099", tur="danistay")
        s = oge(kimlik="danistay-ka:d98ka", mahkeme="Danıştay 4. Dairesi", esas="2099/50", karar="2099/60",
                tarih="2099-04-03", tur="danistay_ka", kaynak=KAYNAK_DANISTAY)
        r = ResmiKaynak(SahteKararIstemcisi([sonuc(b, s)])).karar_ara(
            dk.KararAtfi(metin="x", bas=0, son=1, mahkeme_turu="danistay", daire="4. D.", esas="2099/50",
                         karar="2099/60", tarih="03.04.2099"))
        self.assertEqual(len(r["adaylar"]), 1)
        self.assertEqual([e["kaynak"] for e in r["adaylar"][0]["ayrica"]], [KAYNAK_DANISTAY])

    def test_uyap_emsal_ve_istinaf(self):
        b = oge(kimlik="i98", mahkeme="İstanbul Bölge Adliye Mahkemesi 98. Hukuk Dairesi", esas="2099/7",
                karar="2099/8", tarih="05.06.2099", tur="istinaf")
        s = oge(kimlik="emsal:i98e", mahkeme="İSTANBUL BAM 98. HD", esas="2099/7", karar="2099/8",
                tarih="2099-06-05T00:00:00", tur="uyap_emsal", kaynak=KAYNAK_EMSAL)
        a = oge(kimlik="i99", mahkeme="Ankara Bölge Adliye Mahkemesi 98. Hukuk Dairesi", esas="2099/7",
                karar="2099/8", tarih="05.06.2099", tur="istinaf")
        r = ResmiKaynak(SahteKararIstemcisi([sonuc(b, s, a)])).karar_ara(
            dk.KararAtfi(metin="x", bas=0, son=1, mahkeme_turu="istinaf", daire=None, esas="2099/7", karar="2099/8",
                         tarih=None))
        self.assertEqual([d["kimlik"] for d in r["adaylar"]], ["i98", "i99"])               # Ankara ayrı kalır
        self.assertEqual([e["kaynak"] for e in r["adaylar"][0]["ayrica"]], [KAYNAK_EMSAL])

    def test_farkli_kurum_ailesi_birlesmez(self):
        y = oge(kimlik="y1", mahkeme="4. Daire", esas="2099/50", karar="2099/60", tarih="03.04.2099", tur="yargitay")
        d = oge(kimlik="d1", mahkeme="4. Daire", esas="2099/50", karar="2099/60", tarih="03.04.2099", tur="danistay")
        r = ResmiKaynak(SahteKararIstemcisi([sonuc(y, d)])).karar_ara(
            dk.KararAtfi(metin="x", bas=0, son=1, mahkeme_turu=None, daire=None, esas="2099/50", karar="2099/60",
                         tarih=None))
        self.assertEqual(len(r["adaylar"]), 2)


class TekillestirTestleri(unittest.TestCase):
    def test_ayni_link_bir_kez_girdi_degismez_kaynaklar_arasi_kipi(self):
        from hukukkit.dogrula.kaynak import tekillestir
        temel = {"mahkeme_turu": "yargitay", "daire": "98. Hukuk Dairesi", "esas": "2099/1", "karar": "2099/2",
                 "tarih": "01.02.2099"}
        a = dict(temel, kimlik="a", kaynak="A", link="https://x.invalid/a")
        b = dict(temel, kimlik="b", kaynak="B", link="https://x.invalid/a", tarih="2099-02-01")
        c = dict(temel, kimlik="c", kaynak="A", link="https://x.invalid/c")
        t = tekillestir([a, b, c])
        self.assertEqual(len(t), 1)
        self.assertEqual([e["link"] for e in t[0]["ayrica"]], ["https://x.invalid/c"])     # aynı link yazılmaz
        self.assertNotIn("ayrica", a)
        t2 = tekillestir([a, c], yalniz_kaynaklar_arasi=True)                               # aynı kaynak: ayrı kalır
        self.assertEqual([d["kimlik"] for d in t2], ["a", "c"])


class AramaTekilTestleri(unittest.TestCase):
    def test_site_ve_bedesten_tekillesir_13_ile_3_tekillesmez(self):
        bed = [bedesten_oge(kimlik="b3", mahkeme="3. Hukuk Dairesi"),
               bedesten_oge(kimlik="b13", mahkeme="13. Hukuk Dairesi")]
        site = [site_oge(kimlik=f"yargitay-site:{U1}", mahkeme="Yargıtay 3. Hukuk Dairesi", tarih="2099-11-25")]
        birlesik = rrf_birlestir([bed, site])
        self.assertEqual(sorted(o.kimlik for o in birlesik), ["b13", "b3"])

    def test_anahtar_normallestirilmis(self):
        a = tekil_anahtarlar(bedesten_oge(mahkeme="3. Hukuk Dairesi"))
        b = tekil_anahtarlar(site_oge(mahkeme="YARGITAY 3. HUKUK DAİRESİ", tarih="2099-11-25T00:00:00Z"))
        self.assertTrue(set(a) & set(b))
        c = tekil_anahtarlar(site_oge(mahkeme="Yargıtay 13. Hukuk Dairesi"))
        self.assertFalse({x for x in a if x[0] == "kunye"} & set(c))

    def test_ayni_kaynakta_kunye_birlesmez(self):
        bed = [bedesten_oge(kimlik="b1"), bedesten_oge(kimlik="b2")]
        self.assertEqual(len(rrf_birlestir([bed])), 2)


class AileVeSiraTestleri(unittest.TestCase):
    """Uç durumlar: UYAP Emsal ailesi, boş daire anahtarı, sıra sayı sözcükleri, BGK/İDDK."""

    def test_uyap_emsal_ailesi_kurumdan(self):
        self.assertEqual(daire.kurum_ailesi("uyap_emsal", "Yargıtay 98. Hukuk Dairesi"), "yargitay")
        self.assertEqual(daire.kurum_ailesi("uyap_emsal", "DANIŞTAY 4. DAİRESİ"), "danistay")
        self.assertEqual(daire.kurum_ailesi("uyap_emsal", "İstanbul BAM 98. HD"), "adli")
        self.assertEqual(daire.kurum_ailesi("uyap_emsal", "Ankara 99. Asliye Hukuk Mahkemesi"), "adli")
        self.assertEqual(daire.kurum_ailesi("uyap_emsal"), "adli")
        self.assertEqual(daire.kurum_ailesi("yerel", "Yargıtay"), "adli")              # yalnız uyap_emsal'de

    def test_uyap_emsal_yargitay_kaydi_bedestenle_tekillesir(self):
        b = bedesten_oge()
        s = oge(kimlik="emsal:y98", mahkeme="Yargıtay 98. Hukuk Dairesi", esas="2099/970", karar="2099/3821",
                tarih="2099-11-25T00:00:00", tur="uyap_emsal", kaynak=KAYNAK_EMSAL)
        r = ResmiKaynak(SahteKararIstemcisi([sonuc(b, s)])).karar_ara(
            dk.KararAtfi(metin="x", bas=0, son=1, mahkeme_turu="yargitay", daire="98. Hukuk Dairesi",
                         esas="2099/970", karar="2099/3821", tarih="25.11.2099"))
        self.assertEqual(len(r["adaylar"]), 1)
        self.assertEqual([e["kaynak"] for e in r["adaylar"][0]["ayrica"]], [KAYNAK_EMSAL])
        k = dogrula(ATIF, ResmiKaynak(SahteKararIstemcisi([sonuc(b, s)])), oku=False)[0]
        self.assertEqual(k.sonuc, ESLESTI, k.neden)

    def test_uyap_emsal_danistay_kaydi_bedestenle_tekillesir(self):
        b = oge(kimlik="d98", mahkeme="4. Daire", esas="2099/50", karar="2099/60", tarih="03.04.2099", tur="danistay")
        s = oge(kimlik="emsal:d98", mahkeme="Danıştay 4. Dairesi", esas="2099/50", karar="2099/60",
                tarih="2099-04-03", tur="uyap_emsal", kaynak=KAYNAK_EMSAL)
        self.assertEqual(daire.kunye_anahtari("danistay", "4. Daire", "2099/50", "2099/60", "03.04.2099"),
                         daire.kunye_anahtari("uyap_emsal", "Danıştay 4. Dairesi", "2099/50", "2099/60", "2099-04-03"))
        r = ResmiKaynak(SahteKararIstemcisi([sonuc(b, s)])).karar_ara(
            dk.KararAtfi(metin="x", bas=0, son=1, mahkeme_turu="danistay", daire="4. D.", esas="2099/50",
                         karar="2099/60", tarih="03.04.2099"))
        self.assertEqual(len(r["adaylar"]), 1)

    def test_bos_daire_anahtar_kurulmaz(self):
        for d in (None, "", "Yargıtay", "T.C. Mahkemesi", "  "):
            with self.subTest(d=d):
                self.assertIsNone(daire.kunye_anahtari("yerel", d, "2099/1", "2099/2", "01.02.2099"))
        from hukukkit.dogrula.kaynak import tekillestir
        a = {"kimlik": "y1", "mahkeme_turu": "yerel", "daire": None, "esas": "2099/1", "karar": "2099/2",
             "tarih": "01.02.2099", "kaynak": "A", "link": "https://x.invalid/1"}
        b = dict(a, kimlik="y2", kaynak="B", link="https://x.invalid/2")
        self.assertEqual(len(tekillestir([a, b])), 2)

    def test_sira_sayi_sozcukleri(self):
        esit = [("Onuncu Daire", "10. Daire"), ("Danıştay Onuncu Dairesi", "Danıştay 10. Daire"),
                ("Yargıtay Birinci Hukuk Dairesi", "1. HD"), ("On Birinci Hukuk Dairesi", "11. HD"),
                ("Onbirinci Hukuk Dairesi", "11. HD"), ("Yirmi Beşinci Ceza Dairesi", "25. CD"),
                ("Yirminci Hukuk Dairesi", "20. Hukuk Dairesi"), ("ÜÇÜNCÜ HUKUK DAİRESİ", "3. HD"),
                ("On Üçüncü Hukuk Dairesi", "13. HD"),
                ("BGK", "Büyük Genel Kurulu"), ("Anayasa Mahkemesi BGK", "Büyük Genel Kurul"),
                ("İDDK", "İdari Dava Daireleri Kurulu")]
        for a, b in esit:
            with self.subTest(a=a, b=b):
                self.assertEqual(daire.daire_norm(a), daire.daire_norm(b))
        farkli = [("3. HD", "13. HD"), ("Üçüncü Hukuk Dairesi", "On Üçüncü Hukuk Dairesi"), ("1. HD", "11. HD"),
                  ("Birinci Hukuk Dairesi", "On Birinci Hukuk Dairesi"), ("HGK", "CGK"), ("HGK", "3. HD"),
                  ("İstanbul BAM 3. HD", "Ankara BAM 3. HD"), ("3. HD", "3. CD"),
                  ("Onuncu Hukuk Dairesi", "Onuncu Ceza Dairesi"), ("İDDK", "Dava Daireleri Kurulu"),
                  ("BGK", "Genel Kurul"), ("İDDK", "VDDK")]
        for a, b in farkli:
            with self.subTest(a=a, b=b):
                self.assertNotEqual(daire.daire_norm(a), daire.daire_norm(b))
        self.assertIn("birinci", daire.daire_norm("Birinci Başkanlık"))


if __name__ == "__main__":
    unittest.main()
