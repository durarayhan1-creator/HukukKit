"""Lehe/aleyhe için somut girdiler (hüküm yok): karar sonucu ayıklama, karşı görüş sorgusu,
içtihat değişikliği izi; dogrula/atıf listesi bu alanları görmezden gelir. Ağsız; künye ve metinler uydurmadır."""
import _yol  # noqa: F401

import datetime
import json
import unittest
from collections import OrderedDict
from unittest import mock

from test_karar_alaka import SahteAym, SahteSite, Yonlendirici
from test_karar_istemci import arama_yaniti, oge
from test_kol import KolArama

from hukukkit.daire import AYM, DAIRE, GENEL_KURUL, ISTINAF
from hukukkit.karar.atif import atif_listesi
from hukukkit.karar.hizmet import ictihat_izi_ozeti, kartlar_uret, karsi_gorus_ara
from hukukkit.karar.kademe import AYM_BIREYSEL, SONUC_YOK, ictihat_izi, sonuc_ayikla, sonuc_coz
from hukukkit.karar.tipler import Durum, Kart, Kunye
from hukukkit.mcp.araclar import Araclar

_BUGUN = mock.patch("hukukkit.karar.kart.bugun", return_value=datetime.date(2100, 1, 1))


def setUpModule():
    _BUGUN.start()


def tearDownModule():
    _BUGUN.stop()


