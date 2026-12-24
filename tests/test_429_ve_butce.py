"""Arama düzeyi: 429'da bekle ve bir kez devam et (sahte taşıyıcı), istek bütçesi önbellekteki
metni saymaz, tek engelde uyarı bir kez yazılır, alaka/tarih modunda neden notu ve alaka_denetimi=true, AYM notu
README ve araç açıklamasında. Ağsız; künye ve metinler uydurmadır."""
import _yol  # noqa: F401

import json
import unittest
from pathlib import Path

from test_karar_alaka import Taban, Yonlendirici
from test_karar_istemci import oge

from hukukkit.karar.arama import _uyari_tekille
from hukukkit.karar.siralama import ALAKALI, DOGRULANMADI

KOK = Path(__file__).resolve().parent.parent
AYM_CUMLE = "AYM'de tarih sıralı arama yok; en yeni karar garanti edilmez."


class Yonlendirici429(Yonlendirici):
    """İlk N arama isteğine 429 (Retry-After verilirse başlıkta) döner, sonra normal."""

    def __init__(self, kac=1, retry_after="30", **ek):
        super().__init__(**ek)
        self.kac, self.retry_after = kac, retry_after
        self.sayac = 0

    def __call__(self, url, govde, basliklar, zaman_asimi):
        if url.endswith("/searchDocuments") and self.sayac < self.kac:
            self.sayac += 1
            b = {"Retry-After": self.retry_after} if self.retry_after else {}
            return 429, b, b"Too Many Requests"
        return super().__call__(url, govde, basliklar, zaman_asimi)


class Bekle429(Taban):
    def test_bekler_ve_bir_kez_devam_eder(self):
        bt = Yonlendirici429(kac=1, liste=[oge("a1", "01.02.2099")])
        i = self.kur(bedesten=bt)
        s = i.ara("kira tespit davası", mahkeme=["yargitay"], alaka_metin_sayisi=0)
        self.assertEqual([o.kimlik for o in s.ogeler], ["a1"])
        self.assertIn(30, self.saat.uykular)
        self.assertTrue(any("HTTP 429: Retry-After 30 sn (sunucu bildirdi) bekleyip bir kez devam edildi" in u
                            for u in s.uyarilar), s.uyarilar)
        self.assertFalse(any("ERİŞİLEMEDİ" in u for u in s.uyarilar))

    def test_retry_after_yoksa_iki_dakika(self):
        i = self.kur(bedesten=Yonlendirici429(kac=1, retry_after=None, liste=[oge("a1")]))
        i.ara("kira", mahkeme=["yargitay"], alaka_metin_sayisi=0)
        self.assertIn(120, self.saat.uykular)

    def test_ust_sinir_bes_dakika(self):
        i = self.kur(bedesten=Yonlendirici429(kac=1, retry_after="3600", liste=[oge("a1")]))
        i.ara("kira", mahkeme=["yargitay"], alaka_metin_sayisi=0)
        self.assertIn(300, self.saat.uykular)
        self.assertNotIn(3600, self.saat.uykular)

    def test_yine_429_erisilemedi_digerleri_devam(self):
        from test_karar_alaka import SahteSite
        from test_karar_alaka import so
        site = SahteSite(sayfalar=[[so("yargitay-site:00000000-0000-4000-8000-000000000001", "01.02.2099")]])
        i = self.kur(bedesten=Yonlendirici429(kac=5, liste=[oge("a1")]), site=site)
        s = i.ara("kira", mahkeme=["yargitay", "yargitay_site"], alaka_metin_sayisi=0, kaynak_sayfa_sayisi=1)
        self.assertEqual(self.saat.uykular.count(30), 1)                 # tek bekleme
        bed = next(o for o in s.listeler if o["ad"].startswith("Bedesten"))
        self.assertEqual(bed["durum"], "ERİŞİLEMEDİ")
        self.assertIn("429", bed["neden"])
        self.assertFalse(any("bekleyip bir kez devam edildi" in u for u in s.uyarilar), s.uyarilar)   # tek ileti
        self.assertEqual(len(s.ogeler), 1)                               # Yargıtay KA sonucu korunur

    def test_yeni_arama_hak_dogurmaz_pencere_dolunca_dogar(self):
        from hukukkit.karar.hatalar import ErisimSiniriHatasi
        bt = Yonlendirici429(kac=1, liste=[oge("a1")])
        i = self.kur(bedesten=bt)
        i.ara("kira", mahkeme=["yargitay"], alaka_metin_sayisi=0)
        bt.sayac, bt.kac = 0, 1
        with self.assertRaises(ErisimSiniriHatasi) as c:
            i.ara("tahliye", mahkeme=["yargitay"], alaka_metin_sayisi=0)
        self.assertIn("ikinci 429: kaynak ERİŞİLEMEDİ, 30 sn sonra deneyin; istek yinelenmedi", str(c.exception))
        self.assertEqual(self.saat.uykular.count(30), 1)
        self.saat.t += 601                                  # pencere ve engel doldu
        bt.sayac, bt.kac = 0, 1
        s = i.ara("ecrimisil", mahkeme=["yargitay"], alaka_metin_sayisi=0)
        self.assertEqual(self.saat.uykular.count(30), 2)
        self.assertTrue(s.ogeler)


