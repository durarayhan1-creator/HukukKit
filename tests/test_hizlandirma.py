"""Hızlandırma: gereksiz istek ve beklemenin kesilmesi. Ağ yok; numaralar uydurmadır (2099)."""
import _yol  # noqa: F401

import io
import json
import tempfile
import threading
import types
import unittest
from pathlib import Path

from hukukkit.daire import daire_norm
from hukukkit.dogrula.hizmet import dogrula
from hukukkit.dogrula.karsilastir import AYNI, ESLESTI, FARKLI, daire_karsilastir
from hukukkit.dogrula.kaynak import ResmiKaynak
from hukukkit.karar.arama import KararIstemcisi
from hukukkit.karar.istemci import BedestenIstemcisi
from hukukkit.karar.kol import siniflandir, yan_kaynaklar
from hukukkit.karar.onbellek import Onbellek
from hukukkit.karar.siralama import DOGRULANMADI
from hukukkit.karar.tipler import Durum, Kunye
from hukukkit.mcp import araclar, sunucu
from hukukkit.mcp.araclar import kart_suz


def ham(kimlik, birim, esas, karar, tarih="01.02.2099", tur="DANISTAYKARAR"):
    return {"documentId": kimlik, "birimAdi": birim, "esasNo": esas, "kararNo": karar, "kararTarihiStr": tarih,
            "itemType": {"name": tur}}


class Tasiyici:
    """Bedesten'in bütün uçları: arama uçlarında `ogeler`, metin uçlarında kısa bir HTML. Uç adlarını sayar."""

    def __init__(self, *ogeler):
        self.ogeler, self.uclar, self.govdeler = list(ogeler), [], []

    def __call__(self, url, govde, basliklar, zaman_asimi):
        import base64
        uc = url.rsplit("/", 1)[-1]
        self.uclar.append(uc)
        self.govdeler.append(json.loads(govde))
        if uc.startswith("getDoc"):
            icerik = base64.b64encode("<p>Uydurma karar metni</p>".encode()).decode()
            veri = {"content": icerik, "mimeType": "text/html"}
        else:
            veri = {"emsalKararList": self.ogeler, "total": len(self.ogeler), "start": 0}
        yanit = {"data": veri, "metadata": {"FMTY": "SUCCESS"}}
        return 200, {"Content-Type": "application/json"}, json.dumps(yanit).encode()


class Taban(unittest.TestCase):
    def kur(self, *ogeler):
        gecici = tempfile.TemporaryDirectory()
        self.addCleanup(gecici.cleanup)
        self.an = 4_070_908_800.0
        self.t = Tasiyici(*ogeler)
        self.b = BedestenIstemcisi(Onbellek(Path(gecici.name) / "o", saat=lambda: self.an), tasiyici=self.t,
                                   saat=lambda: self.an, uyu=lambda sn: None)
        return self.b


class DaireAdi(unittest.TestCase):
    def test_uyusmazlik_bolumu_kisa_kunyeyle_ayni(self):
        self.assertEqual(daire_karsilastir("Uyuşmazlık Mahkemesi Hukuk Bölümü", "Hukuk Bölümü"), AYNI)
        self.assertEqual(daire_karsilastir("Uyuşmazlık Mahkemesi", "Hukuk Bölümü"), AYNI)
        self.assertEqual(daire_karsilastir("Uyuşmazlık Mahkemesi Ceza Bölümü", "Hukuk Bölümü"), FARKLI)
        self.assertEqual(daire_karsilastir("Uyuşmazlık Mahkemesi", "Ankara 3. İdare Mahkemesi"), FARKLI)

    def test_idare_ve_idari_dava_daireleri_kurulu_ayni_kurul(self):
        self.assertEqual(daire_norm("İdare Dava Daireleri Kurulu"), daire_norm("Danıştay İDDK"))
        self.assertEqual(daire_karsilastir("Vergi Dava Daireleri Kurulu", "İdare Dava Daireleri Kurulu"), FARKLI)
        from hukukkit.dogrula.ayikla import karar_atiflari
        a = karar_atiflari("Danıştay İdare Dava Daireleri Kurulu E. 2099/1 K. 2099/2 T. 01.02.2099")[0]
        self.assertEqual((a.mahkeme_turu, a.daire), ("danistay", "İdari Dava Daireleri Kurulu"))