class SonucAyikla(unittest.TestCase):
    def test_hukum_bolumunden(self):
        # Ana sonuç: hüküm bölümünde METİNDE İLK GÖRÜLEN sonuç sözcüğü (sabit öncelik yok); öteki sözcükler ayrıntıda.
        tablo = [
            ("Gerekçe ... reddine dair görüş ...\nSONUÇ: Temyiz itirazlarının reddiyle hükmün ONANMASINA, oybirliğiyle.",
             ("ONAMA", "RET")),          # bağlı biçim "reddiyle" ana sonuç sayılmaz
            ("SONUÇ: Yukarıda açıklanan nedenlerle hükmün BOZULMASINA, oybirliğiyle karar verildi.", ("BOZMA", None)),
            ("HÜKÜM : Davanın KISMEN KABULÜNE, fazlaya ilişkin talebin REDDİNE", ("KISMEN KABUL", "RET")),
            ("HÜKÜM: Davanın KABULÜNE", ("KABUL", None)),
            ("KARAR : İlk derece kararının KALDIRILMASINA, davanın yeniden esastan REDDİNE", ("KALDIRMA", "RET")),
            ("Açıklanan nedenlerle; başvurunun açıkça dayanaktan yoksun olması nedeniyle KABUL EDİLEMEZ OLDUĞUNA",
             ("KABUL EDİLEMEZ", None)),
            ("SONUÇ: Mahkemece verilen kararın düzeltilerek ONANMASINA", ("DÜZELTİLEREK ONAMA", None)),
            ("KARAR\nAçıklanan sebeplerle;\ndosyanın Özel Daireye GÖNDERİLMESİNE,\nkarar verildi.", ("GÖNDERME", None)),
        ]
        for metin, beklenen in tablo:
            with self.subTest(beklenen=beklenen):
                self.assertEqual(sonuc_coz(metin), beklenen)
                self.assertEqual(sonuc_ayikla(metin), beklenen[0])

    def test_coklu_etiketten_ana_sonuc_ve_ayrinti(self):
        metin = ("SONUÇ: Hükmün BOZULMASINA, davanın KABULÜNE, karşı davanın REDDİNE, harcın İADESİNE, "
                 "bozma nedenine göre davanın kabulüne")                 # yinelenen sözcük ayrıntıda bir kez
        self.assertEqual(sonuc_coz(metin), ("BOZMA", "KABUL + RET + İADE"))
        self.assertEqual(sonuc_coz("HÜKÜM: harcın iadesine, hükmün bozulmasına"), ("İADE", "BOZMA"))   # ilk görülen

    def test_sonuc_ayikla_yakin_sonuclar_yutulmaz(self):
        self.assertEqual(sonuc_coz("SONUÇ: ihlal edilmediğine; ihlal edildiğine", aym=AYM_BIREYSEL),
                         ("İHLAL YOK", "İHLAL"))
        self.assertEqual(sonuc_coz("HÜKÜM: davanın kısmen kabulüne"), ("KISMEN KABUL", None))   # "kabul" çift sayılmaz

    def test_son_sonuc_basligi_kullanilir(self):
        metin = ("İlk derece mahkemesi SONUÇ: davanın KABULÜNE karar vermiştir. " + "gerekçe " * 200
                 + "\nSONUÇ: Hükmün BOZULMASINA")
        self.assertEqual(sonuc_coz(metin), ("BOZMA", None))

    def test_tahmin_yok(self):
        self.assertEqual(SONUC_YOK, "ana sonuç ayıklanamadı")
        self.assertEqual(sonuc_coz("Uydurma metin; sonuç sözcüğü yok."), (SONUC_YOK, None))
        self.assertTrue(sonuc_ayikla(None).startswith(SONUC_YOK))
        self.assertTrue(sonuc_ayikla("   ").startswith(SONUC_YOK))

    def test_aym_sozlugu(self):
        metin = ("VI. HÜKÜM\nAçıklanan gerekçelerle; A. Mülkiyet hakkının ihlal edildiğine ilişkin iddianın KABUL "
                 "EDİLEBİLİR OLDUĞUNA, B. Anayasa'nın 35. maddesinde güvence altına alınan mülkiyet hakkının İHLAL "
                 "EDİLDİĞİNE, C. Kararın bir örneğinin yeniden yargılama yapılmak üzere ilgili mahkemeye "
                 "GÖNDERİLMESİNE, D. Yargılama giderlerinin başvurucuya ÖDENMESİNE, tazminat talebinin REDDİNE")
        ana, ayrinti = sonuc_coz(metin, aym=AYM_BIREYSEL)
        self.assertEqual(ana, "İHLAL")
        self.assertEqual(ayrinti, "RET")
        etiketler = [ana] + ayrinti.split(" + ")
        for yargitay in ("BOZMA", "ONAMA", "KALDIRMA", "GÖNDERME", "KABUL", "İADE"):
            self.assertNotIn(yargitay, etiketler)
        self.assertEqual(sonuc_coz("HÜKÜM: başvurunun açıkça dayanaktan yoksun olması nedeniyle kabul edilemez "
                                   "olduğuna", aym=AYM_BIREYSEL), ("KABUL EDİLEMEZ", None))
        self.assertEqual(sonuc_coz("HÜKÜM: din ve vicdan özgürlüğünün ihlal edilmediğine", aym=AYM_BIREYSEL),
                         ("İHLAL YOK", None))
        self.assertEqual(sonuc_coz("HÜKÜM: kuralın Anayasa'ya aykırı olduğuna ve İPTALİNE, ikinci fıkraya ilişkin "
                                   "itirazın REDDİNE", aym=AYM_BIREYSEL), ("İPTAL", "RET"))
        self.assertEqual(sonuc_coz("HÜKÜM: dosyanın ilgili mahkemeye gönderilmesine", aym=AYM_BIREYSEL), (SONUC_YOK, None))


