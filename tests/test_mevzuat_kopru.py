"""mevzuat/kopru.py (değişiklik köprüsü) ve degisiklik_koprusu MCP aracı: ağsız, URL'ye göre yanıt veren sahte taşıyıcı.

Fixture'lar (tests/fixtures/kopru/) resmî metinden aynen alınmış KESİTLERDİR (mevzuat.gov.tr HMK 6100 ve 7589 sayfaları,
Resmî Gazete 31/7/2026 ve 11/4/2015 günlük sayfaları ve kanun belgeleri); metin elle yazılmadı. RG belgesi kesiti gerçek
sayfadaki biçimi taşır: Word yerleşim tablosu, koşullu yorum, kaynakta bölünmüş satır, windows-1254.
"""
import _yol  # noqa: F401

import tempfile
import unittest
from pathlib import Path

from hukukkit.hatalar import SorguReddedildi
from hukukkit.karar.onbellek import Onbellek
from hukukkit.karar.tipler import Durum
from hukukkit.mcp.araclar import Araclar
from hukukkit.mevzuat.istemci import MevzuatIstemcisi
from hukukkit.mevzuat.kopru import (dipnot_etiketleri, html_satirlari, kanun_baglantisi, kopru_uret,
                                    not_etiketleri, rg_maddeleri, Degistiren, degistiren_metni_ayikla)

F = _yol.FIXTURES / "kopru"
MEVZUAT = "https://www.mevzuat.gov.tr/anasayfa/MevzuatFihristDetayIframe?MevzuatTur=1&MevzuatNo={no}&MevzuatTertip={t}"
RG = "https://www.resmigazete.gov.tr/eskiler/"
HATA_302 = (302, {"Location": "/Anasayfa/Error?code=0"}, b"")
YOK_404 = (404, {"Content-Type": "text/html"}, b"")


def html(ad, tur="text/html; charset=utf-8"):
    return 200, {"Content-Type": tur}, (F / ad).read_bytes()


def rg(ad):
    return html(ad, "text/html")


class Saat:
    def __init__(self):
        self.t = 1_000_000.0

    def simdi(self):
        return self.t

    def uyu(self, sn):
        self.t += sn


class Yonlendirici:
    """URL -> yanıt. Tanımsız mevzuat.gov.tr adresi hata sayfasına yönlenir (kimlik yok); tanımsız RG adresi 404."""

    def __init__(self, yollar: dict):
        self.yollar, self.cagrilar = dict(yollar), []

    def __call__(self, yontem, url, govde, basliklar, zaman_asimi):
        self.cagrilar.append((yontem, url))
        if url in self.yollar:
            y = self.yollar[url]
            if isinstance(y, BaseException):
                raise y
            return y
        if url.startswith("https://www.mevzuat.gov.tr/"):
            return HATA_302
        if url.startswith(RG):
            return YOK_404
        raise AssertionError("beklenmeyen istek: " + url)

    def rg_istekleri(self):
        return [u for _, u in self.cagrilar if u.startswith(RG)]


def yollar(**ek):
    y = {MEVZUAT.format(no=6100, t=5): html("hmk-kesit.html"),
         MEVZUAT.format(no=7589, t=5): html("kanun-7589.html"),
         RG + "2026/07/20260731.htm": rg("rg-20260731.htm"),
         RG + "2026/07/20260731-1.htm": rg("rg-20260731-1.htm"),
         RG + "2015/04/20150411.htm": rg("rg-20150411.htm"),
         RG + "2015/04/20150411-2.htm": rg("rg-20150411-2.htm")}
    y.update(ek)
    return y


class Taban(unittest.TestCase):
    def setUp(self):
        g = tempfile.TemporaryDirectory()
        self.addCleanup(g.cleanup)
        self.kok, self.saat = Path(g.name) / "o", Saat()

    def kur(self, **ek):
        t = Yonlendirici(yollar(**ek))
        i = MevzuatIstemcisi(Onbellek(self.kok, saat=self.saat.simdi), tasiyici=t, saat=self.saat.simdi, uyu=self.saat.uyu)
        return i, t


