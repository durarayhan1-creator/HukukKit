"""Kademe 1 genel kurul tek sorgusu, kademe içi tarih sırası, en yeni bloğu metin önceliği ve 429
sonrası istek aralığı. Ağsız; sahte taşıyıcı, sahte site ve sahte saat. Künyeler uydurmadır (2099)."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import dataclasses
import datetime
import json
import unittest
from unittest import mock

from test_ag import TAMAM, Saat, Tasiyici
from test_karar_alaka import ILGILI, ILGISIZ, KAYNAK_AYM, SahteAym, SahteSite, Taban, Yonlendirici, so
from test_karar_istemci import arama_yaniti, oge

from hukukkit import ag
from hukukkit.karar.arama import EN_YENI_K, GENEL_KURUL_BIRIMI, GK_BULUNAMADI, GK_KAYNAK_HATASI
from hukukkit.karar.siralama import ALAKALI, DOGRULANMADI, KISMEN, sirala

# Uydurma künyeler 2099 yılındadır: gelecek tarih denetiminin dayanağı testte 2100'e çekilir.
_BUGUN = mock.patch("hukukkit.karar.kart.bugun", return_value=datetime.date(2100, 1, 1))
_GK_ADLARI = {b for _, b in GENEL_KURUL_BIRIMI.values()}


def setUpModule():
    _BUGUN.start()


def tearDownModule():
    _BUGUN.stop()


class GKYonlendirici(Yonlendirici):
    """Genel kurul `birimAdi`'lı searchDocuments isteğine `gk` listesini (ya da `gk_hata` durum kodunu) döner; daire
    süzgecinin `birimAdi`'sı ana istek sayılır."""

    def __init__(self, gk=(), gk_hata=None, ana_hata=None, **ek):
        super().__init__(**ek)
        self.gk, self.gk_hata, self.ana_hata = list(gk), gk_hata, ana_hata

    def __call__(self, url, govde, basliklar, zaman_asimi):
        d = json.loads(govde.decode("utf-8"))["data"]
        if url.endswith("/searchDocuments"):
            if d.get("birimAdi") in _GK_ADLARI:
                self.cagrilar.append((url, d))
                if self.gk_hata:
                    return self.gk_hata, {}, b""
                return arama_yaniti(*self.gk)
            if self.ana_hata:
                self.cagrilar.append((url, d))
                return self.ana_hata, {}, b""
        return super().__call__(url, govde, basliklar, zaman_asimi)

    def gk_cagrilari(self):
        return [d for _, d in self.cagrilar if d.get("birimAdi") in _GK_ADLARI]


def daire_ogesi(kimlik, tarih, tur="YARGITAYKARARI", daire="3. Hukuk Dairesi", n=1):
    return oge(kimlik, tarih=tarih, tur=tur, daire=daire, esasNoSira=n, kararNoSira=n + 1)