class KartSonucu(unittest.TestCase):
    """kartlar_uret: AYM kartında AYM sözlüğü; ayrıntı alanı; CLI 'ana sonuç:' satırı; MCP karar_sonucu_ayrinti."""

    def _kartlar(self):
        from hukukkit.karar.tipler import AramaOgesi, AramaSonucu, KararMetni

        class Istemci:
            metin_bellek = {
                "m1": KararMetni("m1", "HÜKÜM: mülkiyet hakkının İHLAL EDİLDİĞİNE, yeniden yargılama için "
                                       "mahkemeye GÖNDERİLMESİNE, tazminat talebinin REDDİNE", None, "2099-01-01", False),
                "y1": KararMetni("y1", "SONUÇ: hükmün BOZULMASINA, davanın KABULÜNE, harcın İADESİNE", None,
                                 "2099-01-01", False)}
            saat = staticmethod(lambda: datetime.datetime(2099, 1, 1, tzinfo=datetime.timezone.utc))

        ogeler = (AramaOgesi("y1", "yargitay", "99. Hukuk Dairesi", "2099/1", "2099/2", "01.01.2099", 1,
                             kademe_no=DAIRE, alaka_sinifi="ALAKALI"),
                  AramaOgesi("m1", "aym_bb", "Anayasa Mahkemesi", None, None, "02.01.2099", 2, basvuru_no="2099/3",
                             kademe_no=AYM, alaka_sinifi="ALAKALI"))
        sonuc = AramaSonucu(ogeler, None, 1, 10, "alaka", "2099-01-01T00:00:00Z", False)
        return {k.kimlik: k for k in kartlar_uret(Istemci(), sonuc, "mülkiyet")}

    def test_aym_ve_yargitay_karti(self):
        k = self._kartlar()
        self.assertTrue(k["m1"].karar_sonucu.startswith("İHLAL"))
        self.assertEqual(k["m1"].karar_sonucu_ayrinti, "RET")            # GÖNDERME (Yargıtay etiketi) yok
        self.assertNotIn("BOZMA", f"{k['m1'].karar_sonucu} {k['m1'].karar_sonucu_ayrinti}")
        self.assertTrue(k["y1"].karar_sonucu.startswith("BOZMA"))
        self.assertEqual(k["y1"].karar_sonucu_ayrinti, "KABUL + İADE")

    def test_cli_ve_mcp_gosterimi(self):
        from hukukkit.karar import komut
        from hukukkit.mcp.araclar import _kademe_alanlari
        y1 = self._kartlar()["y1"]
        satir = komut._kademe_satiri(y1)
        self.assertIn("ana sonuç: BOZMA", satir)
        self.assertIn("ayrıntı: KABUL + İADE", satir)
        self.assertIn("ana sonuç: BOZMA", "\n".join(komut.kisa_kart_satirlari(y1)))
        alan = _kademe_alanlari(y1)
        self.assertEqual(alan["karar_sonucu_ayrinti"], "KABUL + İADE")
        self.assertEqual(Kart.sozlukten(y1.sozluk()).karar_sonucu_ayrinti, "KABUL + İADE")


def kart(kimlik, daire, tarih, sonuc, kademe, sinif="ALAKALI", tur="yargitay"):
    return Kart(kunye=Kunye(daire, "2099/1", "2099/2", tarih, tur), durum=Durum.YALNIZ_KUNYE, durum_nedeni="-",
                alinma_zamani="2099-12-31T00:00:00Z", kimlik=kimlik, alaka_sinifi=sinif, kademe_no=kademe,
                karar_sonucu=sonuc)