class ElindekiKunye(Taban):
    METIN = "Danıştay 4. Daire E. 2099/1 K. 2099/2 T. 01.02.2099"

    def sonuc(self, metin):
        return dogrula(metin, ResmiKaynak(KararIstemcisi(self.b)), oku=False)[0]

    def test_yeni_gorulen_tam_kunye_icin_istek_atilmaz(self):
        self.kur(ham("111", "4. Daire", "2099/1", "2099/2"))
        self.b.arama("ruhsat", ["danistay"])
        once = len(self.t.uclar)
        k = self.sonuc(self.METIN)
        self.assertEqual(k.sonuc, ESLESTI)
        self.assertIn("ictihat/111", k.resmi_link)
        self.assertEqual(len(self.t.uclar), once)
        self.assertIn("istek atılmadı", " ".join(k.aramalar))

    def test_eksik_uyusmayan_ya_da_eski_kunye_agda_aranir(self):
        for metin, bekle in (("Danıştay 4. Daire E. 2099/1 K. 2099/2", 0),              # tarih yok
                             ("Danıştay 6. Daire E. 2099/1 K. 2099/2 T. 01.02.2099", 0),  # daire farklı
                             ("Danıştay 4. Daire E. 2099/1 K. 2099/2 T. 02.02.2099", 0),  # tarih farklı
                             ("Yargıtay 4. Hukuk Dairesi E. 2099/1 K. 2099/2 T. 01.02.2099", 0),
                             (self.METIN, 8 * 24 * 3600)):                                # kayıt 7 günden eski
            with self.subTest(metin=metin):
                self.kur(ham("111", "4. Daire", "2099/1", "2099/2"))
                self.b.arama("ruhsat", ["danistay"])
                self.an += bekle
                once = len(self.t.uclar)
                self.sonuc(metin)
                self.assertGreater(len(self.t.uclar), once)

    def test_ayni_kunyeli_iki_farkli_kayit_varsa_onbellek_karar_vermez(self):
        self.kur(ham("111", "4. Daire", "2099/1", "2099/2"), ham("222", "Dördüncü Daire B", "2099/1", "2099/2"))
        self.b.arama("ruhsat", ["danistay"])
        self.assertEqual(len(self.b.numaradan("2099/1", "2099/2")), 2)

    def test_uyusmazlik_atfi_metin_cekmeden_eslesir(self):
        self.kur(*[ham(str(1000 + i), "Hukuk Bölümü", f"2099/{i}", f"2099/{i + 50}", tur="UYUSMAZLIK")
                   for i in range(1, 40)])
        k = self.sonuc("Uyuşmazlık Mahkemesi Hukuk Bölümü E. 2099/7 K. 2099/57 T. 01.02.2099")
        self.assertEqual(k.sonuc, ESLESTI)
        self.assertFalse([u for u in self.t.uclar if u.startswith("getDoc")])
        self.assertLessEqual(len(self.t.uclar), 4)


class OrtakMetin(Taban):
    def test_danistay_ka_ve_bedesten_ayni_belgeyi_bir_kez_ister(self):
        for ilk, ikinci in (("555", "danistay-ka:555"), ("danistay-ka:555", "555")):
            with self.subTest(ilk=ilk):
                self.kur()
                i = KararIstemcisi(self.b)
                a = i.getir(ilk)
                once = len(self.t.uclar)
                self.assertTrue(i.metin_onbellekte(ikinci))
                b = i.getir(ikinci)
                self.assertEqual((b.metin, b.kimlik, b.onbellekten), (a.metin, ikinci, True))
                self.assertEqual(len(self.t.uclar), once)

    def test_emsal_kaydi_bedestenle_karistirilmaz(self):
        self.kur()
        KararIstemcisi(self.b).getir("555")
        self.assertFalse(self.b.metin_onbellekte("emsal:555"))