class Karsi429(Taban):
    def test_karsi_gorus_429_toplam_bekleme_bir_kez(self):
        from hukukkit.karar.hizmet import karsi_gorus_ara
        bt = Yonlendirici429(kac=1, liste=[oge("a1")])
        i = self.kur(bedesten=bt)
        ana = i.ara("kira", mahkeme=["yargitay"], alaka_metin_sayisi=0)
        bt.sayac, bt.kac = 0, 1                       # karşı görüş aramasında yeni 429
        from hukukkit.karar.hatalar import ErisimSiniriHatasi
        with self.assertRaises(ErisimSiniriHatasi):           # tek kaynak, hak kullanılmış: beklemeden ERİŞİLEMEDİ
            karsi_gorus_ara(i, ana, "kira", "hukuk", mahkeme=["yargitay"], alaka_metin_sayisi=0)
        self.assertEqual(self.saat.uykular.count(30), 1)      # komut başına tek bekleme


class Butce(Taban):
    def test_onbellekteki_metin_butceye_takilmaz(self):
        liste = [oge(f"b{n}", f"0{n}.02.2099") for n in range(1, 6)]
        metinler = {o["documentId"]: "kira tespit davası" for o in liste}
        bt = Yonlendirici(liste=liste, metinler=metinler)
        i = self.kur(bedesten=bt)
        for o in liste:                                   # metinler önceden disk önbelleğine
            i.bedesten.getir(o["documentId"])
        i.metin_bellek.clear()
        once = len(bt.getirilen)
        s = i.ara("kira tespit davası", mahkeme=["yargitay"], istek_butcesi=1)
        self.assertEqual(len(bt.getirilen), once)          # ağa metin isteği gitmedi
        self.assertTrue(all(o.alaka_sinifi == ALAKALI for o in s.ogeler), [o.alaka_notu for o in s.ogeler])
        d = s.alaka["metin_denetimi"][0]
        self.assertEqual(d["okunan"], 5)

    def test_onbellekte_olmayan_butce_dolunca_istenmez(self):
        liste = [oge(f"c{n}", f"0{n}.02.2099") for n in range(1, 4)]
        bt = Yonlendirici(liste=liste, metinler={o["documentId"]: "kira" for o in liste})
        i = self.kur(bedesten=bt)
        s = i.ara("kira", mahkeme=["yargitay"], istek_butcesi=1)
        self.assertEqual(bt.getirilen, [])
        self.assertTrue(all(o.alaka_sinifi == DOGRULANMADI for o in s.ogeler))
        self.assertIn("istek bütçesi doldu", s.ogeler[0].alaka_notu)


class GrupSirasi(Taban):
    def test_metin_butcesi_once_yargitaya(self):
        from test_karar_alaka import SahteAym, so
        from hukukkit.karar.tipler import KAYNAK_AYM
        a = [so(f"aym-bb:00000000-0000-4000-8000-{i:012d}", "01.05.2099", i + 1, tur="aym_bb", kaynak=KAYNAK_AYM)
             for i in range(10)]
        aym = SahteAym(kaynak=KAYNAK_AYM, sayfalar=[a], metinler={x.kimlik: "kira" for x in a})
        bt = Yonlendirici(liste=[oge("y1")], metinler={"y1": "kira"})
        i = self.kur(bedesten=bt, aym=aym)
        s = i.ara("kira", mahkeme=["aym_bb", "yargitay"], kaynak_sayfa_sayisi=1, istek_butcesi=i.istek_sayisi + 5, aym_metin_sayisi=10)
        adlar = [d["ad"] for d in s.alaka["metin_denetimi"]]
        self.assertLess(adlar.index("Bedesten (Yargıtay)"), adlar.index("Anayasa Mahkemesi bireysel başvuru"))
        self.assertEqual(bt.getirilen, ["y1"])                 # küçük bütçede Yargıtay metni okundu