class IctihatIzi(unittest.TestCase):
    def test_seri_ve_sonuc_degisimi(self):
        k = [kart("a", "99. Hukuk Dairesi", "01.01.2097", "ONAMA", DAIRE),
             kart("b", "Yargıtay 99. HD", "01.01.2098", "BOZMA", DAIRE),
             kart("c", "99. Hukuk Dairesi", "01.01.2099", "BOZMA", DAIRE),
             kart("d", "98. Hukuk Dairesi", "01.01.2099", "ONAMA", DAIRE)]       # tek karar: seri yok
        iz = ictihat_izi(k)
        self.assertEqual(len(iz["seriler"]), 1)
        s = iz["seriler"][0]
        self.assertEqual(s["karar_sayisi"], 3)
        self.assertEqual(s["seri"], "01.01.2097 Yargıtay 99. HD ONAMA → 01.01.2098 Yargıtay 99. HD BOZMA → "
                                    "01.01.2099 Yargıtay 99. HD BOZMA")
        self.assertEqual(len(s["uyarilar"]), 1)
        self.assertIn("aynı dairede sonuç değişimi: 01.01.2097 ONAMA → 01.01.2098 BOZMA", s["uyarilar"][0])
        self.assertIn("değerlendirmesi değildir", iz["not"])

    def test_ayni_gun_farkli_sonuc_uyari_vermez(self):
        k = [kart("a", "99. Hukuk Dairesi", "01.01.2098", "BOZMA", DAIRE),
             kart("b", "99. Hukuk Dairesi", "01.01.2098", "ONAMA", DAIRE)]
        s = ictihat_izi(k)["seriler"][0]
        self.assertEqual(s["uyarilar"], [])
        self.assertEqual(s["seri"], "01.01.2098 aynı gün (2 karar): Yargıtay 99. HD BOZMA | Yargıtay 99. HD ONAMA")

    def test_farkli_gun_farkli_ana_sonuc_uyari_verir(self):
        k = [kart("a", "99. Hukuk Dairesi", "01.01.2097", "ONAMA", DAIRE),
             kart("b", "99. Hukuk Dairesi", "02.01.2097", "BOZMA (künye metinde doğrulanamadı)", DAIRE)]
        s = ictihat_izi(k)["seriler"][0]
        self.assertEqual(len(s["uyarilar"]), 1)
        self.assertIn("01.01.2097 ONAMA → 02.01.2097 BOZMA (yalnız ana sonuç", s["uyarilar"][0])
        # aynı ana sonuç (ayrıntı farklı olsa da kartta yalnız ana sonuç karşılaştırılır): uyarı yok
        k2 = [kart("a", "99. Hukuk Dairesi", "01.01.2097", "BOZMA", DAIRE),
              kart("b", "99. Hukuk Dairesi", "01.01.2098", "BOZMA", DAIRE)]
        self.assertEqual(ictihat_izi(k2)["seriler"][0]["uyarilar"], [])

    def test_ayni_gun_sonrasi_farkli_gun(self):
        k = [kart("a", "99. Hukuk Dairesi", "01.01.2097", "ONAMA", DAIRE),
             kart("b", "99. Hukuk Dairesi", "01.01.2097", "ONAMA", DAIRE),
             kart("c", "99. Hukuk Dairesi", "01.01.2098", "ONAMA", DAIRE),
             kart("d", "99. Hukuk Dairesi", "01.01.2099", "BOZMA", DAIRE),
             kart("e", "99. Hukuk Dairesi", "01.01.2099", "ONAMA", DAIRE)]
        s = ictihat_izi(k)["seriler"][0]
        self.assertEqual(len(s["uyarilar"]), 1)          # 2097 aynı gün (ONAMA/ONAMA) → 2098 ONAMA: uyarı yok
        self.assertIn("01.01.2098 ONAMA → 01.01.2099 BOZMA / ONAMA", s["uyarilar"][0])

    def test_ust_kademede_daha_yeni(self):
        k = [kart("a", "99. Hukuk Dairesi", "01.01.2097", "ONAMA", DAIRE),
             kart("b", "99. Hukuk Dairesi", "01.01.2098", "ONAMA", DAIRE),
             kart("h", "Hukuk Genel Kurulu", "01.06.2099", "BOZMA", GENEL_KURUL)]
        s = ictihat_izi(k)["seriler"][0]
        self.assertEqual(len(s["uyarilar"]), 1)
        self.assertIn("üst kademede daha yeni karar: Hukuk Genel Kurulu 01.06.2099", s["uyarilar"][0])

    def test_ceza_dairesi_icin_hgk_uyari_uretmez(self):
        k = [kart("a", "99. Ceza Dairesi", "01.01.2097", "ONAMA", DAIRE),
             kart("b", "99. Ceza Dairesi", "01.01.2098", "ONAMA", DAIRE),
             kart("h", "Hukuk Genel Kurulu", "01.06.2099", "BOZMA", GENEL_KURUL)]
        s = ictihat_izi(k)["seriler"][0]
        self.assertEqual(s["uyarilar"], [])
        k.append(kart("c", "Ceza Genel Kurulu", "01.07.2099", "BOZMA", GENEL_KURUL))
        s = ictihat_izi(k)["seriler"][0]
        self.assertEqual(len(s["uyarilar"]), 1)
        self.assertIn("üst kademede daha yeni karar: Ceza Genel Kurulu 01.07.2099", s["uyarilar"][0])

    def test_bam_icin_yargitay_dairesi(self):
        k = [kart("a", "Ankara BAM 99. Hukuk Dairesi", "01.01.2097", "KALDIRMA", ISTINAF, tur="istinaf"),
             kart("b", "Ankara BAM 99. Hukuk Dairesi", "01.01.2098", "KALDIRMA", ISTINAF, tur="istinaf"),
             kart("y", "Yargıtay 98. Hukuk Dairesi", "01.06.2099", "BOZMA", DAIRE),
             kart("z", "Yargıtay 97. Ceza Dairesi", "01.07.2099", "BOZMA", DAIRE)]   # başka kol: sayılmaz
        s = next(x for x in ictihat_izi(k)["seriler"] if "BAM" in x["daire"])
        self.assertEqual(len(s["uyarilar"]), 1)
        self.assertIn("üst kademede daha yeni karar: Yargıtay 98. Hukuk Dairesi 01.06.2099", s["uyarilar"][0])

    def test_yargitay_dairesi_icin_daire_ust_kademe_degil(self):
        k = [kart("a", "99. Hukuk Dairesi", "01.01.2097", "ONAMA", DAIRE),
             kart("b", "99. Hukuk Dairesi", "01.01.2098", "ONAMA", DAIRE),
             kart("y", "98. Hukuk Dairesi", "01.06.2099", "BOZMA", DAIRE)]
        self.assertEqual(ictihat_izi(k)["seriler"][0]["uyarilar"], [])

    def test_idari_kol(self):
        k = [kart("a", "Danıştay 99. Daire", "01.01.2097", "RET", DAIRE, tur="danistay"),
             kart("b", "Danıştay 99. Daire", "01.01.2098", "RET", DAIRE, tur="danistay"),
             kart("h", "Hukuk Genel Kurulu", "01.06.2099", "BOZMA", GENEL_KURUL),            # adli: sayılmaz
             kart("i", "İdari Dava Daireleri Kurulu", "01.05.2099", "BOZMA", GENEL_KURUL, tur="danistay")]
        s = ictihat_izi(k)["seriler"][0]
        self.assertEqual(len(s["uyarilar"]), 1)
        self.assertIn("İdari Dava Daireleri Kurulu 01.05.2099", s["uyarilar"][0])

    def test_aym_ayri_uyari(self):
        k = [kart("a", "99. Hukuk Dairesi", "01.01.2097", "ONAMA", DAIRE),
             kart("b", "99. Hukuk Dairesi", "01.01.2098", "ONAMA", DAIRE),
             kart("m", "Anayasa Mahkemesi", "01.06.2099", "İHLAL", AYM, tur="aym_bb")]
        s = ictihat_izi(k)["seriler"][0]
        self.assertEqual(len(s["uyarilar"]), 1)
        self.assertTrue(s["uyarilar"][0].startswith("AYM'de daha yeni karar: Anayasa Mahkemesi 01.06.2099"))
        self.assertNotIn("üst kademe", s["uyarilar"][0])

    def test_ayni_tarihli_ust_kademe_kararlari(self):
        # Regresyon: eşit tarihli iki üst kademe kararı sıralanırken kartlar karşılaştırıldı.
        k = [kart("a", "99. Hukuk Dairesi", "01.01.2097", "ONAMA", DAIRE),
             kart("b", "99. Hukuk Dairesi", "01.01.2098", "ONAMA", DAIRE),
             kart("h", "Hukuk Genel Kurulu", "01.06.2099", "BOZMA", GENEL_KURUL),
             kart("i", "İBBGK", "01.06.2099", "KABUL", 1),
             kart("c", "99. Hukuk Dairesi", "01.01.2098", "BOZMA", DAIRE)]     # eşit tarihli daire kararları
        s = ictihat_izi(k)["seriler"][0]
        self.assertTrue(any("üst kademede daha yeni karar" in u for u in s["uyarilar"]))

    def test_dogrulanmayan_ve_sonucsuz(self):
        k = [kart("a", "99. Hukuk Dairesi", "01.01.2097", "ONAMA", DAIRE, sinif="ALAKA DOĞRULANMADI"),
             kart("b", "99. Hukuk Dairesi", "01.01.2098", SONUC_YOK, DAIRE),
             kart("c", "99. Hukuk Dairesi", "01.01.2099", "BOZMA", DAIRE)]
        s = ictihat_izi(k)["seriler"][0]
        self.assertEqual(s["karar_sayisi"], 2)
        self.assertEqual(s["uyarilar"], [])            # sonucu ayıklanamayan karar karşılaştırmaya girmez

    def test_ozet_sinirli(self):
        k = [kart(f"{i}{j}", f"{i}. Hukuk Dairesi", f"01.01.20{90 + j}", "ONAMA", DAIRE) for i in range(15)
             for j in range(2)]
        iz = ictihat_izi_ozeti(k)
        self.assertEqual((iz["seri_sayisi"], len(iz["seriler"])), (15, 10))