# ------------------------------------------------------------------ kademe 1 genel kurul sorgusu
class GenelKurulSorgusu(Taban):
    KOLLAR = (("hukuk", "YARGITAYKARARI", "yargitay", "3. Hukuk Dairesi"),
              ("ceza", "YARGITAYKARARI", "yargitay", "3. Ceza Dairesi"),
              ("idare", "DANISTAYKARAR", "danistay", "6. Daire"),
              ("vergi", "DANISTAYKARAR", "danistay", "4. Daire"))

    def test_kol_birim_eslemesi_sabit(self):
        self.assertEqual(GENEL_KURUL_BIRIMI, {
            "hukuk": ("yargitay", "Hukuk Genel Kurulu"), "ceza": ("yargitay", "Ceza Genel Kurulu"),
            "idare": ("danistay", "İdare Dava Daireleri Kurulu"), "vergi": ("danistay", "Vergi Dava Daireleri Kurulu")})
        self.assertNotIn("İdari", json.dumps(GENEL_KURUL_BIRIMI, ensure_ascii=False))     # canlıda 0 sonuç veren yazım

    def test_dort_kol_tek_istek_birimadi_ve_tirnakli_ifade(self):
        for kol, tur_kodu, mahkeme, daire in self.KOLLAR:
            with self.subTest(kol=kol):
                import shutil
                shutil.rmtree(self.kok, ignore_errors=True)
                birim = GENEL_KURUL_BIRIMI[kol][1]
                bt = GKYonlendirici(gk=[daire_ogesi("g1", "01.03.2099", tur_kodu, birim, n=7)],
                                    liste=[daire_ogesi("k1", "01.01.2099", tur_kodu, daire)],
                                    metinler={"k1": ILGILI, "g1": ILGILI})
                s = self.kur(bedesten=bt).ara("kira tespit", kol=kol, mahkeme=[mahkeme])
                gk = bt.gk_cagrilari()
                self.assertEqual(len(gk), 1)                                   # tek istek, yeniden deneme yok
                self.assertEqual((gk[0]["birimAdi"], gk[0]["phrase"], gk[0]["itemTypeList"], gk[0]["pageNumber"]),
                                 (birim, '+"kira tespit"', [tur_kodu], 1))
                self.assertNotIn("sortFields", gk[0])
                ozet = s.alaka["genel_kurul"]
                self.assertEqual((ozet["durum"], ozet["istek"], ozet["sonuc"], ozet["birim"], ozet["kol"],
                                  ozet["gonderilen_sorgu"]), ("bulundu", 1, 1, birim, kol, '+"kira tespit"'))
                g1 = next(o for o in s.ogeler if o.kimlik == "g1")
                self.assertEqual((g1.kademe_no, g1.alaka_sinifi, g1.kademe), (1, ALAKALI, "ifade"))
                self.assertFalse(any(GK_BULUNAMADI in u for u in s.uyarilar))

    def test_bos_sonucta_not_ve_kademe_1_bos(self):
        bt = GKYonlendirici(gk=[], liste=[daire_ogesi("k1", "01.01.2099")], metinler={"k1": ILGILI})
        s = self.kur(bedesten=bt).ara("kira tespit", kol="hukuk", mahkeme=["yargitay"])
        self.assertEqual(len(bt.gk_cagrilari()), 1)
        ozet = s.alaka["genel_kurul"]
        self.assertEqual((ozet["durum"], ozet["istek"], ozet["sonuc"]), ("sonuç yok", 1, 0))
        self.assertIn(GK_BULUNAMADI, ozet["not"])
        self.assertIn('genel kurul sorgusu (Hukuk Genel Kurulu, +"kira tespit"): genel kurul kararı bulunamadı',
                      s.uyarilar)
        self.assertFalse([o for o in s.ogeler if o.kademe_no == 1])        # genel kurul kararı var varsayılmaz

    def test_birim_disi_kunye_kademe_1e_konmaz(self):
        # Sunucu süzgeç dışı künye döndürürse alınmaz, `birim_disi` sayılır; hepsi dışarıdaysa "bulunamadı"
        bt = GKYonlendirici(gk=[daire_ogesi("x1", "01.03.2099", daire="3. Hukuk Dairesi", n=9)],
                            liste=[daire_ogesi("k1", "01.01.2099")], metinler={"k1": ILGILI, "x1": ILGILI})
        s = self.kur(bedesten=bt).ara("kira tespit", kol="hukuk", mahkeme=["yargitay"])
        ozet = s.alaka["genel_kurul"]
        self.assertEqual((ozet["sonuc"], ozet["birim_disi"], ozet["durum"]), (0, 1, "sonuç yok"))
        self.assertNotIn("x1", [o.kimlik for o in s.ogeler])

    def test_kaynak_hatasinda_atlandi_yeniden_deneme_yok(self):
        bt = GKYonlendirici(gk_hata=500, liste=[daire_ogesi("k1", "01.01.2099")], metinler={"k1": ILGILI})
        s = self.kur(bedesten=bt).ara("kira tespit", kol="hukuk", mahkeme=["yargitay"])
        self.assertEqual(len(bt.gk_cagrilari()), 1)                           # yinelenmedi, gevşetme yok
        ozet = s.alaka["genel_kurul"]
        self.assertEqual((ozet["durum"], ozet["istek"]), ("KAYNAK HATASI", 1))
        self.assertIn(GK_KAYNAK_HATASI, ozet["not"])
        self.assertTrue(any(GK_KAYNAK_HATASI in u for u in s.uyarilar))
        self.assertIn("k1", [o.kimlik for o in s.ogeler])                     # ana liste korunur

    def test_ana_bedesten_erisilemediyse_istek_atilmaz(self):
        site = SahteSite(sayfalar=[[so("yargitay-site:y1", "01.01.2099")]], metinler={"yargitay-site:y1": ILGILI})
        bt = GKYonlendirici(ana_hata=500)
        s = self.kur(bedesten=bt, site=site).ara("kira tespit", kol="hukuk", mahkeme=["yargitay", "yargitay_site"])
        self.assertEqual(bt.gk_cagrilari(), [])
        ozet = s.alaka["genel_kurul"]
        self.assertEqual((ozet["durum"], ozet["istek"]), ("KAYNAK HATASI", 0))
        self.assertIn(GK_KAYNAK_HATASI, ozet["not"])

    def test_uygulanmadi_durumlari(self):
        liste = [daire_ogesi("k1", "01.01.2099")]
        durumlar = (
            ("kol belirsiz", dict(sorgu="zzqx yyw", kol="otomatik", mahkeme=["yargitay"]), "kol belirsiz"),
            ("karşı görüş", dict(sorgu="kira tespit", kol="hukuk", mahkeme=["yargitay"], karsi_gorus=True),
             "karşı görüş"),
            ("AYM", dict(sorgu="kira tespit", kol="hukuk", mahkeme=["aym_bb"]), "Yargıtay/Danıştay kaynağı içermiyor"),
            ("istinaf", dict(sorgu="kira tespit", kol="hukuk", mahkeme=["istinaf"]),
             "Yargıtay/Danıştay kaynağı içermiyor"),
            ("daire", dict(sorgu="kira tespit", kol="hukuk", mahkeme=["yargitay"], daire="3. Hukuk Dairesi"),
             "süzgeci"),
            ("sayfa", dict(sorgu="kira tespit", kol="hukuk", mahkeme=["yargitay"], sayfa=2), "ilk sayfada"),
            ("işleç", dict(sorgu="kira AND tespit", kol="hukuk", mahkeme=["yargitay"]), "işleç kipi"),
        )
        for ad, arg, parca in durumlar:
            with self.subTest(ad=ad):
                import shutil
                shutil.rmtree(self.kok, ignore_errors=True)
                bt = GKYonlendirici(gk=[daire_ogesi("g1", "01.03.2099", daire="Hukuk Genel Kurulu", n=7)],
                                    liste=liste, metinler={"k1": ILGILI})
                aym = SahteAym(kaynak=KAYNAK_AYM, sayfalar=[[so("aym-bb:00000000-0000-4000-8000-000000000001", "01.01.2099", tur="aym_bb",
                                                               kaynak=KAYNAK_AYM)]])
                arg = dict(arg)
                s = self.kur(bedesten=bt, aym=aym).ara(arg.pop("sorgu"), **arg)
                self.assertEqual(bt.gk_cagrilari(), [])
                ozet = s.alaka["genel_kurul"]
                self.assertEqual((ozet["durum"], ozet["istek"]), ("UYGULANMADI", 0))
                self.assertIn(parca, ozet["not"])

    def test_kol_yoksa_ozet_ve_istek_yok(self):
        bt = GKYonlendirici(gk=[daire_ogesi("g1", "01.03.2099", daire="Hukuk Genel Kurulu", n=7)],
                            liste=[daire_ogesi("k1", "01.01.2099")], metinler={"k1": ILGILI})
        s = self.kur(bedesten=bt).ara("kira tespit", mahkeme=["yargitay"])
        self.assertEqual(bt.gk_cagrilari(), [])
        self.assertNotIn("genel_kurul", s.alaka)