class Hmk107(Taban):
    """HMK 107 (Mülga 7589/19) -> yerine gelen aday 109/4 (Ek 7589/20), geçici m.1/10 ve yürürlük bendi."""

    def setUp(self):
        super().setUp()
        self.i, self.t = self.kur()
        self.k = kopru_uret(self.i, "HMK", "107")

    def degistiren(self, no):
        self.assertEqual(self.k.degistiren.kanun, no)
        return self.k.degistiren

    def test_etiketler(self):
        self.assertEqual(self.k.durum, Durum.OKUNDU)
        self.assertEqual(self.k.atif, "HMK (6100) m.107")
        e = [x for x in self.k.etiketler if x.kaynak == "madde içi"]
        self.assertEqual([(x.tur, x.kapsam, x.tarih, x.kanun, x.madde) for x in e],
                         [("Mülga", "madde", "16/7/2026", "7589", "19")])
        dip = [x for x in self.k.etiketler if x.kaynak.startswith("dipnot")]
        self.assertEqual([(x.tur, x.kapsam, x.kanun, x.madde) for x in dip], [("Değişik", "başlık", "7251", "7")])
        self.assertIn("7589", {x.kanun for x in self.k.etiketler if x.kaynak == "yürürlük tablosu"})

    def test_kisa_kart_yalniz_ilgili_madde(self):
        """Kartta yalnız istenen madde ve ona bağlı hükümler; değiştiren kanunun öbür maddeleri,
        kardeş listesi ve yürürlük tablosunun madde listesi yok."""
        metin = self.k.metin()
        self.assertIn("107 nci maddesi yürürlükten kaldırılmıştır", metin)                       # 7589 m.19
        self.assertIn("yerine gelen aday (bitişik madde)", metin)
        self.assertIn("HMK 109/4", metin)
        self.assertIn("(4) Alacağın sadece bir kısmının", metin)                                 # 7589 m.20 metni
        self.assertIn("geçici m.1/10", metin)
        self.assertIn("c) Diğer maddeleri yayımı tarihinde", metin)                             # yürürlük bendi
        self.assertIn("yürürlük (tablo): 31/7/2026", metin)
        for yok in ("MADDE 21", "MADDE 24", "m.21", "m.24", "147", "166, 168", "a) 3 üncü maddesi",
                    "b) 11 inci", "7589 |", "etiketlenen hükümler", "bitişik madde\n", "← istenen"):
            self.assertNotIn(yok, metin)
        self.assertEqual(sum(1 for x in metin.splitlines() if x.startswith("- [")), 2)        # etiket başına tek satır
        self.assertNotIn("7251", metin.split("### 2.")[1].split("### KAYNAKLAR")[0])         # eski değiştiren: yalnız etiket

    def test_kisa_json(self):
        s = self.k.sozluk()
        self.assertNotIn("degistirenler", s)
        d = s["degistiren"]
        self.assertEqual(d["kanun"], "7589")
        self.assertEqual([x["madde"] for x in d["degistiren_maddeler"]], ["m.19"])
        self.assertEqual([(x["madde"], x["hedef"], x["isaret"]) for x in d["yerine_gelen_adaylar"]],
                         [("m.20", "HMK 109/4", "yerine gelen aday (bitişik madde)")])
        self.assertEqual([x["madde"] for x in d["gecis_hukumleri"]], ["geçici m.1/10"])
        self.assertEqual([x["madde"] for x in d["yururluk"]], ["m.26"])
        self.assertNotIn("a) 3 üncü", d["yururluk"][0]["metin"])
        duz = str(s)
        for yok in ("147", "kardes", "yururluk_tablosu", "ana_kanunu_anan", "MADDE 21", "MADDE 24"):
            self.assertNotIn(yok, duz)

    def test_rg_asil_metin(self):
        d = self.degistiren("7589")
        self.assertEqual((d.rg_tarihi, d.rg_sayisi, d.metin_kaynagi), ("31/7/2026", "33326", "Resmî Gazete"))
        self.assertEqual(d.rg_belge, RG + "2026/07/20260731-1.htm")
        self.assertEqual([a for a, _ in d.maddeler], ["m.19"])
        self.assertIn("107 nci maddesi yürürlükten kaldırılmıştır", dict(d.maddeler)["m.19"])
        self.assertEqual([(a, h) for a, h, _ in d.adaylar], [("m.20", "HMK 109/4")])          # m.18 6100'ü anmaz
        gecis = dict(d.gecis)
        self.assertEqual(list(gecis), ["geçici m.1/10"])
        self.assertIn("yürürlükten kaldırılma tarihinden önce açılan davalar", gecis["geçici m.1/10"])
        self.assertEqual([a for a, _ in d.yururluk], ["m.26"])
        yur = d.yururluk[0][1]
        self.assertIn("c) Diğer maddeleri yayımı tarihinde", yur)
        self.assertIn("yürürlüğe girer", yur)
        self.assertNotIn("11 inci, 12 nci", yur)

    def test_kaynaklar_ve_metin(self):
        durumlar = {k.ad: k.durum for k in self.k.kaynaklar}
        self.assertEqual(durumlar["RG asıl metin 7589 (html)"], "OKUNDU")
        self.assertEqual(durumlar["RG günlük sayfa 31/7/2026"], "OKUNDU")
        metin = self.k.metin()
        self.assertTrue(metin.startswith("## DEĞİŞİKLİK KÖPRÜSÜ: HMK (6100) m.107\nDurum: OKUNDU"))
        self.assertIn("- m.20 → HMK 109/4 · yerine gelen aday (bitişik madde):", metin)
        self.assertIn("### KAYNAKLAR", metin)
        self.assertIn("Kanun gerekçesi okunmadı", metin)
        self.assertIn(RG + "2026/07/20260731-1.htm (OKUNDU)", self.k.kaynak_linkleri())

    def test_eski_degistiren_aranmaz(self):
        """7251 (başlık değişikliği) eski değişiklik: yalnız etiket satırı; RG ve mevzuat.gov.tr'de aranmaz."""
        self.assertIn("7251", {e.kanun for e in self.k.etiketler})
        self.assertEqual([u for u in self.t.rg_istekleri() if "/2020/" in u], [])
        self.assertFalse([u for _, u in self.t.cagrilar if "MevzuatNo=7251" in u])

    def test_onbellek_ikinci_cagri_istek_atmaz(self):
        once = len(self.t.cagrilar)
        i2 = MevzuatIstemcisi(Onbellek(self.kok, saat=self.saat.simdi), tasiyici=self.t, saat=self.saat.simdi,
                              uyu=self.saat.uyu)
        kopru_uret(i2, "6100", "107")
        yeni = [u for _, u in self.t.cagrilar[once:]]
        self.assertFalse([u for u in yeni if "6100" in u or "20260731" in u])