class KarsiYonlendirici(Yonlendirici):
    """Karşı görüş terimi ("reddine") içeren sorguya ayrı liste döner."""

    def __init__(self, karsi=(), **ek):
        super().__init__(**ek)
        self.karsi = list(karsi)

    def __call__(self, url, govde, basliklar, zaman_asimi):
        d = json.loads(govde.decode("utf-8"))["data"]
        if url.endswith("/searchDocuments") and "reddine" in d.get("phrase", ""):
            self.cagrilar.append((url, d))
            return arama_yaniti(*self.karsi)
        return super().__call__(url, govde, basliklar, zaman_asimi)


class KarsiGorus(KolArama):
    def kur_karsi(self):
        liste = [oge("h1", "05.02.2099", daire="99. Hukuk Dairesi")]
        karsi = [oge("h1", "05.02.2099", daire="99. Hukuk Dairesi"),
                 oge("k1", "06.02.2099", daire="98. Hukuk Dairesi", esasNo="2099/7", kararNo="2099/8"),
                 oge("c9", "07.02.2099", daire="97. Ceza Dairesi", esasNo="2099/9", kararNo="2099/10")]
        metinler = {"h1": "kira tespit davası. SONUÇ: hükmün ONANMASINA",
                    "k1": "kira tespit davası. HÜKÜM: davanın reddine; SONUÇ: hükmün BOZULMASINA"}
        i = self.kur(bedesten=KarsiYonlendirici(liste=liste, karsi=karsi, metinler=metinler),
                     emsal=SahteSite(), aym=SahteAym())
        return i

    def test_karsi_gorus_ayri_blok(self):
        i = self.kur_karsi()
        ana = i.ara("kira tespit davası", kol="hukuk", kaynak_sayfa_sayisi=1)
        sonuc, ozet = karsi_gorus_ara(i, ana, "kira tespit davası", "hukuk", kaynak_sayfa_sayisi=1)
        self.assertEqual(ozet["terimler"], ["davanın reddine", "bozulmasına"])
        self.assertTrue(all('"' in s for s in ozet["sorgular"]))
        kimlikler = [o.kimlik for o in sonuc.ogeler]
        self.assertEqual(kimlikler, ["k1"])                  # h1 ana listede; c9 kol dışı (ceza) elendi
        self.assertEqual(ozet["tekrar_notu"], "1 karar ana listede de var, tekrar edilmedi")
        self.assertNotIn("ana_listede_olan", ozet)
        self.assertEqual(ozet["siniflar"]["ALAKALI"], 1)         # yalnız blokta kalan kartlardan
        self.assertTrue(sonuc.ogeler[0].karsi_gorus)
        self.assertEqual(sonuc.ogeler[0].alaka_sinifi, "ALAKALI")   # alaka konu sorgusuyla ölçülür
        kartlar = kartlar_uret(i, ana, "kira tespit davası") + kartlar_uret(i, sonuc, "kira tespit davası")
        self.assertEqual(kartlar[0].karar_sonucu, "ONAMA (künye metinde doğrulanamadı)")   # sentetik metinde künye yok
        self.assertEqual(kartlar[-1].karar_sonucu, "BOZMA (künye metinde doğrulanamadı)")   # son SONUÇ başlığından sonrası
        self.assertTrue(kartlar[-1].karsi_gorus)

    def test_mcp_karsi_gorus_ve_iz(self):
        i = self.kur_karsi()
        a = Araclar.__new__(Araclar)
        a._sayac, a._kartlar = 0, OrderedDict()
        a._karar = lambda: i
        ana = a.karar_ara({"sorgu": "kira tespit davası", "kol": "hukuk", "kaynak_sayfa_sayisi": 1})
        self.assertIsNone(ana["arama"]["karsi_gorus"])
        self.assertEqual([b["karsi_gorus"] for b in ana["kademeler"]], [False])
        p = a.karar_ara({"sorgu": "kira tespit davası", "kol": "hukuk", "karsi_gorus": True,
                         "kaynak_sayfa_sayisi": 1})
        karsi = p["arama"]["karsi_gorus"]
        self.assertEqual(karsi["sonuc"], 1)
        self.assertEqual((karsi["ana_arama"]["kaynak"], karsi["ana_arama"]["aday"]), ("önbellek", 1))
        self.assertIn("ictihat_izi", p["arama"])
        bloklar = p["kademeler"]
        self.assertEqual([b["karsi_gorus"] for b in bloklar], [True])      # yalnız karşı görüş kartları
        self.assertEqual(len(p["kartlar"]), 1)
        self.assertTrue(p["kartlar"][-1]["karsi_gorus"])
        # kural denetimi: metin alındı ama künye metinle doğrulanmadı -> "okundu" yazılmaz
        self.assertTrue(p["kartlar"][-1]["okunan_metin"].startswith("metin alındı (künye metinde doğrulanamadı"))
        self.assertEqual(p["kartlar"][-1]["karar_sonucu"], "BOZMA (künye metinde doğrulanamadı)")   # son SONUÇ başlığından sonrası

    def test_cli_karsi_gorus_basligi(self):
        from hukukkit.karar import komut
        i = self.kur_karsi()
        kartlar = kartlar_uret(i, i.ara("kira tespit davası", kol="hukuk", kaynak_sayfa_sayisi=1), "kira")
        s, _ = karsi_gorus_ara(i, None, "kira tespit davası", "hukuk", kaynak_sayfa_sayisi=1)
        metin = komut.metin_sayfasi(["üst"], kartlar + kartlar_uret(i, s, "kira"), 1)
        self.assertEqual(metin.count("### KARŞI GÖRÜŞ"), 1)
        self.assertIn("KARŞI GÖRÜŞ", metin.split("### KARŞI GÖRÜŞ")[1])
        self.assertLess(metin.index("ONAMA"), metin.index("### KARŞI GÖRÜŞ"))

    def test_bos_sorgu(self):
        self.assertEqual(karsi_gorus_ara(None, None, "")[1]["durum"], "UYGULANMADI")