# ------------------------------------------------------------------ kademe içi tarih sırası
def sentetik(kimlik, tarih, sira, sinif, daire="Uydurma 99. Hukuk Dairesi", kademe_no=2):
    o = so(kimlik, tarih, sira, daire=daire)
    return dataclasses.replace(o, alaka_sirasi=sira, alaka_sinifi=sinif, kademe_no=kademe_no)


class KademeIciTarih(unittest.TestCase):
    def test_alakali_yeniden_eskiye_esitte_sunucu_tarihsiz_sonda(self):
        ogeler = [sentetik("a", "01.01.2099", 1, ALAKALI), sentetik("tarihsiz", None, 2, ALAKALI),
                  sentetik("b2", "05.05.2099", 3, ALAKALI), sentetik("k", "09.09.2099", 4, KISMEN),
                  sentetik("b1", "05.05.2099", 5, ALAKALI), sentetik("d1", "12.12.2099", 6, DOGRULANMADI),
                  sentetik("c", "03.03.2099", 7, ALAKALI), sentetik("k0", "01.01.2099", 8, KISMEN),
                  sentetik("gk", "01.01.2099", 9, ALAKALI, daire="Hukuk Genel Kurulu", kademe_no=1)]
        sonuc = [o.kimlik for o in sirala(ogeler, "alaka_tarih")]
        # kademe 1 önce; kademe 2 ALAKALI: tarih yeniden eskiye, aynı tarihte (05.05) sunucu sırası (3 < 5), tarihsiz
        # katmanın sonunda; KISMEN ve DOĞRULANMADI sunucu sırasında (tarih anahtar değil)
        self.assertEqual(sonuc, ["gk", "b2", "b1", "c", "a", "tarihsiz", "k", "k0", "d1"])

    def test_kismen_ve_dogrulanmadi_tarihe_gore_dizilmez(self):
        ogeler = [sentetik("eski", "01.01.2099", 1, KISMEN), sentetik("yeni", "12.12.2099", 2, KISMEN)]
        self.assertEqual([o.kimlik for o in sirala(ogeler, "alaka_tarih")], ["eski", "yeni"])
        ogeler = [sentetik("eski", "01.01.2099", 1, DOGRULANMADI), sentetik("yeni", "12.12.2099", 2, DOGRULANMADI)]
        self.assertEqual([o.kimlik for o in sirala(ogeler, "alaka_tarih")], ["eski", "yeni"])

    def test_alaka_modu_tarih_anahtari_kullanmaz(self):
        ogeler = [sentetik("eski", "01.01.2099", 1, ALAKALI), sentetik("yeni", "12.12.2099", 2, ALAKALI)]
        self.assertEqual([o.kimlik for o in sirala(ogeler, "alaka")], ["eski", "yeni"])