class Hmk109Fikra2(Taban):
    """HMK 109/2 (Mülga 6644/4): 6644 mevzuat.gov.tr'de yok; RG tarihi yürürlük tablosundaki tarihle taranarak bulunur."""

    def test_fikra_suzgeci_ve_tarama(self):
        i, t = self.kur()
        k = kopru_uret(i, "6100", "109/2")
        self.assertEqual(k.fikra, 2)
        self.assertEqual({(e.tur, e.kapsam, e.kanun) for e in k.etiketler if e.kaynak == "madde içi"},
                         {("Mülga", "fıkra 2", "6644")})
        d = k.degistiren
        self.assertEqual(d.kanun, "6644")                                       # 7589 (fıkra 4) süzüldü
        self.assertEqual(d.rg_tarihi, "11/4/2015")
        self.assertEqual(d.metin_kaynagi, "Resmî Gazete")
        self.assertIn("109 uncu maddesinin ikinci fıkrası yürürlükten kaldırılmıştır", dict(d.maddeler)["m.4"])
        self.assertEqual([(a, h) for a, h, _ in d.adaylar], [("m.3", "HMK 47/1")])
        self.assertEqual(d.gecis, [])
        self.assertEqual([a for a, _ in d.yururluk], ["m.5"])
        self.assertNotIn("47, 109", k.metin())
        self.assertTrue(any("taramasıyla bulundu" in b for b in k.bulunamayanlar))
        self.assertEqual(t.rg_istekleri()[0], RG + "2015/04/20150411.htm")      # önce tablodaki tarih
        self.assertIn("(2) (Mülga: 1/4/2015-6644/4 md.)", k.madde_metni)
        self.assertNotIn("(4)", k.madde_metni)

    def test_fikra_celiskisi(self):
        i, t = self.kur()
        with self.assertRaises(SorguReddedildi):
            kopru_uret(i, "6100", "109/2", fikra=3)
        self.assertEqual(t.cagrilar, [])