class DogrulaGormezdenGelir(unittest.TestCase):
    def test_atif_listesi_ayni(self):
        yalin = kart("a", "99. Hukuk Dairesi", "01.01.2099", None, None, sinif=None)
        dolu = kart("a", "99. Hukuk Dairesi", "01.01.2099", "BOZMA", DAIRE)
        import dataclasses
        dolu = dataclasses.replace(dolu, karsi_gorus=True, kademe="Kademe 3", daire_turu="Yargıtay hukuk dairesi")
        self.assertEqual(atif_listesi([yalin]).metin(), atif_listesi([dolu]).metin())

    def test_dogrula_kodu_alanlari_kullanmaz(self):
        from pathlib import Path
        kok = Path(__file__).resolve().parent.parent / "src" / "hukukkit" / "dogrula"
        for yol in kok.glob("*.py"):
            metin = yol.read_text(encoding="utf-8")
            for ad in ("karar_sonucu", "karsi_gorus", "ictihat_izi", "kademe_no"):
                self.assertNotIn(ad, metin, f"{yol.name}: {ad}")


if __name__ == "__main__":
    unittest.main()


class BagliBicim(unittest.TestCase):
    """"temyiz itirazlarının reddiyle hükmün onanmasına" kalıbında ana sonuç ONAMA."""

    def test_reddiyle_onama_ana_sonuc(self):
        from hukukkit.karar.kademe import sonuc_coz
        ana, ayrinti = sonuc_coz("Uydurma metin. HÜKÜM: Açıklanan nedenlerle temyiz itirazlarının reddiyle hükmün "
                                 "ONANMASINA, oybirliğiyle karar verildi.")
        self.assertEqual((ana, ayrinti), ("ONAMA", "RET"))

    def test_yalniz_bagli_bicim_varsa_ilk_gorulen(self):
        from hukukkit.karar.kademe import sonuc_coz
        self.assertEqual(sonuc_coz("Uydurma metin. HÜKÜM: istemin reddiyle karar verildi.")[0], "RET")

    def test_bagimsiz_ret_ana_sonuc(self):
        from hukukkit.karar.kademe import sonuc_coz
        self.assertEqual(sonuc_coz("Uydurma metin. HÜKÜM: Davanın reddine, karar verildi.")[0], "RET")
