"""Alaka-sıra yapısı (ifade -> VE dolgusu, en yeni bloğu): alaka denetimi, alaka sınıfları, en yeni ALAKALI tarih, 30.000
karakter çıktı sınırı. Ağsız: Bedesten için yönlendirmeli sahte taşıyıcı, öteki kaynaklar için sahte istemciler.
Bütün künyeler ve metinler uydurmadır (99. daire yoktur; 2099 yılı)."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import contextlib
import datetime
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_karar_istemci import SahteSaat, arama_yaniti, karar_yaniti, oge

from hukukkit.karar import komut
from hukukkit.karar.arama import KararIstemcisi
from hukukkit.karar.cikti import CIKTI_SINIRI, sayfalara_bol
from hukukkit.hatalar import AgHatasi
from hukukkit.karar.hatalar import ErisimSiniriHatasi
from hukukkit.karar.hizmet import kartlar_uret
from hukukkit.karar.istemci import BedestenIstemcisi
from hukukkit.karar.kart import kart_kunyeden
from hukukkit.karar.onbellek import Onbellek
from hukukkit.karar.siralama import (ALAKALI, DOGRULANMADI, KISMEN, alaka_olc, kademe_sinifi, kok, sirala,
                                     terim_eslesmesi)
from hukukkit.karar.tipler import (KAYNAK_AYM, KAYNAK_EMSAL, KAYNAK_YARGITAY_SITE, AramaOgesi, AramaSonucu, Durum,
                                   KararMetni)
from hukukkit.mcp.araclar import Araclar

_BUGUN = mock.patch("hukukkit.karar.kart.bugun", return_value=datetime.date(2100, 1, 1))
ILGILI = "Uydurma karar metni. Davacı kira tespit davası açmıştır; kira bedelinin tespiti istenmiştir. "
ILGISIZ = "Uydurma karar metni. Uyuşmazlık başka bir sözleşmeden doğan alacak istemine ilişkindir. "
YARIM = "Uydurma karar metni. Uyuşmazlık kira sözleşmesinden doğmuştur. "


def setUpModule():
    _BUGUN.start()


def tearDownModule():
    _BUGUN.stop()


def so(kimlik, tarih, sira=1, tur="yargitay_site", kaynak=KAYNAK_YARGITAY_SITE, no=None, daire="Uydurma 99. Hukuk Dairesi"):
    """Sentetik arama öğesi; esas numarası kimlikten türetilir (künye tekilleşmesine takılmasın)."""
    n = no if no is not None else abs(hash(kimlik)) % 100000 + 1
    return AramaOgesi(kimlik=kimlik, mahkeme_turu=tur, mahkeme=daire, esas_no=f"2099/{n}", karar_no=f"2099/{n + 1}",
                      karar_tarihi=tarih, sunucu_sirasi=sira, kaynak=kaynak)


class SahteSite:
    """Sahte site istemcisi (UYAP Emsal, Danıştay KA, Yargıtay KA arayüzü). Her arama/getir bir istek sayılır."""

    def __init__(self, kaynak=KAYNAK_YARGITAY_SITE, sayfalar=(), yenilik=(), metinler=None, hatalar=None,
                 yenilik_hatasi=None):
        self.kaynak = kaynak
        self.sayfalar, self.yenilik = [list(s) for s in sayfalar], list(yenilik)
        self.metinler, self.hatalar = dict(metinler or {}), dict(hatalar or {})
        self.yenilik_hatasi = yenilik_hatasi
        self.istek_sayisi = 0
        self.cagrilar, self.getirilen = [], []

    def _sonuc(self, ogeler, no, boy, siralama):
        return AramaSonucu(tuple(ogeler), None, no, boy, siralama, "2099-12-31T00:00:00Z", False, kaynak=self.kaynak)

    def arama(self, q, no=1, *, sayfa_boyu=50, siralama="alaka_tarih", tarih_bas=None, tarih_bit=None):
        self.istek_sayisi += 1
        self.cagrilar.append((q, no, siralama, sayfa_boyu))
        if siralama == "tarih":
            if self.yenilik_hatasi:
                raise self.yenilik_hatasi
            return self._sonuc(self.yenilik[:sayfa_boyu], no, sayfa_boyu, siralama)
        ogeler = self.sayfalar[no - 1] if no <= len(self.sayfalar) else []
        return self._sonuc(ogeler, no, sayfa_boyu, siralama)

    def getir(self, kimlik):
        self.istek_sayisi += 1
        self.getirilen.append(kimlik)
        if kimlik in self.hatalar:
            raise self.hatalar[kimlik]
        metin = self.metinler.get(kimlik)
        return KararMetni(kimlik, metin, "text/html", "2099-12-31T00:00:00Z", False,
                          "" if metin else "karar metni boş", kaynak=self.kaynak)

    def kunye(self, kimlik):
        return None


class SahteAym(SahteSite):
    def arama(self, q, tur="aym_bb", no=1, *, sayfa_boyu=50, siralama="alaka_tarih", tarih_bas=None, tarih_bit=None):
        return super().arama(q, no, sayfa_boyu=sayfa_boyu, siralama=siralama)


class Yonlendirici:
    """Bedesten sahte taşıyıcısı: KARAR_TARIHI sıralı istek -> yenilik listesi; öteki arama -> alaka listesi.
    `bos_ve`: "+" içeren (VE) sorgu boş döner (VEYA kademesine düşmeyi sınamak için)."""

    def __init__(self, liste=(), yenilik=(), bos_ve=False, bos_ifade=False, metinler=None, metin_engeli=False):
        self.liste, self.yenilik, self.bos_ve, self.bos_ifade = list(liste), list(yenilik), bos_ve, bos_ifade
        self.metinler = dict(metinler or {})     # documentId -> metin (yoksa içerik boş döner: "metin okunamadı")
        self.metin_engeli = metin_engeli         # True: metin ucu 403 döner
        self.cagrilar, self.getirilen = [], []

    def __call__(self, url, govde, basliklar, zaman_asimi):
        d = json.loads(govde.decode("utf-8"))["data"]
        if url.endswith("/getDocumentContent"):
            self.getirilen.append(d["documentId"])
            if self.metin_engeli:
                return 403, {}, b"Forbidden"
            metin = self.metinler.get(d["documentId"])
            return karar_yaniti(f"<p>{metin}</p>") if metin else karar_yaniti("")
        self.cagrilar.append((url, d))
        if not url.endswith("/searchDocuments"):
            raise AssertionError(f"beklenmeyen uç: {url}")
        if self.bos_ve and "+" in d.get("phrase", ""):
            return arama_yaniti()
        if self.bos_ifade and '"' in d.get("phrase", ""):
            return arama_yaniti()
        return arama_yaniti(*(self.yenilik if d.get("sortFields") else self.liste))


class Taban(unittest.TestCase):
    def setUp(self):
        g = tempfile.TemporaryDirectory()
        self.addCleanup(g.cleanup)
        self.kok = Path(g.name) / "o"
        self.saat = SahteSaat()
        p = mock.patch.dict(os.environ, {"HUKUKKIT_PENCERE_SAYISI": "1"})
        p.start()
        self.addCleanup(p.stop)

    def kur(self, bedesten=None, site=None, emsal=None, aym=None):
        self.bt = bedesten or Yonlendirici()
        b = BedestenIstemcisi(Onbellek(self.kok, saat=self.saat.simdi), tasiyici=self.bt, saat=self.saat.simdi,
                              uyu=self.saat.uyu)
        self.site = site or SahteSite()
        self.emsal = emsal or SahteSite(kaynak=KAYNAK_EMSAL)
        self.aym = aym or SahteAym(kaynak=KAYNAK_AYM)
        return KararIstemcisi(b, self.aym, saat=self.saat.simdi, emsal=self.emsal, yargitay_site=self.site)


def kartlar_tarih_sinif(kartlar):
    return [(k.kimlik, k.kunye.karar_tarihi, k.alaka_sinifi) for k in kartlar]


# ------------------------------------------------------------------ ölçüm
class Olcum(unittest.TestCase):
    def test_ifade_sozcuk_kismen_yok(self):
        # ölçüt: sözcükler sırayla, kök + ek, ara ≤ 4 sözcük
        m = alaka_olc("kira tespit davası", "Kira tespiti davası açıldı. KİRA TESPİT DAVASININ reddi; kira.")
        self.assertEqual((m.sinif, m.gecis), (ALAKALI, 2))
        self.assertTrue(m.not_.startswith("ifade doğrulandı"))
        self.assertEqual(m.sayilar["kira tespit davası"], 2)
        self.assertEqual(alaka_olc("kira tespit davası", "Davada kira bedelinin tespiti; dava reddedildi.").sinif,
                         ALAKALI)                                       # ara 1 ve 0 sözcük
        m = alaka_olc("kira tespit davası", YARIM)
        self.assertEqual((m.sinif, m.gecis), (DOGRULANMADI, 0))
        m = alaka_olc("kira tespit davası", ILGISIZ)
        self.assertEqual((m.sinif, m.gecis), (DOGRULANMADI, 0))
        m = alaka_olc("kira tespit davası", None)
        self.assertEqual((m.sinif, m.gecis, m.not_), (DOGRULANMADI, None, "metin okunamadı"))

    def test_tirnakli_ifade_ve_ek_sozcuk(self):
        self.assertEqual(alaka_olc('"imar planı" iptal', "imar planının iptali").sinif, ALAKALI)
        m = alaka_olc('"imar planı" iptal', "imar planı değişikliği")      # ifade var, zorunlu sözcük yok
        self.assertEqual(m.sinif, KISMEN)
        # kullanıcı tırnak koyduysa ifade metinde geçmeli; sözcüklerin ayrı geçmesi en çok KISMEN.
        self.assertEqual(alaka_olc('"imar planı" iptal', "plan imar iptal").sinif, KISMEN)

    def test_kok_ve_sinirlar(self):
        self.assertEqual((kok("davası"), kok("planı"), kok("kira"), kok("2099")), ("dava", "plan", "kira", "2099"))
        # kökten sonra ek serbest; "kiracı" da sayılır (türetme eki ayrılmaz).
        self.assertEqual(alaka_olc("kira", "kiracı ve kiraya veren").gecis, 2)
        self.assertEqual(alaka_olc("kira", "bakiraz").gecis, 0)          # sözcük başı sınırı

    def test_terim_eslesmesi_gecis(self):
        self.assertEqual(terim_eslesmesi("tazminat faiz", "tazminat faiz faiz"), (2, 2))
        self.assertEqual(terim_eslesmesi("tazminat faiz", "tazminat faiz faiz", gecis=True), (2, 2, 3))
        self.assertEqual(terim_eslesmesi("tazminat faiz", None, gecis=True), (0, 2, 0))

    def test_kademe_sinifi(self):
        self.assertEqual(kademe_sinifi("ifade")[0], ALAKALI)
        self.assertEqual(kademe_sinifi("VE"), (ALAKALI, "sözcükler doğrulandı — sunucu (VE kademesi)"))
        self.assertEqual(kademe_sinifi("VEYA")[0], KISMEN)
        self.assertEqual(kademe_sinifi(None)[0], DOGRULANMADI)

    def test_sirala_sinif_ici_tarih(self):
        # ALAKALI içinde tarih yeniden eskiye (tarihsiz sonda); KISMEN/DOĞRULANMADI sunucu sırası
        ogeler = [dataclass_sinif(so("a", "01.03.2099"), ALAKALI), dataclass_sinif(so("b", "01.09.2099"), KISMEN),
                  dataclass_sinif(so("c", "01.05.2099"), ALAKALI), dataclass_sinif(so("d", "01.12.2099"), DOGRULANMADI),
                  dataclass_sinif(so("e", None), ALAKALI)]
        sonuc = sirala(ogeler, "alaka_tarih")
        self.assertEqual([o.kimlik for o in sonuc], ["c", "a", "e", "b", "d"])
        self.assertTrue(sonuc[0].neden.startswith("alaka: ALAKALI"))
        self.assertEqual([o.kimlik for o in sirala(ogeler, "tarih")][:2], ["d", "b"])     # tarih modu: sınıfsız

def dataclass_sinif(o, sinif):
    import dataclasses
    return dataclasses.replace(o, alaka_sinifi=sinif, alaka_notu="sentetik")


# ------------------------------------------------------------------ Bedesten
class Bedesten(Taban):
    def test_ifade_ve_dolgusu_ve_en_yeni_blogu(self):
        ki = self.kur(bedesten=Yonlendirici(liste=[oge("k1", tarih="01.01.2099")],
                                            yenilik=[oge("k9", tarih="01.11.2099", esasNoSira=9, kararNoSira=10),
                                                     oge("k1", tarih="01.01.2099")],
                                            metinler={"k1": ILGILI, "k9": ILGILI}))
        s = ki.ara("kira tespit", mahkeme=["yargitay"])
        # ifade (1 sonuç < 10) -> VE dolgusu -> en yeni (ifade + KARAR_TARIHI desc)
        self.assertEqual([(c[1].get("phrase"), c[1].get("sortFields"), c[1]["pageSize"]) for c in self.bt.cagrilar],
                         [('+"kira tespit"', None, 10), ("+kira +tespit", None, 10),
                          ('+"kira tespit"', ["KARAR_TARIHI"], 10)])
        self.assertEqual(self.bt.cagrilar[2][1]["sortDirection"], "desc")
        self.assertEqual(self.bt.getirilen, ["k9", "k1"])          # 1. evre: en yeni adayları yeniden eskiye
        self.assertEqual(s.alaka["en_yeni"]["blok"], ["k9", "k1"])
        self.assertEqual(s.alaka["en_yeni"]["yalniz_blok"], ["k9"])
        k9 = next(o for o in s.ogeler if o.kimlik == "k9")
        self.assertIsNone(k9.alaka_sirasi)                         # ana sıraya girmez
        kartlar = kartlar_uret(ki, s, "kira tespit")
        self.assertEqual(kartlar[0].kimlik, "k1")
        self.assertIn("ifade doğrulandı", kartlar[0].alaka_notu)
        self.assertNotIn("sunucu", kartlar[0].alaka_notu)          # sınıf metinden gelir
        self.assertEqual(s.listeler[0]["en_yeni"]["durum"], "bulundu")
        self.assertEqual(s.alaka["en_yeni_alakali_tarih"], "01.11.2099")
        self.assertEqual(s.istek_sayisi, 5)                          # 3 arama + 2 metin
        d = s.alaka["metin_denetimi"][0]
        self.assertEqual((d["tur"], d["ad"], d["en_cok"]), ("bedesten:yargitay", "Bedesten (Yargıtay)", 10))

    def test_ifade_bos_ise_ve_eklenir(self):
        ki = self.kur(bedesten=Yonlendirici(liste=[oge("k1", tarih="01.01.2099")],
                                            yenilik=[oge("k9", tarih="01.11.2099", esasNoSira=9, kararNoSira=10)],
                                            bos_ifade=True, metinler={"k1": ILGILI, "k9": ILGILI}))
        s = ki.ara("kira tespit", mahkeme=["yargitay"])
        self.assertEqual([c[1].get("phrase") for c in self.bt.cagrilar], ['+"kira tespit"', "+kira +tespit", '+"kira tespit"'])
        kartlar = kartlar_uret(ki, s, "kira tespit")
        self.assertEqual(kartlar[0].alaka_sinifi, ALAKALI)
        self.assertEqual({o.kademe for o in s.ogeler}, {"VE"})
        self.assertEqual(s.listeler[0]["ek_kademe"], "VE")
        self.assertEqual(s.listeler[0]["en_yeni"]["durum"], "sonuç yok")    # en yeni yalnız tırnaklı ifadeyle

    def test_tek_sozcukte_ortuk_ifade_yok(self):
        ki = self.kur(bedesten=Yonlendirici(liste=[oge("k1", tarih="01.01.2099")], yenilik=[oge("k1", tarih="01.01.2099")]))
        ki.ara("kira", mahkeme=["yargitay"])
        self.assertEqual(len(self.bt.cagrilar), 2)
        self.assertNotIn('"', self.bt.cagrilar[1][1].get("phrase"))


    def test_yenilik_kapali_ve_numara_suzgecinde_ek_istek_yok(self):
        ki = self.kur(bedesten=Yonlendirici(liste=[oge("k1")]))
        ki.ara("kira", mahkeme=["yargitay"], yenilik=False)
        ki.ara("kira", mahkeme=["yargitay"], esas="2099/1")
        ki.ara("kira", mahkeme=["yargitay"], siralama="alaka")
        self.assertFalse(any(d.get("sortFields") for _, d in self.bt.cagrilar))


    # --- Bedesten metin denetimi (sunucu eşleşmesi tek başına ALAKALI değildir)
    def test_regresyon_ceza_dairesi_kira_tespit_davasi_alakali_sayilmaz(self):
        """Sözcükleri ayrı ayrı içeren ceza dairesi kararı sunucunun VE kademesinde döner; metin denetimiyle düşer."""
        # Sunucu sözcükleri kök/çekim genişletmesiyle eşleştirebilir; metinde "kira" yalın ya da çekimli geçmez.
        # Ölçüt kökten sonra eki serbest bıraktığı için ("kira" -> "kiraladığı") sözcükler arası 4 sözcükten uzak tutuldu.
        ceza = ("Uydurma ceza dairesi kararı. Sanığın kiraladığı işyerinde gece saatlerinde kolluk görevlilerince "
                "yapılan aramada olay yeri tespit tutanağı düzenlenmiş, sanık hakkında iddianame düzenlenerek kamu "
                "davası açılmıştır. Hırsızlık suçundan kurulan hüküm onanmıştır.")
        liste = [oge("c1", tarih="01.12.2099", daire="Uydurma 99. Ceza Dairesi", esasNoSira=1, kararNoSira=2),
                 oge("h1", tarih="01.01.2099", daire="Uydurma 99. Hukuk Dairesi", esasNoSira=3, kararNoSira=4)]
        ki = self.kur(bedesten=Yonlendirici(liste=liste, yenilik=liste, bos_ifade=True,
                                            metinler={"c1": ceza, "h1": ILGILI}))
        s = ki.ara("kira tespit davası", mahkeme=["yargitay"])
        c1 = next(o for o in s.ogeler if o.kimlik == "c1")
        h1 = next(o for o in s.ogeler if o.kimlik == "h1")
        self.assertEqual(c1.kademe, "VE")
        self.assertNotEqual(c1.alaka_sinifi, ALAKALI)
        self.assertEqual(c1.alaka_sinifi, DOGRULANMADI)  # ölçütle geçiş yok (sözcükler dağınık)
        self.assertEqual(h1.alaka_sinifi, ALAKALI)
        self.assertEqual(s.alaka["en_yeni_alakali_tarih"], "01.01.2099")   # ceza dairesinin 01.12.2099'u girmez
        kartlar = kartlar_uret(ki, s, "kira tespit davası")
        self.assertEqual([k.kimlik for k in kartlar], ["h1", "c1"])
        self.assertEqual((s.alaka["okunan_metin"], s.alaka["okunan_alakali"]), (2, 1))

    def test_okunmayan_bedesten_adayi_dogrulanmadi_ve_en_yeniye_girmez(self):
        liste = [oge(f"a{i}", tarih=f"{i + 1:02d}.01.2099", esasNoSira=i + 1, kararNoSira=100 + i) for i in range(6)]
        yeni = [oge("n1", tarih="20.12.2099", esasNoSira=50, kararNoSira=51),
                oge("n2", tarih="19.12.2099", esasNoSira=52, kararNoSira=53)]
        metinler = {o["documentId"]: ILGILI for o in liste + yeni}
        ki = self.kur(bedesten=Yonlendirici(liste=liste, yenilik=yeni, metinler=metinler))
        s = ki.ara("kira tespit davası", mahkeme=["yargitay"], alaka_metin_sayisi=4)
        # 1. evre en yeni adayları (yeniden eskiye), 2. evre kalan kotayla ana liste sunucu sırası
        sirali = [o.kimlik for o in sorted(s.ogeler, key=lambda o: (o.alaka_sirasi is None, o.alaka_sirasi or 0))]
        self.assertEqual(self.bt.getirilen[:2], ["n1", "n2"])
        self.assertEqual(self.bt.getirilen[2:], sirali[:2])
        self.assertTrue({"n1", "n2"} <= set(self.bt.getirilen))        # en yeni adayları okunur
        self.assertEqual(len(self.bt.getirilen), 4)
        okunmayan = [o for o in s.ogeler if o.kimlik not in self.bt.getirilen]
        self.assertTrue(all(o.alaka_sinifi == DOGRULANMADI for o in okunmayan))
        self.assertIn("kaynak başına en çok 4 yeni metin", okunmayan[0].alaka_notu)
        self.assertIn("sunucu eşleşmesi tek başına alaka sayılmaz", okunmayan[0].alaka_notu)
        self.assertEqual(s.alaka["en_yeni_alakali_tarih"], "20.12.2099")
        self.assertEqual(s.alaka["siniflar"][DOGRULANMADI], 4)

    def test_okunmayan_yeni_bedesten_karari_en_yeniye_girmez(self):
        liste = [oge("a1", tarih="01.01.2099", esasNoSira=1, kararNoSira=2)]
        yeni = [oge("n1", tarih="20.12.2099", esasNoSira=50, kararNoSira=51)]
        ki = self.kur(bedesten=Yonlendirici(liste=liste, yenilik=yeni, metinler={"a1": ILGILI}))  # n1 metni yok
        s = ki.ara("kira tespit davası", mahkeme=["yargitay"])
        # okunamayan aday bloğa da sonuca da girmez; alaka["en_yeni"]["okunamayan"]da listelenir
        self.assertNotIn("n1", [o.kimlik for o in s.ogeler])
        self.assertEqual(s.alaka["en_yeni"]["blok"], [])
        okunamayan = s.alaka["en_yeni"]["okunamayan"]
        self.assertEqual([x["kimlik"] for x in okunamayan], ["n1"])
        self.assertEqual(okunamayan[0]["karar_tarihi"], "20.12.2099")
        self.assertTrue(okunamayan[0]["neden"].startswith("metin okunamadı"))
        self.assertIn("1 en yeni adayının metni okunamadığı için blok dışında kaldı", s.alaka["en_yeni"]["not"])
        self.assertEqual(s.alaka["en_yeni_alakali_tarih"], "01.01.2099")

    def test_metin_sayisi_sifir_bedesten_hepsi_dogrulanmadi(self):
        ki = self.kur(bedesten=Yonlendirici(liste=[oge("k1")], yenilik=[oge("k1")], metinler={"k1": ILGILI}))
        s = ki.ara("kira tespit", mahkeme=["yargitay"], alaka_metin_sayisi=0)
        self.assertEqual(self.bt.getirilen, [])
        self.assertEqual(s.ogeler[0].alaka_sinifi, DOGRULANMADI)
        self.assertIsNone(s.alaka["en_yeni_alakali_tarih"])

    def test_bedesten_kotasi_mahkeme_turu_basina(self):
        liste = [oge(f"y{i}", tur="YARGITAYKARARI", esasNoSira=i + 1, kararNoSira=100 + i) for i in range(3)]
        liste += [oge(f"d{i}", tur="DANISTAYKARAR", daire="Uydurma 99. Daire", esasNoSira=i + 10, kararNoSira=200 + i)
                  for i in range(3)]
        metinler = {o["documentId"]: ILGILI for o in liste}
        ki = self.kur(bedesten=Yonlendirici(liste=liste, yenilik=[], metinler=metinler))
        s = ki.ara("kira tespit", mahkeme=["yargitay", "danistay"], alaka_metin_sayisi=2)
        turler = {d["tur"]: d["cekilen"] for d in s.alaka["metin_denetimi"]}
        self.assertEqual(turler, {"bedesten:yargitay": 2, "bedesten:danistay": 2})

    def test_bedesten_butce_metni_durdurur(self):
        liste = [oge(f"a{i}", esasNoSira=i + 1, kararNoSira=100 + i) for i in range(6)]
        ki = self.kur(bedesten=Yonlendirici(liste=liste, yenilik=[], metinler={o["documentId"]: ILGILI for o in liste}))
        s = ki.ara("kira", mahkeme=["yargitay"], istek_butcesi=4)
        self.assertEqual(len(self.bt.getirilen), 2)                  # 2 arama + 2 metin = 4
        self.assertIn("istek bütçesi doldu", s.alaka["metin_denetimi"][0]["durum"])

    def test_bedesten_metin_engeli_cekimi_durdurur_liste_korunur(self):
        liste = [oge(f"a{i}", esasNoSira=i + 1, kararNoSira=100 + i) for i in range(4)]
        ki = self.kur(bedesten=Yonlendirici(liste=liste, yenilik=[], metin_engeli=True))
        s = ki.ara("kira tespit", mahkeme=["yargitay"])
        self.assertEqual(len(self.bt.getirilen), 1)                  # ilk engelde durur, yineleme yok
        self.assertEqual(len(s.ogeler), 4)
        self.assertEqual({o.alaka_sinifi for o in s.ogeler}, {DOGRULANMADI})
        self.assertTrue(s.alaka["metin_denetimi"][0]["durum"].startswith("ERİŞİLEMEDİ"))
        self.assertTrue(any("alaka denetimi: ERİŞİLEMEDİ" in u for u in s.uyarilar))
        self.assertIsNone(s.alaka["en_yeni_alakali_tarih"])

    def test_bedesten_alaka_ve_tarih_modunda_metin_cekilmez(self):
        for mod in ("alaka", "tarih"):
            with self.subTest(mod=mod):
                ki = self.kur(bedesten=Yonlendirici(liste=[oge("k1")], yenilik=[oge("k1")], metinler={"k1": ILGILI}))
                s = ki.ara("kira tespit", mahkeme=["yargitay"], siralama=mod)
                self.assertEqual(self.bt.getirilen, [])
                self.assertEqual(s.ogeler[0].alaka_sinifi, DOGRULANMADI)
                self.assertIn("bu modda metin okunmadı", s.ogeler[0].alaka_notu)

    def test_bedesten_mahkeme_turu_bilinmiyor_grubu(self):
        ki = self.kur()
        o = AramaOgesi(kimlik="k1", mahkeme_turu=None, mahkeme=None, esas_no=None, karar_no=None, karar_tarihi=None,
                       sunucu_sirasi=1)
        ogeler, ozet = ki._alaka_denetle([o], {}, "alaka_tarih", 0, 150, ki.istek_sayisi, [])
        self.assertEqual((ozet["metin_denetimi"][0]["tur"], ozet["metin_denetimi"][0]["ad"]),
                         ("bedesten:bilinmiyor", "Bedesten (bilinmiyor)"))
        self.assertEqual(ogeler[0].alaka_sinifi, DOGRULANMADI)

    def test_aym_sifir_genel_pozitif_ve_tersi(self):
        a = [so(f"aym-bb:00000000-0000-4000-8000-{i:012d}", "01.05.2099", i + 1, tur="aym_bb", kaynak=KAYNAK_AYM)
             for i in range(6)]
        liste = [oge(f"b{i}", esasNoSira=i + 1, kararNoSira=100 + i) for i in range(6)]
        # alaka_metin_sayisi her grupta (AYM dahil) çağrı başına yeni metin sınırı; aym_metin_sayisi AYM toplam kotası
        for genel, aym_n, beklenen_b, beklenen_a in ((5, 0, 5, 0), (0, 3, 0, 0), (2, 3, 2, 2)):
            with self.subTest(genel=genel, aym=aym_n):
                import shutil                     # önceki alt testin metin/sınıf önbelleği sayımı bozmasın
                for alt in ("karar", "sinif", "devam"):
                    shutil.rmtree(Path(self.kok) / alt, ignore_errors=True)
                aym = SahteAym(kaynak=KAYNAK_AYM, sayfalar=[a], metinler={x.kimlik: ILGILI for x in a})
                ki = self.kur(bedesten=Yonlendirici(liste=liste, metinler={o["documentId"]: ILGILI for o in liste}),
                              aym=aym)
                s = ki.ara("kira tespit", mahkeme=["yargitay", "aym_bb"], kaynak_sayfa_sayisi=1,
                           alaka_metin_sayisi=genel, aym_metin_sayisi=aym_n)
                self.assertEqual((len(self.bt.getirilen), len(aym.getirilen)), (beklenen_b, beklenen_a))
                self.assertEqual(s.alaka["okunan_metin"], sum(d["okunan"] for d in s.alaka["metin_denetimi"]))

# ------------------------------------------------------------------ gevşek kaynaklar
class Siteler(Taban):
    def test_en_yeni_blogundaki_alakali_karar_ayri_blokta(self):
        site = SahteSite(sayfalar=[[so("yargitay-site:y1", "01.01.2099", 1), so("yargitay-site:y2", "01.02.2099", 2)]],
                         yenilik=[so("yargitay-site:y9", "01.12.2099", 1)],
                         metinler={"yargitay-site:y1": ILGILI, "yargitay-site:y2": ILGILI, "yargitay-site:y9": ILGILI})
        ki = self.kur(site=site)
        s = ki.ara("kira tespit davası", mahkeme=["yargitay_site"])
        self.assertEqual(site.cagrilar, [('+"kira tespit davası"', 1, "alaka_tarih", 10),
                                         ("+kira +tespit +davası", 1, "alaka_tarih", 10),
                                         ('+"kira tespit davası"', 1, "tarih", 10)])   # en yeni: yalnız ifade
        self.assertEqual(site.getirilen, ["yargitay-site:y9", "yargitay-site:y1", "yargitay-site:y2"])   # 1. evre en yeni
        kartlar = kartlar_uret(ki, s, "kira tespit davası")
        # ALAKALI içinde tarih yeniden eskiye (y2 01.02 > y1 01.01); en yeni bloğu (y9) kademe bloklarından sonra
        self.assertEqual([k.kimlik for k in kartlar], ["yargitay-site:y2", "yargitay-site:y1", "yargitay-site:y9"])
        self.assertEqual(s.alaka["en_yeni"]["blok"], ["yargitay-site:y9"])
        self.assertEqual(s.alaka["en_yeni"]["yalniz_blok"], ["yargitay-site:y9"])
        self.assertTrue(kartlar[2].yenilik_gecisi)
        self.assertEqual(kartlar[2].alaka_gecis, 1)
        self.assertEqual(s.alaka["en_yeni_alakali_tarih"], "01.12.2099")
        d = s.alaka["metin_denetimi"][0]
        self.assertEqual((d["tur"], d["aday"], d["cekilen"], d["okunan"]), ("yargitay_site", 3, 3, 3))

    def test_alakasiz_yeni_karar_bloga_ve_en_yeni_hesabina_girmez(self):
        site = SahteSite(sayfalar=[[so("yargitay-site:y1", "01.01.2099"), so("yargitay-site:y2", "01.02.2099", 2)]],
                         yenilik=[so("yargitay-site:y9", "01.12.2099")],
                         metinler={"yargitay-site:y1": ILGILI, "yargitay-site:y2": YARIM, "yargitay-site:y9": ILGISIZ})
        ki = self.kur(site=site)
        s = ki.ara("kira tespit davası", mahkeme=["yargitay_site"])
        kartlar = kartlar_uret(ki, s, "kira tespit davası")
        # y9 ölçüldü, ALAKALI değil: en yeni bloğuna girmez, yalnız aday olduğu için sonuçtan çıkar
        self.assertEqual(kartlar_tarih_sinif(kartlar), [("yargitay-site:y1", "01.01.2099", ALAKALI),
                                                        ("yargitay-site:y2", "01.02.2099", DOGRULANMADI)])
        self.assertEqual(s.alaka["en_yeni_alakali_tarih"], "01.01.2099")
        self.assertEqual(s.alaka["en_yeni"]["blok"], [])        # y1 en yeni listesinde yok (ana listede kalır)
        self.assertEqual(s.alaka["siniflar"], {ALAKALI: 1, KISMEN: 0, DOGRULANMADI: 1})

    def test_metin_okunamayan_alaka_dogrulanmadi_en_yeniye_katilmaz(self):
        site = SahteSite(sayfalar=[[so("yargitay-site:y1", "01.01.2099")]], yenilik=[so("yargitay-site:y9", "01.12.2099")],
                         metinler={"yargitay-site:y1": ILGILI})          # y9 metni yok
        ki = self.kur(site=site)
        s = ki.ara("kira tespit davası", mahkeme=["yargitay_site"])
        # okunamayan en yeni adayı blokta ve sonuçta yok; okunamayan listesinde nedeniyle
        self.assertNotIn("yargitay-site:y9", [o.kimlik for o in s.ogeler])
        okunamayan = s.alaka["en_yeni"]["okunamayan"]
        self.assertEqual([x["kimlik"] for x in okunamayan], ["yargitay-site:y9"])
        self.assertTrue(okunamayan[0]["neden"].startswith("metin okunamadı"))
        self.assertEqual(s.alaka["en_yeni_alakali_tarih"], "01.01.2099")
        self.assertNotIn("yargitay-site:y9", [k.kimlik for k in kartlar_uret(ki, s, "x")])

    def test_metin_cekme_ust_siniri_ve_oncelik(self):
        sayfa = [so(f"yargitay-site:a{i}", f"{i + 1:02d}.01.2099", i + 1) for i in range(20)]
        yeni = [so("yargitay-site:n1", "20.12.2099"), so("yargitay-site:n2", "19.12.2099")]
        metinler = {o.kimlik: ILGILI for o in sayfa} | {"yargitay-site:n1": ILGISIZ, "yargitay-site:n2": ILGILI}
        site = SahteSite(sayfalar=[sayfa], yenilik=yeni, metinler=metinler)
        ki = self.kur(site=site)
        s = ki.ara("kira tespit davası", mahkeme=["yargitay_site"], alaka_metin_sayisi=5)
        self.assertEqual(len(s.ogeler), 11)                               # kaynak başına 10 + en yeni n2
        self.assertEqual(site.getirilen, ["yargitay-site:n1", "yargitay-site:n2", "yargitay-site:a0",
                                          "yargitay-site:a1", "yargitay-site:a2"])   # önce en yeni, kalan kota ana liste
        dogrulanmadi = [o for o in s.ogeler if o.alaka_sinifi == DOGRULANMADI]
        self.assertEqual(len(dogrulanmadi), 7)                           # a3..a9 çekilmedi; n1 bloğa girmedi, çıktı
        self.assertIn("kaynak başına en çok 5 yeni metin", dogrulanmadi[-1].alaka_notu)
        self.assertEqual(s.alaka["en_yeni_alakali_tarih"], "19.12.2099")

    def test_istek_butcesi_metin_isteklerini_durdurur(self):
        sayfa = [so(f"yargitay-site:a{i}", "01.01.2099", i + 1) for i in range(6)]
        site = SahteSite(sayfalar=[sayfa], metinler={o.kimlik: ILGILI for o in sayfa})
        ki = self.kur(site=site)
        s = ki.ara("kira tespit davası", mahkeme=["yargitay_site"], kaynak_sayfa_sayisi=1, istek_butcesi=4)
        self.assertEqual(len(site.getirilen), 1)            # ifade + VE (6 < 10) + en yeni + 1 metin = 4
        self.assertEqual(s.istek_sayisi, 4)
        self.assertEqual(s.alaka["metin_denetimi"][0]["durum"], "istek bütçesi doldu (4)")
        self.assertIn("istek bütçesi doldu", [o for o in s.ogeler if o.alaka_sinifi == DOGRULANMADI][0].alaka_notu)

    def test_erisim_hatasinda_alinanlar_korunur(self):
        sayfa = [so(f"yargitay-site:a{i}", f"0{i + 1}.01.2099", i + 1) for i in range(4)]
        site = SahteSite(sayfalar=[sayfa], metinler={o.kimlik: ILGILI for o in sayfa}, yenilik_hatasi=AgHatasi("zaman aşımı"),
                         hatalar={"yargitay-site:a2": ErisimSiniriHatasi("erişim sınırı (429)")})
        ki = self.kur(site=site)
        s = ki.ara("kira tespit davası", mahkeme=["yargitay_site"])
        self.assertEqual(len(s.ogeler), 4)
        self.assertTrue(any("en yeni bloğu: ERİŞİLEMEDİ" in u for u in s.uyarilar))
        self.assertTrue(any("alaka denetimi: ERİŞİLEMEDİ" in u for u in s.uyarilar))
        sinif = {o.kimlik: o.alaka_sinifi for o in s.ogeler}
        self.assertEqual((sinif["yargitay-site:a0"], sinif["yargitay-site:a1"]), (ALAKALI, ALAKALI))
        self.assertEqual((sinif["yargitay-site:a2"], sinif["yargitay-site:a3"]), (DOGRULANMADI, DOGRULANMADI))
        self.assertEqual(site.getirilen, ["yargitay-site:a0", "yargitay-site:a1", "yargitay-site:a2"])  # ilk engelde durur
        self.assertEqual(s.alaka["en_yeni_alakali_tarih"], "02.01.2099")

    def test_emsal_ek_istek_yok_ilk_sayfa_yenilik(self):
        e = [so(f"emsal:e{i}", f"0{9 - i}.03.2099", i + 1, tur="uyap_emsal", kaynak=KAYNAK_EMSAL) for i in range(3)]
        emsal = SahteSite(kaynak=KAYNAK_EMSAL, sayfalar=[e[:2], e[2:]], metinler={o.kimlik: ILGILI for o in e})
        ki = self.kur(emsal=emsal)
        s = ki.ara("kira tespit davası", mahkeme=["uyap_emsal"])
        self.assertFalse(any(c[2] == "tarih" for c in emsal.cagrilar))
        self.assertEqual(s.listeler[0]["en_yeni"]["istek"], 0)      # UYAP: ana liste zaten tarih azalan
        self.assertEqual({o.kimlik for o in s.ogeler if o.yenilik}, {"emsal:e0", "emsal:e1"})
        self.assertEqual({o.alaka_sinifi for o in s.ogeler}, {ALAKALI})

    def test_aym_en_yeni_yerel_tarih(self):
        a = [so(f"aym-bb:00000000-0000-4000-8000-00000000000{i}", f"0{i + 1}.05.2099", i + 1, tur="aym_bb",
                kaynak=KAYNAK_AYM) for i in range(3)]
        aym = SahteAym(kaynak=KAYNAK_AYM, sayfalar=[a], metinler={x.kimlik: ILGILI for x in a})
        ki = self.kur(aym=aym)
        s = ki.ara("kira tespit davası", mahkeme=["aym_bb"])
        self.assertEqual([c[1] for c in aym.cagrilar], [1, 1])                # ifade + VE; en yeni ek istek yok
        self.assertEqual(s.listeler[0]["en_yeni"]["istek"], 0)
        self.assertIn("yerelde tarihe göre", s.listeler[0]["en_yeni"]["yontem"])
        self.assertEqual(s.alaka["en_yeni"]["blok"], [x.kimlik for x in reversed(a)])

    def test_aym_metin_sayisi_ayri_ayar(self):
        """AYM okuma sayısı ayrı ayarla (aym_metin_sayisi) değişir; verilmezse 30 (genel değerden bağımsız)."""
        a = [so(f"aym-bb:00000000-0000-4000-8000-{i:012d}", "01.05.2099", i + 1, tur="aym_bb", kaynak=KAYNAK_AYM)
             for i in range(40)]
        aym = SahteAym(kaynak=KAYNAK_AYM, sayfalar=[a], metinler={x.kimlik: ILGILI for x in a})
        ki = self.kur(aym=aym)
        s = ki.ara("kira tespit davası", mahkeme=["aym_bb"], adet=40)
        d = s.alaka["metin_denetimi"][0]
        # AYM toplam kotası 30, çağrı başına 10 yeni metin; devam=true ile 30'a kademeli dolar.
        self.assertEqual((d["en_cok"], d["cekilen"], d["okunan"], d["alakali"], d["tavan"]), (10, 10, 10, 10, 30))
        self.assertEqual(s.alaka["aym_metin_sayisi"], 30)
        for beklenen in (20, 30, 30):
            s = ki.ara("kira tespit davası", mahkeme=["aym_bb"], adet=40, devam=True)
            d = s.alaka["metin_denetimi"][0]
            self.assertEqual((d["toplam_okunan"], d["okunan"]), (beklenen, beklenen))
        self.assertEqual(s.alaka["aym_notu"], "AYM'de tarih sıralı arama yok; en yeni karar garanti edilmez.")
        aym1 = SahteAym(kaynak=KAYNAK_AYM, sayfalar=[a], metinler={x.kimlik: ILGILI for x in a})
        self.kur(aym=aym1).ara("kira tespit davası", mahkeme=["aym_bb"], adet=40, alaka_metin_sayisi=3)
        self.assertEqual(len(aym1.getirilen), 3)         # çağrı başına sınır AYM'de de geçerli
        aym2 = SahteAym(kaynak=KAYNAK_AYM, sayfalar=[a], metinler={x.kimlik: ILGILI for x in a})
        ki2 = self.kur(aym=aym2)
        s2 = ki2.ara("kira tespit davası", mahkeme=["aym_bb"], adet=40, aym_metin_sayisi=25,
                     alaka_metin_sayisi=3)
        self.assertEqual(len(aym2.getirilen), 3)          # çağrı başına 3; toplam kota 25 devam ile dolar
        self.assertEqual((s2.alaka["metin_sayisi"], s2.alaka["aym_metin_sayisi"]), (3, 25))
        with mock.patch.dict(os.environ, {"HUKUKKIT_AYM_METIN_SAYISI": "4"}):
            aym3 = SahteAym(kaynak=KAYNAK_AYM, sayfalar=[a], metinler={x.kimlik: ILGILI for x in a})
            self.kur(aym=aym3).ara("kira tespit davası", mahkeme=["aym_bb"], adet=40)
            self.assertEqual(len(aym3.getirilen), 4)

    def test_aym_metin_sayisi_gecersiz_istek_atilmaz(self):
        from hukukkit.karar.hatalar import SorguReddedildi
        aym = SahteAym(kaynak=KAYNAK_AYM)
        ki = self.kur(aym=aym)
        for deger in (-1, 31, True, "5"):
            with self.subTest(deger=deger), self.assertRaises(SorguReddedildi):
                ki.ara("kira", mahkeme=["aym_bb"], aym_metin_sayisi=deger)
        self.assertEqual(aym.cagrilar, [])

    def test_alaka_modunda_metin_cekilmez(self):
        site = SahteSite(sayfalar=[[so("yargitay-site:y1", "01.01.2099")]], metinler={"yargitay-site:y1": ILGILI})
        ki = self.kur(site=site)
        s = ki.ara("kira tespit davası", mahkeme=["yargitay_site"], siralama="alaka")
        self.assertEqual(site.getirilen, [])
        self.assertFalse(any(c[2] == "tarih" for c in site.cagrilar))
        self.assertEqual(s.ogeler[0].alaka_sinifi, DOGRULANMADI)
        self.assertIn("bu modda metin okunmadı", s.ogeler[0].alaka_notu)

    def test_cekilen_metin_kartta_ek_istek_atmadan_kullanilir(self):
        metin = ("T.C. YARGITAY Uydurma 99. Hukuk Dairesi ESAS NO: 2099/3 KARAR NO: 2099/4 " + ILGILI * 3
                 + " 01.02.2099 tarihinde oybirliğiyle karar verildi.")
        site = SahteSite(sayfalar=[[so("yargitay-site:y1", "01.02.2099", no=3)]], metinler={"yargitay-site:y1": metin})
        ki = self.kur(site=site)
        s = ki.ara("kira tespit davası", mahkeme=["yargitay_site"])
        once = len(site.getirilen)
        kart = kartlar_uret(ki, s, "kira tespit davası", oku=1)[0]
        self.assertEqual(len(site.getirilen), once)
        self.assertEqual((kart.durum, kart.alaka_sinifi), (Durum.OKUNDU, ALAKALI))
        self.assertEqual(kart.sozluk()["alaka_sinifi"], ALAKALI)


# ------------------------------------------------------------------ 30.000 karakter sınırı
def uzun_kart(i):
    """Sentetik uzun kart (sınırı aşar); daire adı ve neden alanı yapay olarak uzun."""
    o = so(f"yargitay-site:u{i}", "01.01.2099", i + 1, daire="Uydurma 99. Hukuk Dairesi " + "x" * 300)
    import dataclasses
    o = dataclasses.replace(o, neden="sentetik uzun neden " * 40, alaka_sinifi=ALAKALI, alaka_notu="sentetik " * 20)
    return kart_kunyeden(o, "2099-12-31T00:00:00Z")


class CiktiSiniri(Taban):
    def test_sayfalara_bol(self):
        self.assertEqual(sayfalara_bol(0, lambda b, s: 0), [(0, 0)])
        self.assertEqual(sayfalara_bol(5, lambda b, s: (s - b) * 10, 20), [(0, 2), (2, 4), (4, 5)])
        self.assertEqual(sayfalara_bol(2, lambda b, s: 99, 20), [(0, 1), (1, 2)])   # tek kart sınırı aşsa da sayfa

    def test_mcp_uzun_kartlar_kisalir_ve_sayfalanir(self):
        a = Araclar(onbellek=self.kok, dizin_ayardan=False)
        kartlar = [uzun_kart(i) for i in range(60)]
        tam = a._paket([(1, k) for k in kartlar], None, arama={})
        self.assertGreater(a.metin_uzunlugu(tam), 61_323)                # regresyon: sınırsız çıktı bunu aşıyordu
        sayfalar, no = [], 1
        while True:
            r = a._sinirli(kartlar, ["- EK satırı"], no, {"kaynak": "sentetik", "listeler": [], "alaka": {}})
            self.assertLessEqual(a.metin_uzunlugu(r), CIKTI_SINIRI)
            sayfalar.append(r)
            if not r["cikti"]["devami"]:
                break
            self.assertEqual(r["cikti"]["devami"], f"devamı: sayfa={no + 1}")
            no += 1
        self.assertGreater(len(sayfalar), 1)
        self.assertEqual(sum(len(r["kartlar"]) for r in sayfalar), 60)
        k = sayfalar[0]["kartlar"][0]
        self.assertEqual(set(k), {"kart_no", "tur", "atif", "durum", "resmi_baglanti", "karar_tarihi", "alaka_sinifi",
                                  "alaka_gecis"})   # karar_tarihi: en yeni kart görünsün
        self.assertTrue(all(r["cikti"]["kisa_kart"] for r in sayfalar))
        self.assertIn("KAYNAK LİNKLERİ", sayfalar[1]["kaynak_linkleri"])
        with self.assertRaises(Exception):
            a._sinirli(kartlar, None, len(sayfalar) + 1, {})

    def test_mcp_kisa_kart_tek_sayfaya_sigarsa_sayfalanmaz(self):
        a = Araclar(onbellek=self.kok, dizin_ayardan=False)
        kartlar = [uzun_kart(i) for i in range(12)]
        r = a._sinirli(kartlar, None, 1, {})
        self.assertLessEqual(a.metin_uzunlugu(r), CIKTI_SINIRI)
        self.assertEqual((r["cikti"]["toplam_sayfa"], r["cikti"]["kisa_kart"], len(r["kartlar"])), (1, True, 12))
        kisa = a._sinirli(kartlar[:2], None, 1, {})
        self.assertFalse(kisa["cikti"]["kisa_kart"])
        self.assertIn("kart", kisa["kartlar"][0])

    def test_mcp_ag_yolu_cagir_icerik_metni(self):
        liste = [oge(f"k{i}", tarih="01.01.2099", daire="Uydurma 99. Hukuk Dairesi " + "y" * 200, esasNoSira=i,
                     kararNoSira=i + 1) for i in range(100)]
        bt = Yonlendirici(liste=liste, yenilik=liste[:15], metinler={o["documentId"]: ILGILI for o in liste})
        a = Araclar(onbellek=self.kok, dizin_ayardan=False, karar_tasiyici=bt, saat=self.saat.simdi, uyu=self.saat.uyu,
                    gunluk=lambda _: None)
        r = a.cagir("karar_ara", {"sorgu": "kira tespit", "mahkeme": ["yargitay"], "adet": 100, "dogrulanmadi": True, "kademe_adet": 200})
        self.assertFalse(r["isError"])
        metin = r["content"][0]["text"]
        self.assertLessEqual(len(metin), CIKTI_SINIRI)
        yapi = json.loads(metin)
        self.assertEqual(yapi["arama"]["en_yeni_alakali_tarih"], "01.01.2099")
        self.assertEqual((yapi["arama"]["alaka"]["okunan_metin"], yapi["arama"]["alaka"]["okunan_alakali"]), (10, 10))
        self.assertTrue(yapi["cikti"]["kisa_kart"])
        self.assertEqual(yapi["cikti"]["kart_sayisi"], 100)
        istek = len(bt.cagrilar)
        r2 = a.cagir("karar_ara", {"sorgu": "kira tespit", "mahkeme": ["yargitay"], "adet": 100, "sayfa": 2, "kademe_adet": 200,
                                   "dogrulanmadi": True})
        self.assertLessEqual(len(r2["content"][0]["text"]), CIKTI_SINIRI)
        self.assertEqual(len(bt.cagrilar), istek)                         # devam önbellekten
        ilk = {k["resmi_baglanti"] for k in yapi["kartlar"]}
        ikinci = {k["resmi_baglanti"] for k in r2["structuredContent"]["kartlar"]}
        self.assertFalse(ilk & ikinci)

    @_yol.dosya_ister
    def test_mcp_dosya_yolu(self):
        dizin = self.kok.parent / "kayit"
        dizin.mkdir()
        satirlar = "".join(
            f'<article id="result-00000000-0000-4000-8000-{i:012d}" class="yargi-result"><h2 class="yargi-result-title">'
            f'<span class="yargi-result-rank">#{i}</span><a class="yargi-result-link" '
            f'href="/kararlar/00000000-0000-4000-8000-{i:012d}">Yargıtay 99. Hukuk Dairesi, 2099/{i} Esas, '
            f'2099/{i + 1} Karar, 01/02/2099 tarihli karar</a></h2><div class="yargi-result-snippet"><span>uydurma özet'
            f'</span></div></article>' for i in range(1, 61))
        html = ('<!DOCTYPE html><!-- SENTETİK ÖRNEK: künyeler uydurmadır --><html lang="tr"><head><meta charset="utf-8">'
                '<title>Karar Arama</title></head><body><div id="root"><div class="yargi-results-panel"><p class="yargi-stats '
                'mb-0"><strong>60</strong> sonuç</p><div class="yargi-results-list">' + satirlar
                + '</div></div></div></body></html>')
        (dizin / "arama.html").write_text(html, encoding="utf-8")
        a = Araclar(onbellek=self.kok, dizin_ayardan=False, karar_dizin=dizin, gunluk=lambda _: None)
        r = a.cagir("karar_ara", {"dosya": "arama.html"})
        self.assertFalse(r["isError"], r["content"][0]["text"][:300])
        self.assertLessEqual(len(r["content"][0]["text"]), CIKTI_SINIRI)
        yapi = r["structuredContent"]
        toplam = yapi["cikti"]["toplam_sayfa"]
        self.assertGreater(toplam, 1)
        adet = len(yapi["kartlar"])
        for no in range(2, toplam + 1):
            r = a.cagir("karar_ara", {"dosya": "arama.html", "sayfa": no})
            self.assertLessEqual(len(r["content"][0]["text"]), CIKTI_SINIRI)
            adet += len(r["structuredContent"]["kartlar"])
        self.assertEqual(adet, 60)

    def test_cli_metin_siniri_ve_sayfa(self):
        kartlar = [uzun_kart(i) for i in range(80)]
        ust = ["kaynak: sentetik"]
        metin = komut.metin_sayfasi(ust, kartlar, 1)
        self.assertLessEqual(len(metin), CIKTI_SINIRI)
        self.assertIn("kartlar kısaltıldı", metin)
        self.assertIn("devamı: --sayfa 2", metin)
        self.assertIn("alaka: ALAKALI", metin)
        tum = metin
        no = 2
        while "devamı: --sayfa" in metin:
            metin = komut.metin_sayfasi(ust, kartlar, no)
            self.assertLessEqual(len(metin), CIKTI_SINIRI)
            tum += metin
            no += 1
        self.assertEqual(sum(1 for k in kartlar if f"yargitay-site:u" in (k.kimlik or "")), 80)
        self.assertEqual(tum.count("link: https://karararama.yargitay.gov.tr/kararlar/"), 80)
        kisa = komut.metin_sayfasi(ust, kartlar[:2], 1)
        self.assertIn("neden bu sonuç", kisa)                             # sınır altında tam kart

    def test_cli_uctan_uca(self):
        liste = [oge(f"k{i}", tarih="01.01.2099", daire="Uydurma 99. Hukuk Dairesi " + "z" * 200, esasNoSira=i,
                     kararNoSira=i + 1) for i in range(100)]
        bt = Yonlendirici(liste=liste, yenilik=liste[:15], metinler={o["documentId"]: ILGILI for o in liste})
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            kod = komut.main(["ara", "kira tespit", "--mahkeme", "yargitay", "--adet", "100", "--onbellek", str(self.kok)],
                             tasiyici=bt, saat=self.saat.simdi, uyu=self.saat.uyu)
        self.assertEqual(kod, 0)
        self.assertLessEqual(len(out.getvalue()), CIKTI_SINIRI + 1)       # print satır sonu
        self.assertIn("en yeni ALAKALI karar tarihi: 01.01.2099", out.getvalue())
        self.assertIn("okunan metin: 10, alakalı: 10", out.getvalue())
        self.assertIn("devamı: --sayfa 2", out.getvalue())
        # komut satırında KISMEN gizlenir, DOĞRULANMADI listelenir; özet satırı sayar
        self.assertIn("özet: gösterilen: ALAKALI 10, ALAKA DOĞRULANMADI 90", out.getvalue())


if __name__ == "__main__":
    unittest.main()