class YanKaynak(Taban):
    def test_kola_gore_yan_kaynak(self):
        self.assertEqual(yan_kaynaklar(siniflandir(["yıkım"], "idare")), {"uyap_emsal", "aym_bb", "aym_norm"})
        self.assertNotIn("uyap_emsal", yan_kaynaklar(siniflandir(["tahliye"], "hukuk")))
        aym = siniflandir(["Anayasa Mahkemesi mülkiyet hakkı"], "idare")
        if aym.aym_isareti:
            self.assertEqual(yan_kaynaklar(aym), {"uyap_emsal"})

    def test_yan_kaynak_yalniz_ilk_sorguyla_aranir_ve_bildirilir(self):
        class Aym:
            istek_sayisi, sorgular = 0, []

            def arama(self, q, tur, *a, **k):
                from hukukkit.karar.tipler import AramaSonucu
                self.sorgular.append((tur, q))
                return AramaSonucu((), 0, 1, 10, "alaka_tarih", "2099-01-01T00:00:00Z", False)
        self.kur()
        aym = Aym()
        s = KararIstemcisi(self.b, aym=aym).ara(None, sorgular=['"yapı ruhsatı"', '"yapı tatil"', '"yıkım kararı"'],
                                               kol="idare")
        say = lambda tur: len([x for x in s.listeler if x["tur"] == tur])  # noqa: E731
        self.assertEqual([say(t) for t in ("bedesten", "danistay_ka", "uyap_emsal", "aym_bb", "aym_norm")],
                         [3, 3, 1, 1, 1])
        self.assertTrue(any("yalnız ilk sorguyla arandı" in u for u in s.uyarilar))

    def test_liste_payi_dolsa_da_genel_kurul_sorgusu_atilir(self):
        self.kur()
        asil = self.t.__call__

        def yavas(*a):                               # her istek 10 sn sürer: liste payı (28 sn) ilk listelerde biter
            self.an += 10
            return asil(*a)
        self.b = BedestenIstemcisi(self.b.onbellek, tasiyici=yavas, saat=lambda: self.an, uyu=lambda sn: None)
        s = KararIstemcisi(self.b, saat=lambda: self.an).ara(
            None, sorgular=['"yapı ruhsatı"', '"yapı tatil"', '"yıkım kararı"'], kol="idare", sure_butcesi=60,
            liste_payi=0.5)
        self.assertTrue(any(x.get("durum") == "ARANMADI" for x in s.listeler), "liste payı dolmalıydı")
        self.assertEqual(s.alaka["genel_kurul"]["istek"], 1)
        self.assertNotEqual(s.alaka["genel_kurul"]["durum"], "ARANMADI")

    def test_mahkeme_verilince_her_sorguda_aranir(self):
        self.kur()
        s = KararIstemcisi(self.b).ara(None, sorgular=['"yapı ruhsatı"', '"yapı tatil"'], kol="idare",
                                       mahkeme=["uyap_emsal"])
        self.assertEqual(len([x for x in s.listeler if x["tur"] == "uyap_emsal"]), 2)