# ------------------------------------------------------------------ en yeni bloğu metin önceliği
class EnYeniOnceligi(Taban):
    def test_birinci_evre_kuresel_tarih_sirasi_aym_haric(self):
        okunan = []
        bt = Yonlendirici(liste=[daire_ogesi("b1", "01.01.2099", n=1)],
                          yenilik=[daire_ogesi("bn1", "10.12.2099", n=11), daire_ogesi("bn2", "01.06.2099", n=13)],
                          metinler={"b1": ILGILI, "bn1": ILGILI, "bn2": ILGILI})
        bt.getirilen = okunan
        site = SahteSite(sayfalar=[[so("yargitay-site:s1", "02.01.2099", 1)]],
                         yenilik=[so("yargitay-site:sn1", "01.09.2099", 1)],
                         metinler={"yargitay-site:s1": ILGILI, "yargitay-site:sn1": ILGILI})
        site.getirilen = okunan
        aym = SahteAym(kaynak=KAYNAK_AYM, sayfalar=[[so("aym-bb:00000000-0000-4000-8000-000000000001", "31.12.2099", 1, tur="aym_bb", kaynak=KAYNAK_AYM)]],
                       metinler={"aym-bb:00000000-0000-4000-8000-000000000001": ILGILI})
        aym.getirilen = okunan
        s = self.kur(bedesten=bt, site=site, aym=aym).ara("kira tespit", mahkeme=["yargitay", "yargitay_site", "aym_bb"])
        # 1. evre: AYM dışı grupların en yeni adayları küresel tarih sırasıyla (Bedesten/Yargıtay KA karışık)
        self.assertEqual(okunan[:3], ["bn1", "yargitay-site:sn1", "bn2"])
        self.assertIn("aym-bb:00000000-0000-4000-8000-000000000001", okunan[3:])                                   # AYM yalnız 2. evrede
        # AYM adayı okuma önceliği almaz ama 2. evrede okunup ALAKALI çıkınca tarihine göre bloğa girer
        self.assertEqual(s.alaka["en_yeni"]["blok"], ["aym-bb:00000000-0000-4000-8000-000000000001", "bn1",
                                                      "yargitay-site:sn1", "bn2"])
        self.assertEqual(s.alaka["en_yeni"]["okunamayan"], [])

    def test_blokta_dogrulanmadi_yok_okunamayan_listede(self):
        bt = Yonlendirici(liste=[daire_ogesi("b1", "01.01.2099", n=1)],
                          yenilik=[daire_ogesi("n1", "10.12.2099", n=11), daire_ogesi("n2", "01.06.2099", n=13),
                                   daire_ogesi("n3", "01.05.2099", n=15)],
                          metinler={"b1": ILGILI, "n2": ILGILI, "n3": ILGISIZ})        # n1 metni yok
        s = self.kur(bedesten=bt).ara("kira tespit", mahkeme=["yargitay"])
        blok = s.alaka["en_yeni"]["blok"]
        self.assertEqual(blok, ["n2"])                                        # n1 okunamadı, n3 ALAKALI değil
        sinif = {o.kimlik: o.alaka_sinifi for o in s.ogeler}
        self.assertTrue(all(sinif[k] == ALAKALI for k in blok))
        self.assertEqual([x["kimlik"] for x in s.alaka["en_yeni"]["okunamayan"]], ["n1"])   # n3 okundu: okunamayan değil
        self.assertEqual(s.alaka["en_yeni"]["okunamayan"][0]["karar_tarihi"], "10.12.2099")
        self.assertIn("blok dışında kaldı", s.alaka["en_yeni"]["not"])
        self.assertNotIn("okunmadi", s.alaka["en_yeni"])                    # sayaç alanı yok

    def test_en_yeni_k_alakaliya_ulasinca_birinci_evre_durur(self):
        yeni = [daire_ogesi(f"n{i}", f"{28 - i:02d}.12.2099", n=100 + 2 * i) for i in range(EN_YENI_K + 2)]
        bt = Yonlendirici(liste=[daire_ogesi("b1", "01.01.2099", n=1)], yenilik=yeni,
                          metinler={"b1": ILGILI} | {o["documentId"]: ILGILI for o in yeni})
        s = self.kur(bedesten=bt).ara("kira tespit", mahkeme=["yargitay"])
        self.assertEqual(bt.getirilen, [f"n{i}" for i in range(EN_YENI_K)] + ["b1"])
        self.assertEqual(s.alaka["en_yeni"]["blok"], [f"n{i}" for i in range(EN_YENI_K)])
        self.assertEqual(s.alaka["en_yeni"]["okunamayan"], [])               # sınırdan eski okunmayanlar sayılmaz

    def test_okuma_sirasi_once_en_yeni_blogu(self):
        from hukukkit.karar.hizmet import okuma_sirasi
        from hukukkit.karar.tipler import AramaSonucu  # noqa: PLC0415
        ogeler = [so(f"x{i}", "01.01.2099", i + 1) for i in range(4)]
        sonuc = AramaSonucu(tuple(ogeler), None, 1, 10, "alaka_tarih", "2099-12-31T00:00:00Z", False,
                            alaka={"en_yeni": {"blok": ["x3", "x2"]}})
        self.assertEqual([o.kimlik for o in okuma_sirasi(ogeler, sonuc, {}, 3)], ["x3", "x2", "x0"])
        self.assertEqual([o.kimlik for o in okuma_sirasi(ogeler, sonuc, {"x3": object()}, 2)], ["x2", "x0"])
        self.assertEqual(okuma_sirasi(ogeler, sonuc, {}, 0), [])