class UyariTekil(Taban):
    def test_alaka_engeli_bir_kez(self):
        liste = [oge("y1", tur="YARGITAYKARARI"), oge("d1", tur="DANISTAYKARAR", daire="Danıştay 9. Daire",
                                                     esasNo="2099/5")]
        i = self.kur(bedesten=Yonlendirici(liste=liste, metin_engeli=True))
        s = i.ara("kira", mahkeme=["yargitay", "danistay"])
        satirlar = [u for u in s.uyarilar if "alaka denetimi" in u]
        self.assertEqual(len(satirlar), 1, s.uyarilar)
        self.assertIn("Bedesten (Yargıtay)", satirlar[0])
        self.assertIn("Bedesten (Danıştay)", satirlar[0])

    def test_kapali_kaynak_uyarisi_tekillesir(self):
        neden = "erişim sınırı: kaynak geçici olarak kapalı (önceki engel: çok fazla istek); istek yinelenmedi"
        u = [f"UYAP Emsal araması (VE kademesi): ERİŞİLEMEDİ — {neden}",
             "başka uyarı",
             f"Danıştay Karar Arama araması (VE kademesi): ERİŞİLEMEDİ — {neden}"]
        t = _uyari_tekille(u)
        self.assertEqual(len(t), 2)
        self.assertTrue(t[0].startswith("UYAP Emsal araması"))
        self.assertIn("ayrıca: Danıştay Karar Arama araması (VE kademesi); bir kez yazıldı", t[0])
        self.assertEqual(t[1], "başka uyarı")
        self.assertEqual(_uyari_tekille(u[:2]), u[:2])            # tek geçiş dokunulmaz
        # aynı önceki engel, farklı kalan saniye -> yine tek satır
        a = u[0].replace("istek yinelenmedi", "istek yinelenmedi; en az 10 sn sonra yeniden deneyin")
        b = u[2].replace("istek yinelenmedi", "istek yinelenmedi; en az 7 sn sonra yeniden deneyin")
        self.assertEqual(len(_uyari_tekille([a, b])), 1)
        # ilk engel asıl nedeniyle, sonrakiler "kapalı (önceki engel: …)": asıl satıra eklenir
        ilk = "Bedesten (yargitay) araması (VE kademesi): ERİŞİLEMEDİ — erişim sınırı: çok fazla istek (HTTP 429)"
        t = _uyari_tekille([ilk, u[0]])
        self.assertEqual(len(t), 1)
        self.assertIn("ayrıca: UYAP Emsal araması (VE kademesi)", t[0])


class ModNotu(Taban):
    def test_alaka_modunda_neden_ve_istege_bagli_denetim(self):
        liste = [oge("m1")]
        bt = Yonlendirici(liste=liste, yenilik=liste, metinler={"m1": "kira tespit davası"})
        i = self.kur(bedesten=bt)
        s = i.ara("kira tespit davası", mahkeme=["yargitay"], siralama="alaka")
        self.assertEqual(s.ogeler[0].alaka_sinifi, DOGRULANMADI)
        self.assertIn("bu modda metin okunmadı", s.ogeler[0].alaka_notu)
        self.assertEqual(bt.getirilen, [])
        s = i.ara("kira tespit davası", mahkeme=["yargitay"], siralama="tarih", alaka_denetimi=True)
        self.assertEqual(s.ogeler[0].alaka_sinifi, ALAKALI)
        self.assertEqual(bt.getirilen, ["m1"])


class Belgeler(unittest.TestCase):
    def test_aym_cumlesi(self):
        from hukukkit.mcp.araclar import arac_tanimlari
        ara = next(t for t in arac_tanimlari(False) if t["name"] == "karar_ara")
        self.assertIn(AYM_CUMLE, ara["description"])
        self.assertIn(AYM_CUMLE, json.dumps(ara["inputSchema"], ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