class KisaIsOnce(unittest.TestCase):
    @staticmethod
    def cagri(kimlik, ad):
        return json.dumps({"jsonrpc": "2.0", "id": kimlik, "method": "tools/call", "params": {"name": ad}}).encode() + b"\n"

    def test_oncelik(self):
        self.assertEqual([sunucu.oncelik(x) for x in (b"bozuk", b"[]", b'{"method":"ping"}', self.cagri(1, "karar_getir"),
                                                      self.cagri(1, "karar_ara"), self.cagri(1, "dogrula"),
                                                      self.cagri(1, "atif_listesi"))],
                         [0, 0, 0, 1, 2, 2, 2])

    def test_butun_araclar_salt_okunur_isaretli(self):
        from hukukkit.mcp.araclar import Araclar
        tanimlar = Araclar().tanimlar()
        self.assertEqual(len(tanimlar), 7)
        self.assertTrue(all(t["annotations"]["readOnlyHint"] is True for t in tanimlar))

    def test_bekleyen_kisa_is_uzunlarin_onune_gecer_ve_hic_ileti_kaybolmaz(self):
        satirlar = [self.cagri(1, "karar_ara"), self.cagri(2, "karar_ara"), self.cagri(3, "karar_ara"),
                    self.cagri(4, "karar_getir")]
        hepsi_okundu = threading.Event()

        class Girdi:
            def __init__(self):
                self.kalan = list(satirlar)

            def readline(self, n):
                if self.kalan:
                    return self.kalan.pop(0)
                hepsi_okundu.set()
                return b""

        class Isleyici:
            etkin = en_cok = 0

            def metin_isle(self, satir):
                self.etkin += 1
                self.en_cok = max(self.en_cok, self.etkin)
                hepsi_okundu.wait(5)             # ilk iş sürerken ötekiler sıraya girer
                self.etkin -= 1
                return {"id": json.loads(satir)["id"]}
        cikti, isleyici = io.BytesIO(), Isleyici()
        self.assertEqual(sunucu.stdio_calistir(isleyici, Girdi(), cikti), 0)
        sira = [json.loads(s)["id"] for s in cikti.getvalue().splitlines()]
        self.assertEqual(sorted(sira), [1, 2, 3, 4])
        self.assertLess(sira.index(4), 2)       # yalnız başlamış olan iş önünde olabilir
        self.assertEqual([x for x in sira if x != 4], [1, 2, 3])
        self.assertEqual(isleyici.en_cok, 1)    # paralel iş yok
class OkunmayanKurul(unittest.TestCase):
    """Süre dolunca metni okunmayan genel kurul kararı künyesiyle bildirilir."""

    @staticmethod
    def kart(kimlik, kademe, sinif, notu):
        return types.SimpleNamespace(kimlik=kimlik, alaka_sinifi=sinif, kademe_no=kademe, karsi_gorus=False,
                                     resmi_link=f"https://ornek/{kimlik}", durum=Durum.OKUNDU, alaka_notu=notu,
                                     kunye=Kunye("İdare Dava Daireleri Kurulu", f"2099/{kimlik}", "2099/2",
                                                 "01.01.2099", "danistay"))

    def test_yalniz_metni_okunmayan_genel_kurul_bildirilir(self):
        sure = "metin çekilmedi: süre bütçesi doldu (45 sn); devam=true ile sürer"
        kartlar = [self.kart("1", 1, DOGRULANMADI, sure), self.kart("2", 2, DOGRULANMADI, sure),
                   self.kart("3", 1, DOGRULANMADI, "ifade metinde yok"), self.kart("4", 1, "ALAKALI", "")]
        gosterilen, ozet = kart_suz(kartlar)
        self.assertEqual([k.kimlik for k in gosterilen], ["4"])               # kart listesi değişmez
        b = ozet["okunmayan_genel_kurul"]
        self.assertEqual([(k["kimlik"], k["resmi_baglanti"]) for k in b["kararlar"]], [("1", "https://ornek/1")])
        self.assertIn("devam=true", b["not"])

    def test_bekleyen_yoksa_ya_da_hepsi_listelenirse_alan_yok(self):
        k = self.kart("1", 1, DOGRULANMADI, "metin çekilmedi: süre bütçesi doldu")
        self.assertNotIn("okunmayan_genel_kurul", kart_suz([k], dogrulanmadi=True)[1])
        self.assertNotIn("okunmayan_genel_kurul", kart_suz([self.kart("4", 1, "ALAKALI", "")])[1])

    def test_en_cok_sinir_ve_gercek_sayi(self):
        n = araclar.EN_COK_BEKLEYEN_KURUL + 3
        b = kart_suz([self.kart(str(i), 1, DOGRULANMADI, "metin çekilmedi") for i in range(n)])[1]["okunmayan_genel_kurul"]
        self.assertEqual(len(b["kararlar"]), araclar.EN_COK_BEKLEYEN_KURUL)
        self.assertIn(f"{n} genel kurul", b["not"])


if __name__ == "__main__":
    unittest.main()