class Etiketsiz(Taban):
    def test_etiketsiz_madde_rg_aranmaz(self):
        i, t = self.kur()
        k = kopru_uret(i, "6100", "1")
        self.assertEqual(k.durum, Durum.OKUNDU)
        self.assertEqual((k.etiketler, k.degistiren), ([], None))
        self.assertIn("Maddede değişiklik etiketi bulunamadı", k.metin())
        self.assertEqual(t.rg_istekleri(), [])

    def test_madde_yok(self):
        i, _ = self.kur()
        k = kopru_uret(i, "6100", "999")
        self.assertEqual(k.durum, Durum.YALNIZ_KUNYE)
        self.assertTrue(any("bulunamadı" in b for b in k.bulunamayanlar))


class ErisilemeyenRG(Taban):
    def test_rg_erisilemedi_mevzuat_yedegi(self):
        i, t = self.kur(**{RG + "2026/07/20260731.htm": (503, {"Content-Type": "text/html"}, b"")})
        k = kopru_uret(i, "6100", "107")
        d = k.degistiren
        rg_satiri = next(x for x in k.kaynaklar if x.link == RG + "2026/07/20260731.htm")
        self.assertEqual(rg_satiri.durum, "ERİŞİLEMEDİ")
        self.assertIsNone(d.rg_belge)
        self.assertEqual(d.metin_kaynagi, "mevzuat.gov.tr (RG asıl metni okunamadı)")
        self.assertIn("geçici m.1/10", dict(d.gecis))            # geçiş hükmü 7589'un mevzuat.gov.tr metninden
        self.assertTrue(any("RG günlük sayfası okunamadı" in b for b in k.bulunamayanlar))
        self.assertNotIn(RG + "2026/07/20260731-1.htm", t.rg_istekleri())
        self.assertEqual(k.durum, Durum.OKUNDU)                  # ana kanun okundu; RG ayrı işaretli

    def test_ana_kanun_erisilemedi(self):
        i, _ = self.kur(**{MEVZUAT.format(no=6100, t=5): (503, {"Content-Type": "text/html"}, b""),
                           "https://www.mevzuat.gov.tr/MevzuatMetin/1.5.6100.pdf": (503, {}, b"")})
        k = kopru_uret(i, "1.5.6100", "107")
        self.assertEqual(k.durum, Durum.ERISILEMEDI)
        self.assertEqual(k.kaynaklar[0].durum, "ERİŞİLEMEDİ")


