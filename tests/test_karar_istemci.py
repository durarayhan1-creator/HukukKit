"""istemci.py testleri: ağsız; sahte taşıyıcı ve sahte saat. Tüm yanıtlar ve künyeler uydurmadır (yıl 2099)."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import base64
import datetime
import email.message
import io
import json
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from hukukkit import __version__
from hukukkit.karar import istemci as ist
from hukukkit.karar.hatalar import AgHatasi, ErisimSiniriHatasi, KaynakHatasi, SorguReddedildi
from hukukkit.karar.istemci import BedestenIstemcisi, bedesten_sorgusu
from hukukkit.karar.onbellek import OMUR_ARAMA, OMUR_KARAR, Onbellek
from hukukkit.karar.tipler import AramaSonucu, KararMetni, Kunye

# Uydurma künyeler 2099 yılındadır: gelecek tarih denetiminin dayanağı testte 2100'e çekilir.
_BUGUN = mock.patch("hukukkit.karar.kart.bugun", return_value=datetime.date(2100, 1, 1))


def setUpModule():
    _BUGUN.start()


def tearDownModule():
    _BUGUN.stop()


JSON_BASLIK = {"Content-Type": "application/json;charset=UTF-8"}



def iki_zaman_asimi(ileti="ağ hatası: zaman aşımı"):
    """Zaman aşımı + yeniden denemenin zaman aşımı (ag.Erisim zaman aşımında bir kez yeniden dener)."""
    return (AgHatasi(ileti), AgHatasi(ileti))

class SahteSaat:
    def __init__(self):
        self.t = 1_000_000.0
        self.uykular = []

    def simdi(self):
        return self.t

    def uyu(self, sn):
        self.uykular.append(sn)
        self.t += sn


class SahteTasiyici:
    """Çağrıları kaydeder; sıradaki hazır yanıtı döner (yanıt bir istisna ise yükseltir)."""

    def __init__(self, *yanitlar):
        self.yanitlar = list(yanitlar)
        self.cagrilar = []

    def __call__(self, url, govde, basliklar, zaman_asimi):
        self.cagrilar.append((url, json.loads(govde.decode("utf-8")), dict(basliklar)))
        self.son_govde, self.son_zaman_asimi = govde, zaman_asimi
        if not self.yanitlar:
            raise AssertionError("beklenmeyen istek: hazır yanıt kalmadı")
        yanit = self.yanitlar.pop(0)
        if isinstance(yanit, BaseException):
            raise yanit
        return yanit


def zarf(data, ust=None, durum=200, basliklar=None):
    ust = {"FMTY": "SUCCESS", "FMC": "", "FMTE": ""} if ust is None else ust
    return durum, dict(JSON_BASLIK if basliklar is None else basliklar), json.dumps(
        {"data": data, "metadata": ust}, ensure_ascii=False).encode("utf-8")


def iso_tarih(tarih):
    """"GG.AA.YYYY" -> kaynağın ISO biçimi (yerel gece yarısının UTC'si: önceki gün 21:00Z); çözülemezse None."""
    try:
        gun = datetime.datetime.strptime(tarih, "%d.%m.%Y") - datetime.timedelta(hours=3)
    except (TypeError, ValueError):
        return None
    return gun.strftime("%Y-%m-%dT%H:%M:%S.000+00:00")


def oge(kimlik, tarih="01.02.2099", tur="YARGITAYKARARI", daire="3. Hukuk Dairesi", **ek):
    d = {"documentId": kimlik, "itemType": {"name": tur, "description": "uydurma"}, "birimId": None, "birimAdi": daire,
         "esasNoYil": 2099, "esasNoSira": 1, "kararNoYil": 2099, "kararNoSira": 2, "kararTuru": None,
         "kararTarihi": iso_tarih(tarih), "kararTarihiStr": tarih, "kesinlesmeDurumu": None,
         "kararNo": "2099/2", "esasNo": "2099/1"}
    d.update(ek)
    return d


def arama_yaniti(*ogeler, total=None, start=0):
    return zarf({"emsalKararList": list(ogeler), "total": len(ogeler) if total is None else total, "start": start})


def karar_yaniti(html, mime="text/html"):
    kod = base64.b64encode(html.encode("utf-8")).decode("ascii")
    return zarf({"content": "\n".join(kod[i:i + 60] for i in range(0, len(kod), 60)), "mimeType": mime})


class Taban(unittest.TestCase):
    def setUp(self):
        gecici = tempfile.TemporaryDirectory()
        self.addCleanup(gecici.cleanup)
        self.kok = Path(gecici.name) / "onbellek"
        self.saat = SahteSaat()

    def kur(self, *yanitlar, onbellek=True, **ek):
        """(istemci, taşıyıcı). onbellek=True: self.kok altında disk önbelleği; False: önbelleksiz."""
        tasiyici = SahteTasiyici(*yanitlar)
        depo = Onbellek(self.kok, saat=self.saat.simdi) if onbellek else None
        return BedestenIstemcisi(depo, tasiyici=tasiyici, saat=self.saat.simdi, uyu=self.saat.uyu, **ek), tasiyici


class IstekBicimi(Taban):
    def test_user_agent_ag_uzerinden_ve_ag_disinda_ag_cagrisi_yok(self):
        from hukukkit import ag
        src = Path(ist.__file__).resolve().parents[1]
        self.assertEqual(ist.USER_AGENT, ag.kullanici_araci("karar istemcisi"))
        for p in src.rglob("*.py"):
            if p.name == "ag.py":
                continue
            metin = p.read_text(encoding="utf-8")
            for yasak in ("urllib.request", "http.client", "import socket", "import requests", "import httpx",
                          "Mozilla", "AdaletApplicationName"):
                self.assertNotIn(yasak, metin, f"{p.name}: {yasak}")

    def test_basliklar_ve_zarf(self):
        i, t = self.kur(arama_yaniti(oge("k1")), karar_yaniti("<p>metin</p>"))
        i.arama("kira tespiti")
        url, govde, b = t.cagrilar[0]
        self.assertEqual(url, "https://bedesten.adalet.gov.tr/emsal-karar/searchDocuments")
        self.assertEqual(b["User-Agent"], f"hukukkit/{__version__} (karar istemcisi; resmi kaynak istemcisi)")
        self.assertNotIn("mozilla", b["User-Agent"].lower())
        self.assertNotIn("AdaletApplicationName", b)             # canlı denemede başlıksız kabul edildi; gönderilmez
        self.assertEqual(b["Content-Type"], "application/json; charset=utf-8")
        self.assertEqual(b["Accept"], "application/json")
        self.assertEqual(b["Accept-Encoding"], "identity")
        self.assertEqual({k.lower() for k in b} & {"cookie", "referer", "origin", "authorization"}, set())
        self.assertEqual(len(b), 4)
        self.assertEqual(set(govde), {"data", "applicationName", "paging"})
        self.assertEqual(govde["applicationName"], "UyapMevzuat")
        self.assertIs(govde["paging"], True)
        self.assertEqual(govde["data"], {                    # varsayılan alaka_tarih: sıralama alanı gönderilmez
            "pageSize": 50, "pageNumber": 1, "phrase": "+kira +tespiti",      # düz çok sözcük VE'ye çevrilir
            "itemTypeList": ["YARGITAYKARARI", "DANISTAYKARAR", "ISTINAFHUKUK", "YERELHUKUK", "KYB"]})
        self.assertEqual(t.son_zaman_asimi, 30.0)
        i.getir("k1")
        url, govde, b2 = t.cagrilar[1]
        self.assertEqual(url, "https://bedesten.adalet.gov.tr/emsal-karar/getDocumentContent")
        self.assertEqual(govde, {"data": {"documentId": "k1"}, "applicationName": "UyapMevzuat"})
        self.assertEqual(b2, b)

    def test_govde_utf8_ascii_kacissiz(self):
        i, t = self.kur(arama_yaniti())
        i.arama("ölçülülük ilkesi")
        self.assertIn("+ölçülülük +ilkesi".encode("utf-8"), t.son_govde)

    def test_tum_alanlar(self):
        i, t = self.kur(arama_yaniti())
        i.arama("  tahliye  ", ["danistay", "yargitay", "danistay"], sayfa=3, sayfa_boyu=25, siralama="alaka",
                daire=" 3. Hukuk Dairesi ", esas="2099/15", karar="2099/7")
        self.assertEqual(t.cagrilar[0][1]["data"], {
            "pageSize": 25, "pageNumber": 3, "itemTypeList": ["DANISTAYKARAR", "YARGITAYKARARI"], "phrase": "tahliye",
            "birimAdi": "3. Hukuk Dairesi", "esasNoYil": 2099, "esasNoSira": 15, "kararNoYil": 2099, "kararNoSira": 7})

    def test_alakada_siralama_alani_gonderilmez(self):
        i, t = self.kur(arama_yaniti(), arama_yaniti())
        i.arama("tahliye", siralama="alaka")
        i.arama("tahliye", siralama="tarih")
        self.assertNotIn("sortFields", t.cagrilar[0][1]["data"])
        self.assertNotIn("sortDirection", t.cagrilar[0][1]["data"])
        self.assertEqual(t.cagrilar[1][1]["data"]["sortFields"], ["KARAR_TARIHI"])

    def test_yalniz_esas_ile_arama(self):
        i, t = self.kur(arama_yaniti())
        i.arama("", esas="2099/1")
        self.assertNotIn("phrase", t.cagrilar[0][1]["data"])
        self.assertEqual(t.cagrilar[0][1]["data"]["esasNoSira"], 1)

    def test_mahkeme_turu_eslemesi(self):
        beklenen = {"yargitay": "YARGITAYKARARI", "danistay": "DANISTAYKARAR", "istinaf": "ISTINAFHUKUK",
                    "yerel": "YERELHUKUK", "kyb": "KYB", "Yargıtay": "YARGITAYKARARI", " DANIŞTAY ": "DANISTAYKARAR",
                    "İstinaf": "ISTINAFHUKUK"}
        i, t = self.kur(*[arama_yaniti() for _ in beklenen], onbellek=False)
        for sira, (kisa, kaynak) in enumerate(beklenen.items()):
            i.arama("tahliye", kisa)
            self.assertEqual(t.cagrilar[sira][1]["data"]["itemTypeList"], [kaynak], kisa)

    def test_alan_eslemesi(self):
        i, _ = self.kur(arama_yaniti(
            oge("k1"), oge("k2", tur="DANISTAYKARAR", daire="4. Daire", kararTuru="Bozma", kesinlesmeDurumu="KESİN"),
            oge("k3", tur="BILINMEYENTUR"), {"birimAdi": "kimliksiz öğe"}, "sözlük değil", oge("k4", tur="KYB"),
            total=137, start=20), onbellek=False)
        s = i.arama("tahliye", sayfa=3)
        self.assertIsInstance(s, AramaSonucu)
        self.assertEqual([o.kimlik for o in s.ogeler], ["k1", "k2", "k3", "k4"])
        self.assertEqual([o.sunucu_sirasi for o in s.ogeler], [21, 22, 23, 26])
        self.assertEqual([o.mahkeme_turu for o in s.ogeler], ["yargitay", "danistay", None, "kyb"])
        ilk, ikinci = s.ogeler[0], s.ogeler[1]
        self.assertEqual((ilk.mahkeme, ilk.esas_no, ilk.karar_no, ilk.karar_tarihi, ilk.karar_turu, ilk.kesinlesme,
                          ilk.neden), ("3. Hukuk Dairesi", "2099/1", "2099/2", "01.02.2099", None, None, ""))
        self.assertEqual((ikinci.mahkeme, ikinci.karar_turu, ikinci.kesinlesme), ("4. Daire", "Bozma", "KESİN"))
        self.assertEqual((s.toplam_bildirilen, s.sayfa, s.sayfa_boyu, s.siralama, s.onbellekten),
                         (137, 3, 50, "alaka_tarih", False))
        self.assertEqual(s.alinma_zamani, "1970-01-12T13:46:40Z")
        self.assertEqual(i.istek_sayisi, 1)

    def test_start_yoksa_sayfadan_hesaplanir(self):
        i, _ = self.kur(zarf({"emsalKararList": [oge("k1"), oge("k2")], "total": "çok"}), onbellek=False)
        s = i.arama("tahliye", sayfa=4, sayfa_boyu=5)
        self.assertEqual([o.sunucu_sirasi for o in s.ogeler], [16, 17])
        self.assertIsNone(s.toplam_bildirilen)

    def test_bos_sonuc(self):
        for data in ({"emsalKararList": [], "total": 0}, {"emsalKararList": None, "total": 5}, {"total": 0}, {}):
            with self.subTest(data=data):
                i, t = self.kur(zarf(data), arama_yaniti(), onbellek=False)
                s = i.arama("tahliye")
                self.assertEqual(s.ogeler, ())
                i.arama("tahliye")                           # engel yok: sonraki istek ağa gider
                self.assertEqual(len(t.cagrilar), 2)
        i, _ = self.kur(zarf({"emsalKararList": [], "total": 0}), onbellek=False)
        self.assertEqual(i.arama("tahliye").toplam_bildirilen, 0)


class TarihAraligi(Taban):
    def test_alanlar(self):
        i, t = self.kur(*[arama_yaniti() for _ in range(4)], onbellek=False)
        i.arama("tahliye", tarih_bas="01.02.2099", tarih_bit=datetime.date(2099, 2, 28))
        i.arama("tahliye", tarih_bas="2099-01-01")
        i.arama("tahliye", tarih_bit=datetime.datetime(2099, 12, 31, 15, 30))
        i.arama("tahliye")
        d = [c[1]["data"] for c in t.cagrilar]
        self.assertEqual((d[0]["kararTarihiStart"], d[0]["kararTarihiEnd"]),
                         ("2099-01-31T21:00:00.000Z", "2099-02-28T20:59:59.999Z"))
        self.assertEqual(d[1]["kararTarihiStart"], "2098-12-31T21:00:00.000Z")
        self.assertEqual(d[1]["kararTarihiEnd"], "2100-12-31T20:59:59.999Z")          # yalnız başlangıç: açık üst sınır
        self.assertEqual(d[2]["kararTarihiEnd"], "2099-12-31T20:59:59.999Z")
        self.assertEqual(d[2]["kararTarihiStart"], "1899-12-31T21:00:00.000Z")      # yalnız bitiş: açık alt sınır
        self.assertFalse({"kararTarihiStart", "kararTarihiEnd"} & set(d[3]))

    def test_tek_gunluk_aralik(self):
        i, t = self.kur(arama_yaniti(), onbellek=False)
        i.arama("tahliye", tarih_bas="15.03.2099", tarih_bit="15.03.2099")
        d = t.cagrilar[0][1]["data"]
        self.assertEqual((d["kararTarihiStart"], d["kararTarihiEnd"]),
                         ("2099-03-14T21:00:00.000Z", "2099-03-15T20:59:59.999Z"))

    def test_istemci_tarafi_suzme(self):
        yanit = arama_yaniti(oge("once", "31.01.2099"), oge("ilk-gun", "01.02.2099"), oge("son-gun", "28.02.2099"),
                             oge("sonra", "01.03.2099"), oge("tarihsiz", None), oge("bozuk", "tarih yok"))
        i, _ = self.kur(yanit, onbellek=False)
        s = i.arama("tahliye", tarih_bas="01.02.2099", tarih_bit="28.02.2099")
        self.assertEqual([o.kimlik for o in s.ogeler], ["ilk-gun", "son-gun", "tarihsiz", "bozuk"])
        self.assertEqual([o.sunucu_sirasi for o in s.ogeler], [2, 3, 5, 6])

    def test_tek_yonlu_suzme(self):
        ogeler = (oge("a", "31.01.2099"), oge("b", "01.02.2099"), oge("c", "02.02.2099"))
        i, _ = self.kur(arama_yaniti(*ogeler), arama_yaniti(*ogeler), arama_yaniti(*ogeler), onbellek=False)
        self.assertEqual([o.kimlik for o in i.arama("tahliye", tarih_bas="01.02.2099").ogeler], ["b", "c"])
        self.assertEqual([o.kimlik for o in i.arama("tahliye", tarih_bit="01.02.2099").ogeler], ["a", "b"])
        self.assertEqual([o.kimlik for o in i.arama("tahliye").ogeler], ["a", "b", "c"])


class HizSiniri(Taban):
    def test_art_arda_iki_istek(self):
        i, t = self.kur(arama_yaniti(), arama_yaniti(), arama_yaniti())
        i.arama("birinci")
        self.assertEqual(self.saat.uykular, [])
        i.arama("ikinci")
        self.assertEqual(self.saat.uykular, [4.0])               # Bedesten: kaynak aralığı 4 sn (ag.KAYNAK_ARALIGI)
        self.saat.t += 0.5
        i.arama("üçüncü")
        self.assertEqual(self.saat.uykular, [4.0, 3.5])
        self.assertEqual((len(t.cagrilar), i.istek_sayisi), (3, 3))

    def test_yeterince_beklenmisse_uyku_yok(self):
        i, _ = self.kur(arama_yaniti(), arama_yaniti())
        i.arama("birinci")
        self.saat.t += 4.0
        i.arama("ikinci")
        self.assertEqual(self.saat.uykular, [])

    def test_bekleme_alt_siniri(self):
        for verilen, gercek in ((0.2, 4.0), (0, 4.0), (-5, 4.0), (1.0, 4.0), (5, 5.0), (2.5, 4.0)):
            with self.subTest(verilen=verilen):
                saat = SahteSaat()
                t = SahteTasiyici(arama_yaniti(), arama_yaniti())
                i = BedestenIstemcisi(None, bekleme=verilen, tasiyici=t, saat=saat.simdi, uyu=saat.uyu)
                self.assertEqual(i.bekleme, gercek)
                i.arama("birinci")
                i.arama("ikinci")
                self.assertEqual(saat.uykular, [gercek])
        self.assertEqual(BedestenIstemcisi(None).bekleme, 4.0)
        self.assertEqual(BedestenIstemcisi(None)._erisim_emsal.bekleme, 4.0)

    def test_bekleme_sayi_degilse(self):
        for kotu in ("2", None, True, float("nan"), float("inf"), [2]):
            with self.subTest(kotu=kotu), self.assertRaises(ValueError):
                BedestenIstemcisi(None, bekleme=kotu)

    def test_iki_ayri_istemci_ayni_klasor(self):
        i1, t1 = self.kur(arama_yaniti())
        i2, t2 = self.kur(arama_yaniti())
        i1.arama("birinci")
        self.saat.t += 0.25
        i2.arama("ikinci")
        self.assertEqual(self.saat.uykular, [3.75])
        self.assertEqual((len(t1.cagrilar), len(t2.cagrilar)), (1, 1))

    def test_onbellek_kullan_kapaliyken_de_durum_paylasilir(self):
        i1, _ = self.kur(arama_yaniti(), onbellek_kullan=False)
        i2, _ = self.kur(arama_yaniti(), onbellek_kullan=False)
        i1.arama("birinci")
        i2.arama("ikinci")
        self.assertEqual(self.saat.uykular, [4.0])

    def test_onbelleksiz_istemciler_bagimsiz(self):
        i1, _ = self.kur(arama_yaniti(), onbellek=False)
        i2, _ = self.kur(arama_yaniti(), onbellek=False)
        i1.arama("birinci")
        i2.arama("ikinci")
        self.assertEqual(self.saat.uykular, [])

    def test_son_istek_zamani_gondermeden_once_yazilir(self):
        gorulen = []
        depo = Onbellek(self.kok, saat=self.saat.simdi)

        def tasiyici(url, govde, basliklar, zaman_asimi):
            gorulen.append(depo.durum_oku("son_istek"))
            raise AgHatasi("ağ hatası: bağlantı kurulamadı")

        i = BedestenIstemcisi(depo, tasiyici=tasiyici, saat=self.saat.simdi, uyu=self.saat.uyu)
        with self.assertRaises(AgHatasi):
            i.arama("tahliye")
        self.assertEqual(gorulen, [{"zaman": 1_000_000.0}])

    def test_ileri_saatli_kayit_beklemeyi_uzatmaz(self):
        Onbellek(self.kok).durum_yaz("son_istek", {"zaman": self.saat.t + 9999})
        i, _ = self.kur(arama_yaniti())
        i.arama("tahliye")
        self.assertEqual(self.saat.uykular, [4.0])


class OnbellekDavranisi(Taban):
    def test_ayni_arama_ikinci_kez_aga_gitmez(self):
        i, t = self.kur(arama_yaniti(oge("k1"), oge("k2", "03.02.2099"), total=2), arama_yaniti(oge("k9")))
        ilk = i.arama("kira tespiti", "yargitay")
        ikinci = i.arama("  kira tespiti ", ["yargitay"])
        self.assertEqual(len(t.cagrilar), 1)
        self.assertEqual(i.istek_sayisi, 1)
        self.assertFalse(ilk.onbellekten)
        self.assertTrue(ikinci.onbellekten)
        self.assertEqual((ikinci.ogeler, ikinci.toplam_bildirilen, ikinci.alinma_zamani),
                         (ilk.ogeler, ilk.toplam_bildirilen, ilk.alinma_zamani))
        self.assertEqual(self.saat.uykular, [])
        i.arama("kira tespiti", "yargitay", sayfa=2)         # farklı sayfa: farklı anahtar
        self.assertEqual(len(t.cagrilar), 2)

    def test_arama_omru(self):
        i, t = self.kur(arama_yaniti(oge("k1")), arama_yaniti(oge("k2")))
        i.arama("tahliye")
        self.saat.t += OMUR_ARAMA - 1
        self.assertTrue(i.arama("tahliye").onbellekten)
        self.saat.t += 2
        s = i.arama("tahliye")
        self.assertFalse(s.onbellekten)
        self.assertEqual([o.kimlik for o in s.ogeler], ["k2"])
        self.assertEqual(len(t.cagrilar), 2)

    def test_karar_metni_uzun_omurlu(self):
        i, t = self.kur(karar_yaniti("<p>uydurma metin</p>"), karar_yaniti("<p>yeni metin</p>"))
        ilk = i.getir("k1")
        self.saat.t += OMUR_KARAR - 10
        ikinci = i.getir("k1")
        self.assertEqual(len(t.cagrilar), 1)
        self.assertEqual((ilk.onbellekten, ikinci.onbellekten), (False, True))
        self.assertEqual((ikinci.metin, ikinci.mime, ikinci.alinma_zamani), ("uydurma metin", "text/html",
                                                                             ilk.alinma_zamani))
        self.saat.t += 20
        self.assertEqual(i.getir("k1").metin, "yeni metin")
        self.assertEqual(len(t.cagrilar), 2)

    def test_baska_istemci_nesnesi_onbellegi_gorur(self):
        i1, _ = self.kur(arama_yaniti(oge("k1")))
        i2, t2 = self.kur()
        i1.arama("tahliye")
        self.assertTrue(i2.arama("tahliye").onbellekten)
        self.assertEqual(t2.cagrilar, [])

    def test_sorgu_metni_diskte_duz_gecmez(self):
        sorgu, daire = "benzersizsorgudizgisi zilyetlik", "Uydurmadaireadi Kurulu"
        i, _ = self.kur(arama_yaniti(oge("k1"), oge("k2")), karar_yaniti("<p>uydurma metin</p>"))
        i.arama(sorgu, daire=daire, esas="2099/31")
        i.getir("k1")
        dosyalar = [p for p in self.kok.rglob("*") if p.is_file()]
        self.assertGreaterEqual(len(dosyalar), 5)             # arama, 2 künye, karar, son_istek
        yasak = [sorgu, "benzersizsorgudizgisi", "zilyetlik", daire, "Uydurmadaireadi", "2099/31", "phrase"]
        for p in dosyalar:
            goreli = p.relative_to(self.kok).as_posix()
            icerik = p.read_text(encoding="utf-8")
            for parca in yasak:
                self.assertNotIn(parca.lower(), goreli.lower())
                self.assertNotIn(parca.lower(), icerik.lower(), goreli)
            if p.parent.name != "durum":
                self.assertRegex(p.name, r"^[0-9a-f]{64}\.json$")
        self.assertEqual({p.parent.name for p in dosyalar}, {"arama", "kunye", "kunyeno", "karar", "durum"})

    def test_onbellek_kullan_false(self):
        i, t = self.kur(arama_yaniti(oge("k1")), arama_yaniti(oge("k1")), karar_yaniti("<p>a</p>"),
                        karar_yaniti("<p>a</p>"), onbellek_kullan=False)
        self.assertFalse(i.arama("tahliye").onbellekten)
        self.assertFalse(i.arama("tahliye").onbellekten)
        self.assertFalse(i.getir("k1").onbellekten)
        self.assertFalse(i.getir("k1").onbellekten)
        self.assertEqual((len(t.cagrilar), i.istek_sayisi), (4, 4))
        self.assertEqual(self.saat.uykular, [4.0, 4.0, 4.0])
        self.assertEqual({p.parent.name for p in self.kok.rglob("*.json")}, {"durum"})

    def test_onbellek_kullan_false_var_olan_girdiyi_okumaz(self):
        i1, _ = self.kur(arama_yaniti(oge("k1")))
        i1.arama("tahliye")
        i2, t2 = self.kur(arama_yaniti(oge("k2")), onbellek_kullan=False)
        self.assertEqual([o.kimlik for o in i2.arama("tahliye").ogeler], ["k2"])
        self.assertEqual(len(t2.cagrilar), 1)

    def test_onbelleksiz_her_seferinde_aga_gider(self):
        i, t = self.kur(arama_yaniti(), arama_yaniti(), onbellek=False)
        i.arama("tahliye")
        i.arama("tahliye")
        self.assertEqual(len(t.cagrilar), 2)
        self.assertFalse(self.kok.exists())

    def test_bozuk_onbellek_girdisi_yok_sayilir(self):
        i, t = self.kur(arama_yaniti(oge("k1")), arama_yaniti(oge("k1")))
        i.arama("tahliye")
        (dosya,) = (self.kok / "arama").glob("*.json")
        dosya.write_text(json.dumps({"zaman": self.saat.t, "veri": {"ogeler": [{"yanlis": 1}]}}), encoding="utf-8")
        self.assertFalse(i.arama("tahliye").onbellekten)
        self.assertEqual(len(t.cagrilar), 2)


HTML_GOVDE = b"<!DOCTYPE html><html><body>Robot olmadiginizi dogrulayin</body></html>"
ENGEL_DURUMLARI = {
    "403": ((403, {}, b"Forbidden"), "erişim reddedildi", 403, 300),
    "401": ((401, {}, b""), "erişim reddedildi", 401, 300),
    "429-retry-after": ((429, {"Retry-After": "1200"}, b"bir dakika bekleyiniz"), "çok fazla istek", 429, 1200),
    "429-kucuk-harf-baslik": ((429, {"retry-after": " 1200 "}, b""), "çok fazla istek", 429, 1200),
    "429-basliksiz": ((429, {}, b""), "çok fazla istek", 429, 120),
    "429-kisa-sure": ((429, {"Retry-After": "60"}, b""), "çok fazla istek", 429, 60),
    "429-tarih-bicimi": ((429, {"Retry-After": "Wed, 21 Oct 2099 07:28:00 GMT"}, b""), "çok fazla istek", 429, 86400),
    "429-asiri-sure": ((429, {"Retry-After": "999999"}, b""), "çok fazla istek", 429, 86400),
    "500": ((500, {}, b"hata"), "sunucu hatası (geçici olabilir)", 500, 60),
    "503": ((503, JSON_BASLIK, b"{}"), "sunucu hatası (geçici olabilir)", 503, 60),
    "302": ((302, {"Location": "https://ornek.test/giris"}, b""), "beklenmeyen yönlendirme", 302, 300),
    "404": ((404, {}, b""), "beklenmeyen HTTP durumu", 404, 300),
    "204": ((204, {}, b""), "beklenmeyen HTTP durumu", 204, 300),
    "html-govde": ((200, JSON_BASLIK, b"\n  " + HTML_GOVDE), "JSON yerine HTML yanıt", 200, 300),
    "html-baslik": ((200, {"content-type": "text/HTML; charset=utf-8"}, b"{}"), "JSON yerine HTML yanıt", 200, 300),
    "html-captcha-kutusu": ((200, {"content-type": "text/html"}, b'<html><div class="g-recaptcha" data-sitekey="x">'
                            b'</div></html>'), "doğrulama gerekiyor", 200, 300),
    "bozuk-json": ((200, JSON_BASLIK, b'{"data": {"emsalKararList": ['), "JSON olmayan ya da bozuk yanıt", 200, 300),
    "bos-govde": ((200, JSON_BASLIK, b""), "JSON olmayan ya da bozuk yanıt", 200, 300),
    "utf8-degil": ((200, JSON_BASLIK, b'{"data": "\xff\xfe"}'), "JSON olmayan ya da bozuk yanıt", 200, 300),
    "kok-liste": ((200, JSON_BASLIK, b'[{"data": {}}]'), "JSON olmayan ya da bozuk yanıt", 200, 300),
    "metadata-yok": ((200, JSON_BASLIK, b'{"data": {"emsalKararList": [], "total": 0}}'),
                     "JSON olmayan ya da bozuk yanıt", 200, 300),
    "captcha": (zarf(None, {"FMTY": "ERROR", "FMC": "ADALET_RUNTIME_EXCEPTION", "FMTE": "DisplayCaptcha"}),
                "doğrulama gerekiyor", 200, 300),
    "recaptcha-alani": (zarf(None, {"FMTY": "ERROR", "FMC": "X", "FMTE": "", "reCaptchaTimeout": True}),
                        "doğrulama gerekiyor", 200, 300),
    "data-sozluk-degil": (zarf(["liste"]), "beklenmeyen yanıt şeması", 200, 300),
    "data-yok": (zarf(None), "beklenmeyen yanıt şeması", 200, 300),
    "liste-sozluk": (zarf({"emsalKararList": {"0": {}}, "total": 1}), "beklenmeyen yanıt şeması", 200, 300),
    "liste-yok-toplam-var": (zarf({"total": 12}), "beklenmeyen yanıt şeması", 200, 300),
}


class HataYollari(Taban):
    def test_engel_durumlari(self):
        for ad, (yanit, neden, kod, bekle) in ENGEL_DURUMLARI.items():
            with self.subTest(ad=ad), tempfile.TemporaryDirectory() as gecici:
                self.kok, self.saat = Path(gecici) / "o", SahteSaat()
                # 429: Erisim Retry-After (yoksa 120, en çok 300) bekleyip bir kez yineler; ikinci yanıt da 429
                yanitlar = (yanit, yanit) if kod == 429 else (yanit,)
                bekleme = [float(min(300, bekle))] if kod == 429 else []
                n = len(yanitlar)
                i, t = self.kur(*yanitlar)
                with self.assertRaises(ErisimSiniriHatasi) as c:
                    i.arama("tahliye")
                self.assertIn(neden, c.exception.neden)
                self.assertEqual((c.exception.durum_kodu, c.exception.bekle_sn), (kod, bekle))
                self.assertIn("ikinci 429: kaynak ERİŞİLEMEDİ" if kod == 429 else "istek yinelenmedi",
                              str(c.exception))
                self.assertEqual((len(t.cagrilar), i.istek_sayisi), (n, n))      # 429 dışında TEK istek, yineleme yok
                self.assertEqual(self.saat.uykular, bekleme)
                t0 = 1_000_000.0 + sum(bekleme)
                # Sonraki çağrılar (arama ve getir) ağa gitmeden aynı tür hatayı verir.
                ilerle = min(100, bekle // 2)
                self.saat.t += ilerle
                for cagri in (lambda: i.arama("başka sorgu"), lambda: i.getir("k1")):
                    with self.assertRaises(ErisimSiniriHatasi) as c2:
                        cagri()
                    self.assertIn("kaynak geçici olarak kapalı (önceki engel: " + neden, c2.exception.neden)
                    self.assertEqual(c2.exception.bekle_sn, bekle - ilerle)
                self.assertEqual((len(t.cagrilar), i.istek_sayisi), (n, n))
                # Engel, aynı klasörü kullanan yeni istemci nesnesinde de geçerlidir.
                i2, t2 = self.kur(arama_yaniti())
                with self.assertRaises(ErisimSiniriHatasi):
                    i2.arama("tahliye")
                self.assertEqual(t2.cagrilar, [])
                kayit = json.loads((self.kok / "durum" / "engel.json").read_text(encoding="utf-8"))
                self.assertEqual((kayit["bitis"], kayit["kod"]), (t0 + bekle, kod))
                self.assertIn(neden, kayit["neden"])
                # Süre dolunca istek yeniden atılabilir.
                self.saat.t += bekle - ilerle
                self.assertEqual(i2.arama("tahliye").ogeler, ())
                self.assertEqual(len(t2.cagrilar), 1)

    def test_kalan_sure_yukari_yuvarlanir(self):
        i, _ = self.kur((403, {}, b""))
        with self.assertRaises(ErisimSiniriHatasi):
            i.arama("tahliye")
        self.saat.t += 299.4
        with self.assertRaises(ErisimSiniriHatasi) as c:
            i.arama("tahliye")
        self.assertEqual(c.exception.bekle_sn, 1)

    def test_engel_bellekte_onbelleksiz(self):
        i, t = self.kur((429, {}, b""), (429, {}, b""), arama_yaniti(), onbellek=False)   # 429: bir yineleme
        with self.assertRaises(ErisimSiniriHatasi):
            i.arama("tahliye")
        with self.assertRaises(ErisimSiniriHatasi):
            i.arama("tahliye")
        self.assertEqual(len(t.cagrilar), 2)
        self.saat.t += 900
        i.arama("tahliye")
        self.assertEqual(len(t.cagrilar), 3)

    def test_engel_onbellek_isabetini_engellemez(self):
        i, t = self.kur(arama_yaniti(oge("k1")), (403, {}, b""))
        i.arama("tahliye")
        with self.assertRaises(ErisimSiniriHatasi):
            i.arama("başka")
        self.assertTrue(i.arama("tahliye").onbellekten)
        self.assertEqual(len(t.cagrilar), 2)

    def test_kaynak_hatasi_engel_koymaz(self):
        hata = zarf(None, {"FMTY": "ERROR", "FMC": "UYDURMA_KOD", "FMTE": "işlem   başarısız\n" + "x" * 300})
        i, t = self.kur(hata, arama_yaniti(oge("k1")))
        with self.assertRaises(KaynakHatasi) as c:
            i.arama("tahliye")
        self.assertNotIsInstance(c.exception, ErisimSiniriHatasi)
        self.assertTrue(str(c.exception).startswith("kaynak hata döndürdü: UYDURMA_KOD (işlem başarısız x"))
        self.assertLessEqual(len(str(c.exception)), len("kaynak hata döndürdü: UYDURMA_KOD ()") + 120)
        self.assertEqual(len(t.cagrilar), 1)
        self.assertFalse((self.kok / "durum" / "engel.json").exists())
        self.assertEqual([o.kimlik for o in i.arama("tahliye").ogeler], ["k1"])      # sonraki istek ağa gider
        self.assertEqual(len(t.cagrilar), 2)

    def test_metadata_sozluk_degil_captcha_yok(self):
        i, t = self.kur(zarf({}, ["beklenmeyen"]), arama_yaniti())
        with self.assertRaises(KaynakHatasi):
            i.arama("tahliye")
        i.arama("tahliye")
        self.assertEqual(len(t.cagrilar), 2)

    def test_ag_hatasi_yineleme_ve_engel_yok(self):
        i, t = self.kur(*iki_zaman_asimi("ağ hatası: zaman aşımı"), arama_yaniti(oge("k1")))
        with self.assertRaises(AgHatasi):
            i.arama("tahliye")
        self.assertEqual((len(t.cagrilar), i.istek_sayisi), (2, 2))             # zaman aşımı: bir yeniden deneme
        self.assertFalse((self.kok / "durum" / "engel.json").exists())
        with self.assertRaises(AgHatasi):                  # aynı arama hemen yeniden atılmaz
            i.arama("tahliye")
        self.assertEqual(len(t.cagrilar), 2)
        self.assertEqual([o.kimlik for o in i.arama("kira").ogeler], ["k1"])   # bağımsız arama serbest
        self.assertEqual(len(t.cagrilar), 3)
        self.assertEqual(self.saat.uykular, [4.0, 4.0])           # hız sınırı ağ hatasından sonra da geçerli

    def test_basarili_yanitta_captcha_sozcugu_yanlis_pozitif_degil(self):
        i, t = self.kur(arama_yaniti(oge("k1", daire="Captcha Uyuşmazlıkları Dairesi")),
                        karar_yaniti("<p>Bu metinde captcha ve reCAPTCHA sözcükleri geçer.</p>"), arama_yaniti())
        self.assertEqual(i.arama("tahliye").ogeler[0].mahkeme, "Captcha Uyuşmazlıkları Dairesi")
        self.assertIn("captcha", i.getir("k1").metin)
        i.arama("başka")
        self.assertEqual(len(t.cagrilar), 3)


class SorguReddi(Taban):
    def reddedilir(self, cagri, *parcalar):
        i, t = self.kur()
        with self.assertRaises(SorguReddedildi) as c:
            cagri(i)
        self.assertEqual(t.cagrilar, [])
        self.assertEqual(i.istek_sayisi, 0)
        self.assertFalse(self.kok.exists())                  # durum dosyası da yazılmaz
        for parca in parcalar:
            self.assertIn(parca, str(c.exception))
        return str(c.exception)

    def test_normal_sorgular_reddedilmez(self):
        normaller = ["kira tespiti", "2099/1", "2099/1 sayılı ilam kira tespiti", "01.02.2099 tarihli karar",
                     "2099-02-01", "TBK m.344 kira bedelinin belirlenmesi", "6100 sayılı Kanun 107. madde",
                     '"belirsiz alacak" +faiz -tahkim', "3. Hukuk Dairesi 2099/12345", "1234567890 sıra",
                     "İİK 67 itirazın iptali %20 icra inkâr tazminatı", "TR ve AB mevzuatı", "ölçülülük"]
        i, t = self.kur(*[arama_yaniti() for _ in normaller], onbellek=False)
        for sorgu in normaller:
            i.arama(sorgu)
        self.assertEqual([c[1]["data"]["phrase"] for c in t.cagrilar], [bedesten_sorgusu(s) for s in normaller])
        self.assertEqual(t.cagrilar[0][1]["data"]["phrase"], "+kira +tespiti")

    def test_sorgu_kalip_denetimi_yok(self):
        # Sorgu denetimi yok: telefon, adres, 11 hane, e-posta/IBAN biçimli sorgu olduğu gibi gider.
        serbest = ["kira 0555 000 00 00", "Örnek Mahallesi Deneme Sokak No: 0", "karar " + "1" * 11,
                   "birisi" + "@" + "ornek.test", "TR" + "0" * 24]
        i, t = self.kur(*[arama_yaniti() for _ in range(len(serbest) + 1)], onbellek=False)
        for sorgu in serbest:
            i.arama(sorgu)
        i.arama("tahliye", daire="Daire 0555 000 00 00")             # daire adı da denetlenmez
        self.assertEqual([c[1]["data"]["phrase"] for c in t.cagrilar],
                         [bedesten_sorgusu(s) for s in serbest] + ["tahliye"])

    def test_sorgu_reddi_valueerror_alt_sinifidir(self):
        i, _ = self.kur()
        with self.assertRaises(ValueError):
            i.arama(None)
        self.assertTrue(issubclass(SorguReddedildi, ValueError))

    def test_bos_ve_uzun_sorgu(self):
        self.reddedilir(lambda i: i.arama(""), "sorgu boş")
        self.reddedilir(lambda i: i.arama("   \n "), "sorgu boş")
        self.reddedilir(lambda i: i.arama(None), "sorgu boş")
        self.reddedilir(lambda i: i.arama("", daire="3. Hukuk Dairesi"), "sorgu boş")
        self.reddedilir(lambda i: i.arama("a" * 501), "çok uzun")
        self.reddedilir(lambda i: i.arama(42), "metin olmalı")
        i, t = self.kur(arama_yaniti())
        i.arama("a" * 500)
        self.assertEqual(len(t.cagrilar), 1)

    def test_mahkeme_turu(self):
        # AYM türleri Bedesten istemcisinde aranmaz; birleşik arama (karar.arama) AYM istemcisine yönlendirir.
        for aym in ("aym", "AYM", "anayasa", "Anayasa Mahkemesi", "aym_norm", "norm", "bireysel"):
            self.reddedilir(lambda i: i.arama("tahliye", aym), "AYM istemcisiyle aranır")
        ileti = self.reddedilir(lambda i: i.arama("tahliye", "sayistay"), "bilinmeyen mahkeme türü")
        for gecerli in ("yargitay", "danistay", "istinaf", "yerel", "kyb", "aym_bb", "aym_norm", "emsal"):
            self.assertIn(gecerli, ileti)
        self.reddedilir(lambda i: i.arama("tahliye", []), "en az bir mahkeme türü")
        self.reddedilir(lambda i: i.arama("tahliye", [1]), "geçerli türler")
        self.reddedilir(lambda i: i.arama("tahliye", 7), "mahkeme türü")

    def test_karisik_tur_ve_takma_ad(self):
        i, t = self.kur(arama_yaniti(), arama_yaniti(), onbellek=False)
        i.arama("tahliye", ["yargitay", "aym"])               # karışık listede Bedesten türleri aranır
        i.arama("tahliye", "emsal")                           # takma ad: istinaf + yerel
        self.assertEqual([c[1]["data"]["itemTypeList"] for c in t.cagrilar],
                         [["YARGITAYKARARI"], ["ISTINAFHUKUK", "YERELHUKUK"]])

    def test_tarih(self):
        for kotu in ("31.02.2099", "2099-13-01", "dün", "01/02/2099", "", 20990201, "01.02.99"):
            with self.subTest(kotu=kotu):
                self.reddedilir(lambda i: i.arama("tahliye", tarih_bas=kotu), "başlangıç tarihi geçersiz")
                self.reddedilir(lambda i: i.arama("tahliye", tarih_bit=kotu), "bitiş tarihi geçersiz")
        self.reddedilir(lambda i: i.arama("tahliye", tarih_bas="02.02.2099", tarih_bit="01.02.2099"),
                        "başlangıç tarihi bitiş tarihinden sonra olamaz")
        self.reddedilir(lambda i: i.arama("tahliye", tarih_bas=datetime.date.min), "başlangıç tarihi geçersiz")

    def test_sayfa_ve_sayfa_boyu(self):
        for kotu in (0, -1, 1.0, "1", None, True):
            with self.subTest(sayfa=kotu):
                self.reddedilir(lambda i: i.arama("tahliye", sayfa=kotu), "sayfa 1 ya da daha büyük")
        for kotu in (0, 101, -3, 10.0, "10", None, True):
            with self.subTest(sayfa_boyu=kotu):
                self.reddedilir(lambda i: i.arama("tahliye", sayfa_boyu=kotu), "sayfa boyu 1 ile 100 arasında")
        i, t = self.kur(arama_yaniti(), arama_yaniti(), onbellek=False)
        i.arama("tahliye", sayfa=999, sayfa_boyu=1)
        i.arama("tahliye", sayfa_boyu=100)                    # Bedesten üst sınırı (canlı: 500 reddedildi)
        self.assertEqual([(c[1]["data"]["pageNumber"], c[1]["data"]["pageSize"]) for c in t.cagrilar],
                         [(999, 1), (1, 100)])

    def test_harf_rakam_yoksa_istek_atilmaz(self):
        for kotu in ("!!!", " ,;. ", "+-\"\"", "…"):
            with self.subTest(kotu=kotu):
                self.reddedilir(lambda i: i.arama(kotu), "harf ya da rakam yok")

    def test_siralama_esas_karar(self):
        self.reddedilir(lambda i: i.arama("tahliye", siralama="rastgele"), "sıralama")
        for kotu in ("2099", "99/1", "2099/", "2099-1", "2099/1a", 20991, "2099/1 sayılı"):
            with self.subTest(kotu=kotu):
                self.reddedilir(lambda i: i.arama("tahliye", esas=kotu), "esas numarası YYYY/N")
                self.reddedilir(lambda i: i.arama("tahliye", karar=kotu), "karar numarası YYYY/N")

    def test_gecersiz_kimlik(self):
        for kotu in ("", "a b", "../x", "k1\n", "k" * 65, "ığ", None, 12, "k1?x=1"):
            with self.subTest(kotu=kotu):
                self.reddedilir(lambda i: i.getir(kotu), "karar kimliği geçersiz")


UYDURMA_HTML = (
    "<html><head><meta charset='utf-8'><title>sekme başlığı</title><style>p { margin: 0 }</style></head><body>"
    "<h1>UYDURMA  MAHKEME KARARI</h1>"
    "<div>3. Hukuk Dairesi | 2099/1 | 2099/2 | 01.02.2099</div>"
    "<script>window.gizli = 'betik içeriği';</script>"
    "<p>Birinci   paragraf;&nbsp;taraflar &amp; talepler\n   özetlenir.</p>"
    "<p>İkinci paragraf.<br>Alt satır.</p>"
    "</body></html>")


class Getir(Taban):
    def test_base64_html_temiz_metin(self):
        i, t = self.kur(karar_yaniti(UYDURMA_HTML))
        k = i.getir("sahte-1")
        self.assertIsInstance(k, KararMetni)
        self.assertEqual(k.metin, "UYDURMA MAHKEME KARARI\n\n3. Hukuk Dairesi | 2099/1 | 2099/2 | 01.02.2099\n\n"
                                  "Birinci paragraf; taraflar & talepler özetlenir.\n\nİkinci paragraf.\nAlt satır.")
        for atilan in ("betik", "sekme", "margin", "<", " "):
            self.assertNotIn(atilan, k.metin)
        self.assertEqual((k.kimlik, k.mime, k.neden, k.onbellekten, k.alinma_zamani),
                         ("sahte-1", "text/html", "", False, "1970-01-12T13:46:40Z"))
        self.assertEqual(t.cagrilar[0][1]["data"], {"documentId": "sahte-1"})
        self.assertNotIn("paging", t.cagrilar[0][1])

    def test_mime_yoksa_html_sayilir(self):
        kod = base64.b64encode("<p>metin</p>".encode()).decode()
        i, _ = self.kur(zarf({"content": kod}), zarf({"content": kod, "mimeType": "application/xhtml+xml"}))
        self.assertEqual(i.getir("k1").metin, "metin")
        self.assertEqual(i.getir("k2").metin, "metin")

    def test_bozuk_base64(self):
        utf8_degil = base64.b64encode(b"\xff\xfe\xfd").decode()
        for bozuk in ("!!! bu base64 değil !!!", utf8_degil):
            with self.subTest(bozuk=bozuk), tempfile.TemporaryDirectory() as gecici:
                self.kok = Path(gecici) / "o"
                i, t = self.kur(zarf({"content": bozuk, "mimeType": "text/html"}))
                with self.assertRaises(ErisimSiniriHatasi) as c:
                    i.getir("k1")
                self.assertEqual(c.exception.neden, "bozuk yanıt: karar içeriği çözülemedi")
                with self.assertRaises(ErisimSiniriHatasi):
                    i.getir("k1")
                self.assertEqual(len(t.cagrilar), 1)
                self.assertFalse((self.kok / "karar").exists())

    def test_icerik_yok_engel_koymaz_onbellege_yazilmaz(self):
        for data in ({}, {"content": None}, {"content": ""}, {"content": "  \n"}):
            with self.subTest(data=data), tempfile.TemporaryDirectory() as gecici:
                self.kok = Path(gecici) / "o"
                i, t = self.kur(zarf(dict(data, mimeType="text/html")), arama_yaniti(), karar_yaniti(UYDURMA_HTML))
                k = i.getir("k1")
                self.assertEqual((k.metin, k.neden, k.onbellekten), (None, "kaynak karar içeriği döndürmedi", False))
                i.arama("tahliye")                           # engel yok: sonraki istek ağa gider
                self.assertEqual(len(t.cagrilar), 2)
                self.assertIsNotNone(i.getir("k1").metin)    # önbelleğe yazılmadı: yeniden sorulur
                self.assertEqual(len(t.cagrilar), 3)

    def test_icerik_yanlis_turde_ise_engel(self):
        for data in ({"content": 5}, {"content": ["x"]}, {"content": {"a": 1}}):
            with self.subTest(data=data), tempfile.TemporaryDirectory() as gecici:
                self.kok = Path(gecici) / "o"
                i, t = self.kur(zarf(dict(data, mimeType="text/html")))
                with self.assertRaises(ErisimSiniriHatasi) as c:
                    i.getir("k1")
                self.assertEqual(c.exception.neden, "beklenmeyen yanıt şeması")
                with self.assertRaises(ErisimSiniriHatasi):
                    i.arama("tahliye")
                self.assertEqual(len(t.cagrilar), 1)

    def test_pdf_mime_sahte_cikarici_ile_metne_cevrilir(self):
        alinan = []

        def cikarici(ham):
            alinan.append(ham)
            return "  UYDURMA PDF KARARI  \n\n\n\nikinci   satır "

        i, t = self.kur(zarf({"content": base64.b64encode(b"%PDF-1.4 uydurma").decode(), "mimeType": "application/pdf"}),
                        arama_yaniti(), pdf_cikarici=cikarici)
        k = i.getir("k1")
        self.assertEqual(alinan, [b"%PDF-1.4 uydurma"])
        self.assertEqual((k.metin, k.neden, k.mime), ("UYDURMA PDF KARARI\n\nikinci satır", "", "application/pdf"))
        ikinci = i.getir("k1")                               # çevrilen metin önbelleğe yazılır
        self.assertEqual((ikinci.metin, ikinci.onbellekten), (k.metin, True))
        self.assertEqual(len(t.cagrilar), 1)

    def test_pdf_cevrilemezse_neden_ve_onbellege_yazilmaz(self):
        def bozuk(ham):
            raise ValueError("bozuk xref")

        for ham, cikarici, parca in ((b"%PDF-1.4 x", bozuk, "PDF metne çevrilemedi (ValueError)"),
                                     (b"%PDF-1.4 x", lambda h: "  \n ", "PDF'ten metin çıkmadı"),
                                     (b"<html>pdf degil", lambda h: "metin", "imzayla başlamıyor"),
                                     (b"%PDF-1.4 x", lambda h: None, "beklenmeyen çıktı")):
            with self.subTest(parca=parca):
                self.kok = self.kok.parent / f"onbellek-{len(parca)}"
                yanit = zarf({"content": base64.b64encode(ham).decode(), "mimeType": "application/pdf"})
                i, t = self.kur(yanit, yanit, arama_yaniti(), onbellek=True, pdf_cikarici=cikarici)
                k = i.getir("k1")
                self.assertIsNone(k.metin)
                self.assertIn(parca, k.neden)
                self.assertNotIn("bozuk xref", k.neden)       # ayrıntı yazılmaz
                i.getir("k1")                                 # önbellekte yok: yeniden istek
                self.assertEqual(len(t.cagrilar), 2)
                i.arama("tahliye")                            # engel konmadı
                self.assertEqual(len(t.cagrilar), 3)

    def test_desteklenmeyen_mime(self):
        i, t = self.kur(zarf({"content": base64.b64encode(b"uydurma").decode(), "mimeType": "application/msword"}),
                        arama_yaniti())
        k = i.getir("k1")
        self.assertIsNone(k.metin)
        self.assertEqual((k.neden, k.mime), ("metin türü desteklenmiyor: application/msword", "application/msword"))
        ikinci = i.getir("k1")                               # metin None olan sonuç da önbelleğe yazılır
        self.assertEqual((ikinci.metin, ikinci.neden, ikinci.onbellekten), (None, k.neden, True))
        self.assertEqual(len(t.cagrilar), 1)
        i.arama("tahliye")                                   # engel yok
        self.assertEqual(len(t.cagrilar), 2)

    def test_bos_metin(self):
        i, t = self.kur(karar_yaniti("<html><head><title>x</title></head><body><script>1</script> &nbsp; </body></html>"))
        k = i.getir("k1")
        self.assertEqual((k.metin, k.neden), (None, "karar metni boş"))
        self.assertTrue(i.getir("k1").onbellekten)
        self.assertEqual(len(t.cagrilar), 1)


class KunyeOnbellegi(Taban):
    def test_aramadan_sonra_dolu(self):
        i, t = self.kur(arama_yaniti(oge("k1"), oge("k2", "05.06.2099", tur="ISTINAFHUKUK", daire="1. Hukuk Dairesi")))
        self.assertIsNone(i.kunye("k1"))
        i.arama("tahliye")
        self.assertEqual(i.kunye("k1"), Kunye("3. Hukuk Dairesi", "2099/1", "2099/2", "01.02.2099", "yargitay"))
        self.assertEqual(i.kunye("k2"), Kunye("1. Hukuk Dairesi", "2099/1", "2099/2", "05.06.2099", "istinaf"))
        self.assertIsNone(i.kunye("bilinmeyen"))
        self.assertIsNone(i.kunye(None))
        self.assertEqual(len(t.cagrilar), 1)                 # kunye() ağa gitmez
        yeni, t2 = self.kur()                                # aynı klasör, yeni nesne: diskten okur
        self.assertEqual(yeni.kunye("k1"), i.kunye("k1"))
        self.assertEqual(t2.cagrilar, [])
        self.assertEqual(len(list((self.kok / "kunye").glob("*.json"))), 2)

    def test_onbelleksiz_bellekten(self):
        i, _ = self.kur(arama_yaniti(oge("k1")), onbellek=False)
        i.arama("tahliye")
        self.assertEqual(i.kunye("k1").esas_no, "2099/1")
        self.assertIsNone(i.kunye("k2"))

    def test_onbellek_isabetinden_sonra_da_dolu(self):
        i1, _ = self.kur(arama_yaniti(oge("k1")))
        i1.arama("tahliye")
        for dosya in (self.kok / "kunye").glob("*.json"):
            dosya.unlink()
        i2, _ = self.kur()
        self.assertIsNone(i2.kunye("k1"))
        self.assertTrue(i2.arama("tahliye").onbellekten)
        self.assertEqual(i2.kunye("k1").karar_no, "2099/2")


class SahteYanit:
    def __init__(self, durum, basliklar, govde):
        self.status, self.headers, self._govde = durum, basliklar, govde

    def read(self, n=-1):
        return self._govde

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class SahteAcici:
    def __init__(self, sonuc):
        self.sonuc, self.istekler = sonuc, []

    def open(self, istek, timeout=None):
        self.istekler.append((istek, timeout))
        if isinstance(self.sonuc, BaseException):
            raise self.sonuc
        return self.sonuc


def basliklar(**alanlar):
    m = email.message.Message()
    for ad, deger in alanlar.items():
        m[ad.replace("_", "-")] = deger
    return m


class VarsayilanTasiyici(unittest.TestCase):
    URL = "https://bedesten.adalet.gov.tr/emsal-karar/searchDocuments"

    def cagir(self, sonuc):
        acici = SahteAcici(sonuc)
        with mock.patch.object(ist, "_acici", return_value=acici):
            try:
                return ist.varsayilan_tasiyici(self.URL, b'{"a": 1}', {"User-Agent": ist.USER_AGENT}, 7.5), acici
            finally:
                self.acici = acici

    def test_basarili_post(self):
        (durum, b, govde), acici = self.cagir(SahteYanit(200, basliklar(Content_Type="application/json"), b"{}"))
        self.assertEqual((durum, b, govde), (200, {"Content-Type": "application/json"}, b"{}"))
        istek, zaman_asimi = acici.istekler[0]
        self.assertEqual((istek.get_method(), istek.full_url, istek.data, zaman_asimi),
                         ("POST", self.URL, b'{"a": 1}', 7.5))
        self.assertEqual(istek.get_header("User-agent"), ist.USER_AGENT)
        self.assertEqual(len(acici.istekler), 1)

    def test_http_hatasi_oldugu_gibi_doner(self):
        for kod in (302, 403, 429, 500):
            with self.subTest(kod=kod):
                hata = urllib.error.HTTPError(self.URL, kod, "x", basliklar(Retry_After="1200"), io.BytesIO(b"govde"))
                (durum, b, govde), acici = self.cagir(hata)
                self.assertEqual((durum, b, govde), (kod, {"Retry-After": "1200"}, b"govde"))
                self.assertEqual(len(acici.istekler), 1)

    def test_ag_hatalari(self):
        durumlar = [(urllib.error.URLError(TimeoutError("x")), "ağ hatası: zaman aşımı"),
                    (TimeoutError("x"), "ağ hatası: zaman aşımı"),
                    (urllib.error.URLError(ConnectionRefusedError("gizli ayrıntı")), "ağ hatası: bağlantı kurulamadı"),
                    (OSError("gizli ayrıntı"), "ağ hatası: bağlantı kurulamadı"),
                    (ConnectionResetError("gizli ayrıntı"), "ağ hatası: bağlantı koptu")]
        for hata, ileti in durumlar:
            with self.subTest(hata=type(hata).__name__):
                with self.assertRaises(AgHatasi) as c:
                    self.cagir(hata)
                self.assertTrue(str(c.exception).startswith(ileti))
                self.assertIn(type(hata).__name__, str(c.exception))
                self.assertNotIn("gizli", str(c.exception))
                self.assertNotIn("bedesten", str(c.exception))
                self.assertEqual(len(self.acici.istekler), 1)             # yineleme yok

    def test_https_olmayan_adres(self):
        with mock.patch.object(ist, "_acici", side_effect=AssertionError("açıcı kullanılmamalı")):
            with self.assertRaises(AgHatasi):
                ist.varsayilan_tasiyici("http://ornek.test/x", b"{}", {}, 1.0)

    def test_acici_yonlendirme_izlemez_cerez_tutmaz(self):
        acici = ist._acici()
        siniflar = [type(h) for h in acici.handlers]
        self.assertIn(ist._YonlendirmeYok, siniflar)
        self.assertNotIn(urllib.request.HTTPRedirectHandler, siniflar)
        self.assertNotIn(urllib.request.HTTPCookieProcessor, siniflar)
        istek = urllib.request.Request(self.URL, data=b"{}", method="POST")
        for kod in (301, 302, 303, 307, 308):
            self.assertIsNone(ist._YonlendirmeYok().redirect_request(istek, None, kod, "x", {}, "https://ornek.test/y"))

    def test_ag_engeli_altinda_gercek_istek_atilamaz(self):
        with self.assertRaises((AgHatasi, RuntimeError)):
            ist.varsayilan_tasiyici(self.URL, b"{}", {}, 1.0)

    def test_istemci_varsayilan_tasiyiciyi_kullanir(self):
        self.assertIs(BedestenIstemcisi(None).tasiyici, ist.varsayilan_tasiyici)

    def test_sabitler(self):
        self.assertEqual((ist.TABAN, ist.EN_AZ_BEKLEME, ist.VARSAYILAN_BEKLEME, ist.ENGEL_SURESI, ist.EN_COK_ENGEL,
                          ist.ZAMAN_ASIMI, ist.VARSAYILAN_SAYFA_BOYU, ist.EN_COK_SAYFA_BOYU, ist.EN_COK_SORGU),
                         ("https://bedesten.adalet.gov.tr/emsal-karar", 1.0, 1.0, 300, 86400, 30.0, 50, 100, 500))


if __name__ == "__main__":
    unittest.main()


class BedestenSorguBicimi(Taban):
    """Düz çok sözcük VE'ye çevrilir, `*` reddedilir, asc gönderilmez."""

    def test_donusum(self):
        self.assertEqual(bedesten_sorgusu("kira tespit davası"), "+kira +tespit +davası")
        self.assertEqual(bedesten_sorgusu("+kira +tespit"), "+kira +tespit")
        self.assertEqual(bedesten_sorgusu('"kira tespit davası"'), '"kira tespit davası"')        # tek ifade aynen
        self.assertEqual(bedesten_sorgusu('+"kira tespit davası"'), '+"kira tespit davası"')
        self.assertEqual(bedesten_sorgusu('"kira tespit" tahliye -faiz'), '+"kira tespit" +tahliye -faiz')
        self.assertEqual(bedesten_sorgusu("tahliye"), "tahliye")
        self.assertEqual(bedesten_sorgusu("kira -tespit"), "kira -tespit")                        # tek olumlu terim
        self.assertEqual(bedesten_sorgusu("kira OR tahliye"), "kira OR tahliye")                  # açık işleç aynen

    def test_yildiz_istek_atmadan_reddedilir(self):
        i, t = self.kur(arama_yaniti())
        with self.assertRaises(SorguReddedildi):
            i.arama('"kira tespit*"')
        self.assertEqual((t.cagrilar, i.istek_sayisi), ([], 0))

    def test_tarih_siralamasi_yalniz_azalan(self):
        i, t = self.kur(arama_yaniti(), arama_yaniti(), onbellek=False)
        i.arama('"kira tespit davası"', siralama="tarih")
        i.arama('"kira tespit davası"')
        veri = [c[1]["data"] for c in t.cagrilar]
        self.assertEqual((veri[0]["phrase"], veri[0]["sortFields"], veri[0]["sortDirection"]),
                         ('"kira tespit davası"', ["KARAR_TARIHI"], "desc"))
        self.assertNotIn("sortDirection", veri[1])
        self.assertNotIn("asc", json.dumps(veri).lower())

    def test_emsal_kanali_ayri_erisim(self):
        i, _ = self.kur()
        self.assertIsNot(i._erisim, i._erisim_emsal)
        self.assertEqual((i._erisim.ad, i._erisim_emsal.ad), ("karar", "emsal"))
        self.assertEqual((i._erisim.bekleme, i._erisim_emsal.bekleme), (4.0, 4.0))