# ------------------------------------------------------------------ 429 sonrası aralık
class Uyari429Araligi(Taban):
    def test_bedesten_429_uyarisi_8_sn_yazar(self):
        # uyarı geçerli aralığı (8 sn) yazmalı
        class Ilk429(Yonlendirici):
            def __init__(self, **ek):
                super().__init__(**ek)
                self.ilk = True

            def __call__(self, url, govde, basliklar, zaman_asimi):
                if self.ilk and url.endswith("/searchDocuments"):
                    self.ilk = False
                    return 429, {"Retry-After": "5"}, b""
                return super().__call__(url, govde, basliklar, zaman_asimi)
        bt = Ilk429(liste=[daire_ogesi("k1", "01.01.2099")], metinler={"k1": ILGILI})
        s = self.kur(bedesten=bt).ara("kira tespit", mahkeme=["yargitay"])
        u = [x for x in s.uyarilar if "HTTP 429" in x]
        self.assertEqual(len(u), 1)
        self.assertTrue(u[0].endswith("bu kaynakta istek aralığı 30 dk boyunca 8 sn"), u[0])


# ------------------------------------------------------------------ 429 sonrası aralık
class Aralik429(unittest.TestCase):
    def setUp(self):
        self.saat = Saat()

    def kur(self, ad, *yanitlar, **ek):
        t = Tasiyici(*yanitlar)
        return ag.Erisim(ad, None, tasiyici=t, saat=self.saat.simdi, uyu=self.saat.uyu, **ek), t

    def test_sabitler(self):
        self.assertEqual(ag.YAVAS_ARALIGI, {"karar": 8.0, "emsal": 8.0})
        self.assertEqual(ag.KAYNAK_ARALIGI, {"karar": 4.0, "emsal": 4.0})
        self.assertEqual((ag.YAVAS_BEKLEME, ag.YAVAS_SURE), (2.0, 1800))

    def test_bedesten_8_sn_1800_sn_boyunca_sonra_4(self):
        for ad in ("karar", "emsal"):
            with self.subTest(ad=ad):
                self.saat = Saat()
                e, _ = self.kur(ad, (429, {"Retry-After": "5"}, b""), TAMAM, TAMAM, TAMAM)
                self.assertEqual(e.etkin_bekleme(), 4.0)
                e.istek("GET", "https://ornek.test/a")
                self.assertEqual(e.etkin_bekleme(), 8.0)
                self.saat.uykular.clear()
                e.istek("GET", "https://ornek.test/b")
                self.assertEqual(self.saat.uykular, [8.0])
                self.saat.t = e._son_429 + ag.YAVAS_SURE - 1            # son 429'dan 1799 sn sonra: hâlâ 8
                self.assertEqual(e.etkin_bekleme(), 8.0)
                self.saat.t += 2                                         # 1800 sn doldu: tabana (4) dönüş
                self.assertEqual(e.etkin_bekleme(), 4.0)

    def test_oteki_kaynak_1_den_2_ye(self):
        e, _ = self.kur("mevzuat", (429, {"Retry-After": "5"}, b""), TAMAM)
        self.assertEqual(e.etkin_bekleme(), 1.0)
        e.istek("GET", "https://ornek.test/a")
        self.assertEqual(e.etkin_bekleme(), 2.0)

    def test_ayar_tabandan_buyukse_korunur(self):
        e, _ = self.kur("karar", (429, {"Retry-After": "5"}, b""), TAMAM, bekleme=10)
        self.assertEqual(e.etkin_bekleme(), 10.0)
        e.istek("GET", "https://ornek.test/a")
        self.assertEqual(e.etkin_bekleme(), 10.0)                          # max(taban, ayar, 8)

    def test_bekleme_sonradan_dusurulse_taban_altina_inmez(self):
        e, _ = self.kur("karar")
        e.bekleme = 0.5
        self.assertEqual(e.etkin_bekleme(), 4.0)
        self.assertEqual(e.taban_bekleme(), 4.0)
        self.assertEqual(e.yavas_bekleme(), 8.0)
        m, _ = self.kur("mevzuat")
        m.bekleme = 0.5
        self.assertEqual((m.etkin_bekleme(), m.yavas_bekleme()), (1.0, 2.0))


if __name__ == "__main__":
    unittest.main()