class Ayristirma(unittest.TestCase):
    def test_not_etiketleri(self):
        e = not_etiketleri("(Değişik cümle:16/7/2026-7589/23 md.)", "fıkra 1")[0]
        self.assertEqual((e.tur, e.nitelik, e.kanun, e.madde, e.kapsam), ("Değişik", "cümle", "7589", "23", "fıkra 1"))
        e = not_etiketleri("(Başlığıyla birlikte değişik: 22/7/2020-7251/17 md.)", "madde")[0]
        self.assertEqual((e.tur, e.nitelik, e.kapsam), ("Değişik", "başlığıyla birlikte", "madde"))
        e = not_etiketleri("(Değişik:2/7/2018-KHK-703/115 md.)", "madde")[0]
        self.assertEqual((e.kanun, e.madde), ("KHK-703", "115"))
        e = not_etiketleri("(İptal: Anayasa Mahkemesinin 8/10/2025 tarihli ve E.: 2025/124, K.: 2025/203 sayılı "
                           "Kararı ile.)", "fıkra 3")[0]
        self.assertEqual((e.tur, e.kanun, e.aym), ("İptal", None, "E. 2025/124, K. 2025/203"))
        self.assertEqual(not_etiketleri("(1) Olağan fıkra.", "madde"), [])

    def test_dipnot_etiketleri(self):
        e = dipnot_etiketleri(9, "22/7/2020 tarihli ve 7251 sayılı Kanunun 7 nci maddesiyle, bu madde başlığı "
                                 "“Belirsiz alacak ve tespit davası” iken metne işlendiği şekilde değiştirilmiştir.")
        self.assertEqual([(x.tur, x.kapsam, x.kanun, x.madde, x.kaynak) for x in e],
                         [("Değişik", "başlık", "7251", "7", "dipnot 9")])
        self.assertEqual(dipnot_etiketleri(1, "Bu dipnot değişiklik anlatmaz."), [])

    def test_kanun_baglantisi(self):
        b = [("https://www.resmigazete.gov.tr/eskiler/2026/07/20260731-2.htm", "7590 Bazı Kanun"),
             ("https://www.resmigazete.gov.tr/eskiler/2026/07/20260731-9.pdf", "7589 Kanun (pdf)"),
             ("https://www.resmigazete.gov.tr/eskiler/2026/07/20260731-1.htm", "7589 Kanun"),
             ("https://www.resmigazete.gov.tr/eskiler/2026/07/20260731M1.htm", "Mükerrer")]
        url, muk = kanun_baglantisi(b, "7589")
        self.assertEqual(url, "https://www.resmigazete.gov.tr/eskiler/2026/07/20260731-1.htm")
        self.assertEqual(muk, ["https://www.resmigazete.gov.tr/eskiler/2026/07/20260731M1.htm"])
        self.assertEqual(kanun_baglantisi(b, "759")[0], None)

    def test_rg_maddeleri_sira_kurali(self):
        metin = "\n".join(["MADDE 3- 1 sayılı Kanunun 5 inci maddesi değiştirilmiştir.", "“MADDE 5- alıntı", "MADDE 26- iç başlık",
                           "MADDE 4- İkinci madde.", "GEÇİCİ MADDE 1- (1) Geçiş.", "(2) İkinci fıkra.", "MADDE 5- Yürürlük."])
        m = rg_maddeleri("pdf", metin)
        self.assertEqual([x.anahtar.etiket for x in m], ["MADDE 3", "MADDE 4", "GEÇİCİ MADDE 1", "MADDE 5"])
        self.assertIn("MADDE 26- iç başlık", m[0].metin)
        self.assertEqual([f.no for f in m[2].fikralar], [1, 2])

    def test_ana_kanunu_anan_hukum_cumlesiyle_secilir(self):
        # 7251 m.53 3402 sayılı Kanunu değiştirir; 6100 yalnız eklenen metnin içinde geçer. Kesit RG
        # 28/7/2020 (20200728-14.htm) metninden aynen alındı (m.52-54).
        from types import SimpleNamespace
        belge = SimpleNamespace(maddeler=rg_maddeleri("pdf", (F / "rg-20200728-14-kesit.txt").read_text(encoding="utf-8")))
        self.assertEqual([m.anahtar.etiket for m in belge.maddeler], ["MADDE 52", "MADDE 53", "MADDE 54"])
        d = Degistiren("7251", [])
        degistiren_metni_ayikla(d, belge, "6100", {52})
        self.assertEqual([a for a, _ in d.maddeler], ["m.52"])          # istenen (etiketteki) madde
        self.assertEqual(d.adaylar, [])                                    # m.53 3402'yi değiştirir, aday değil
        d = Degistiren("7251", [])
        degistiren_metni_ayikla(d, belge, "3402", {52})
        self.assertEqual([a for a, _, _ in d.adaylar], ["m.53"])

    def test_yururluk_bendi_yalniz_ilgili(self):
        from hukukkit.mevzuat.kopru import _yururluk_bendi
        # metin 7589 m.26 (RG 31/7/2026) biçimi; ilgili madde b bendinde
        metin = ("MADDE 26- (1) Bu Kanunun;\na) 3 üncü maddesi 23/7/2026 tarihinden itibaren geçerli olmak üzere yayımı "
                 "tarihinde,\nb) 11 inci, 12 nci ve 22 nci maddeleri yayımı tarihinden itibaren üç ay sonra,\nc) Diğer "
                 "maddeleri yayımı tarihinde,\nyürürlüğe girer.")
        b = _yururluk_bendi(metin, {12}, set())
        self.assertIn("b) 11 inci, 12 nci", b)
        self.assertNotIn("a) 3", b)
        self.assertNotIn("c) Diğer", b)
        self.assertTrue(b.endswith("yürürlüğe girer."))
        b = _yururluk_bendi(metin, {12, 19}, set())                    # 19 hiçbir bentte yok: "Diğer" de gelir
        self.assertIn("b) 11 inci", b)
        self.assertIn("c) Diğer", b)
        self.assertEqual(_yururluk_bendi("MADDE 5 – Bu Kanun yayımı tarihinde yürürlüğe girer.", {4}, set()),
                         "MADDE 5 – Bu Kanun yayımı tarihinde yürürlüğe girer.")

    def test_html_satirlari(self):
        s = html_satirlari("<head><title>x</title></head><!--[if gte mso 9]><xml>y</xml><![endif]--><table><tr><td>"
                           "<p>MADDE 1 –\n 6100 sayılı</p><p>ikinci&nbsp;paragraf</p></td></tr></table>")
        self.assertEqual(s, ["MADDE 1 – 6100 sayılı", "ikinci paragraf"])


