"""Regresyon: karar_ara `devam=true` / `karsi_gorus=true` "iç hata (KeyError)" vermemeli. Sayfalı kaynakların (UYAP Emsal, Danıştay KA, AYM) metin denetiminde süre bütçesi iki metin
isteği arasında dolarsa adayın sınıfı yazılmamış olabilir.
Ayrıca disk önbelleğindeki eski/eksik anahtarlı devam kaydı sessizce yeniden oluşturulur. Ağsız; sentetik künyeler."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import json
import unittest

from test_karar_alaka import ILGILI, ILGISIZ, SahteAym, SahteSite, Taban, Yonlendirici, so
from test_karar_istemci import oge

from hukukkit.karar.arama import DEVAM_SURUM
from hukukkit.karar.siralama import DOGRULANMADI
from hukukkit.karar.tipler import KAYNAK_AYM, KAYNAK_EMSAL
from hukukkit.mcp.araclar import Araclar


class YavasSite(SahteSite):
    """Her metin isteği sahte saati ilerletir."""
    saat = None
    adim = 3.0

    def getir(self, kimlik):
        self.saat.t += self.adim
        return super().getir(kimlik)


class YavasAym(SahteAym, YavasSite):
    pass


def emsal(n=6, metin=ILGISIZ):
    ogeler = [so(f"emsal:{i}", f"{i + 1:02d}.01.2099", i + 1, tur="uyap_emsal", kaynak=KAYNAK_EMSAL, no=i + 10)
              for i in range(n)]
    return ogeler, {o.kimlik: metin for o in ogeler}


class SureMetinDenetiminde(Taban):
    def yavas(self, sinif=YavasSite, n=6):
        ogeler, metinler = emsal(n)
        site = sinif(kaynak=KAYNAK_EMSAL, sayfalar=[ogeler], metinler=metinler)
        site.saat = self.saat
        return site

    def test_sayfali_kaynakta_sure_dolunca_cokmez(self):
        ki = self.kur(emsal=self.yavas())
        s = ki.ara("kira tespit", mahkeme=["uyap_emsal"], sure_butcesi=5)
        self.assertEqual(s.alaka["kismi"]["neden"], "süre doldu")
        self.assertEqual(len(s.ogeler), 6)
        okunmayan = [o for o in s.ogeler if o.alaka_sinifi == DOGRULANMADI and "süre bütçesi" in o.alaka_notu]
        self.assertEqual(len(okunmayan), 4)

    def test_devam_cagrisinda_sure_dolunca_cokmez(self):
        site = self.yavas(n=12)
        ki = self.kur(emsal=site)
        ki.ara("kira tespit", mahkeme=["uyap_emsal"], sure_butcesi=5, adet=12)
        once = len(site.getirilen)
        s = ki.ara("kira tespit", mahkeme=["uyap_emsal"], sure_butcesi=5, devam=True, adet=12)
        self.assertGreater(len(site.getirilen), once)
        self.assertEqual(len(s.ogeler), 12)

    def test_aym_listesinde_sure_dolunca_cokmez(self):
        ogeler = [so(f"aym-bb:00000000-0000-0000-0000-00000000000{i}", f"{i + 1:02d}.01.2099", i + 1, tur="aym_bb",
                     kaynak=KAYNAK_AYM, no=i + 10) for i in range(5)]
        aym = YavasAym(kaynak=KAYNAK_AYM, sayfalar=[ogeler], metinler={o.kimlik: ILGISIZ for o in ogeler})
        aym.saat = self.saat
        ki = self.kur(aym=aym)
        s = ki.ara("kira tespit", mahkeme=["aym_bb"], sure_butcesi=5)
        self.assertEqual(len(s.ogeler), 5)
        self.assertEqual(s.alaka["kismi"]["neden"], "süre doldu")


class EskiDevamKaydi(Taban):
    ARGS = dict(mahkeme=["yargitay"], adet=12)

    def hazirla(self):
        liste = [oge(f"k{i}", tarih=f"{i + 1:02d}.01.2099", esasNoSira=i + 1, kararNoSira=100 + i) for i in range(12)]
        bt = Yonlendirici(liste=liste, metinler={o["documentId"]: ILGILI for o in liste})
        ki = self.kur(bedesten=bt)
        ki.ara("kira tespit", **self.ARGS)
        dosyalar = list((self.kok / "devam").glob("*.json"))
        self.assertEqual(len(dosyalar), 1)
        return ki, bt, dosyalar[0]

    def boz(self, dosya, islem):
        zarf = json.loads(dosya.read_text(encoding="utf-8"))
        islem(zarf["veri"])
        dosya.write_text(json.dumps(zarf), encoding="utf-8")

    def test_kayit_surumlu(self):
        _, _, dosya = self.hazirla()
        self.assertEqual(json.loads(dosya.read_text(encoding="utf-8"))["veri"]["surum"], DEVAM_SURUM)

    def test_eski_ve_eksik_anahtarli_kayit_sessizce_yeniden_olusur(self):
        bozmalar = {
            "sürümsüz (eski biçim)": lambda v: v.pop("surum"),
            "eski sürüm": lambda v: v.update(surum=DEVAM_SURUM - 1),
            "ogeler yok": lambda v: v.pop("ogeler"),
            "ogede alan eksik": lambda v: v["ogeler"][0].pop("kimlik"),
            "oge sözlük değil": lambda v: v.update(ogeler=["x"]),
            "ozetlerde anahtar eksik": lambda v: v.update(ozetler=[{}]),
            "ozetler yanlış tür": lambda v: v.update(ozetler="x"),
            "okunan yanlış tür": lambda v: v.update(okunan={"bedesten:yargitay": 3}),
            "çağrı sayısı metin": lambda v: v.update(cagri="iki"),
            "kol yanlış tür": lambda v: v.update(kol=[1]),
            "uyarılar yanlış tür": lambda v: v.update(uyarilar=[{}]),
            "öncelikli yanlış tür": lambda v: v.update(oncelikli=7),
        }
        for ad, islem in bozmalar.items():
            with self.subTest(ad):
                ki, bt, dosya = self.hazirla()
                self.boz(dosya, islem)
                s = ki.ara("kira tespit", devam=True, **self.ARGS)
                self.assertEqual(len(s.ogeler), 12)
                self.assertIn("arama yeniden yapıldı", s.alaka["devam_notu"])
                yeni = json.loads(dosya.read_text(encoding="utf-8"))["veri"]
                self.assertEqual(yeni["surum"], DEVAM_SURUM)
                dosya.unlink()

    def test_farkli_kol_ayri_kayit(self):
        liste = [oge(f"k{i}", tarih=f"{i + 1:02d}.01.2099", esasNoSira=i + 1, kararNoSira=100 + i) for i in range(4)]
        ki = self.kur(bedesten=Yonlendirici(liste=liste, metinler={o["documentId"]: ILGILI for o in liste}))
        ki.ara("kira tespit", kol="hukuk")
        for kol in ("ceza", "otomatik"):
            s = ki.ara("kira tespit", kol=kol, devam=True)
            self.assertTrue(s.ogeler is not None)
        s = ki.ara("kira tespit", kol="hukuk", devam=True)
        self.assertIn("aday listesi önbellekten", s.alaka["devam_notu"])


class McpKeyError(Taban):
    def arac(self, bt, **ek):
        return Araclar(onbellek=self.kok, dizin_ayardan=False, karar_tasiyici=bt, saat=self.saat.simdi,
                       uyu=self.saat.uyu, gunluk=lambda s: self.gunluk.append(s), **ek)

    def test_ic_hata_anahtar_ve_cagri_bilgisi(self):
        self.gunluk = []
        a = self.arac(Yonlendirici())

        def patla(_):
            return {}["eksik_anahtar"]
        a.karar_ara = patla
        r = a.cagir("karar_ara", {"sorgu": "gizli sorgu sözü", "kol": "hukuk", "devam": True, "karsi_gorus": True})
        m = r["content"][0]["text"]
        self.assertTrue(r["isError"])
        for parca in ("iç hata (KeyError: 'eksik_anahtar')", "araç: karar_ara", "kol=hukuk", "devam=true",
                      "karsi_gorus=true", "konum: araclar.py:"):
            self.assertIn(parca, m)
        self.assertNotIn("gizli sorgu sözü", m)
        self.assertNotIn("eksik_anahtar", " ".join(self.gunluk))

    def test_ic_hata_baska_turde_ileti_yazilmaz(self):
        self.gunluk = []
        a = self.arac(Yonlendirici())

        def patla(_):
            raise RuntimeError("içerik sızmasın")
        a.karar_ara = patla
        m = a.cagir("karar_ara", {"sorgu": "x y", "kol": "serbest metin sızmasın"})["content"][0]["text"]
        self.assertIn("iç hata (RuntimeError)", m)
        self.assertNotIn("sızmasın", m)


if __name__ == "__main__":
    unittest.main()