class McpAraci(Taban):
    def araclar(self, t):
        return Araclar(onbellek=self.kok, dizin_ayardan=False, mevzuat_tasiyici=t, saat=self.saat.simdi,
                       uyu=self.saat.uyu, gunluk=lambda s: None, grup="mevzuat")

    def test_arac_cikti(self):
        t = Yonlendirici(yollar())
        a = self.araclar(t)
        self.assertIn("degisiklik_koprusu", [x["name"] for x in a.tanimlar()])
        y = a.cagir("degisiklik_koprusu", {"kanun": "HMK", "madde": "107"})
        self.assertFalse(y["isError"])
        s = y["structuredContent"]
        self.assertEqual(s["kartlar"][0]["durum"], "OKUNDU")
        self.assertTrue(s["kartlar"][0]["kart_metni"].startswith("## DEĞİŞİKLİK KÖPRÜSÜ: HMK (6100) m.107"))
        self.assertEqual(s["kopru"]["degistiren"]["kanun"], "7589")
        self.assertTrue(s["kaynak_linkleri"].startswith("## KAYNAK LİNKLERİ (doğrulama için)"))
        self.assertIn("## EK: OKUNAMAYAN", s["ek"])
        self.assertNotIn("uyari", s)
        self.assertGreater(a.mevzuat_istek_sayisi, 0)

    def test_gecersiz_girdi(self):
        t = Yonlendirici(yollar())
        a = self.araclar(t)
        self.assertTrue(a.cagir("degisiklik_koprusu", {"kanun": "HMK", "madde": "x"})["isError"])
        self.assertTrue(a.cagir("degisiklik_koprusu", {"kanun": "HMK", "madde": "107", "fikra": "2"})["isError"])
        self.assertTrue(a.cagir("degisiklik_koprusu", {"kanun": "HMK", "madde": "107", "fazla": 1})["isError"])
        self.assertEqual(t.cagrilar, [])


if __name__ == "__main__":
    unittest.main()
