"""Mevzuat kartı = kanun adı, madde, kenar başlığı, madde metni, resmî linkler, alınma
saati. CLI, MCP (mevzuat_kart, mevzuat_madde, atif_listesi, araç açıklamaları) ve dogrula çıktısında "son değişiklik" ya
da başka güncellik/değişiklik tarihi iddiası yok; metindeki parantezli ibare aynen kalır; AYM iptal uyarısı ilk satırdır.

Ağsız: sahte taşıyıcı. Fixture TÜMÜYLE SENTETİKTİR: yalnız kanun numaraları (6100, 492) gerçek numaralara benzetilmiştir;
adlar, tarihler, sayılar ve metinler uydurmadır, gerçek mevzuat metni değildir."""
import _yol  # noqa: F401

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout

from test_mevzuat_istemci import Taban, Tasiyici, metin_yaniti

from hukukkit.dogrula.hizmet import dogrula_sozluk
from hukukkit.dogrula.kaynak import ResmiKaynak
from hukukkit.mcp.araclar import Araclar
from hukukkit.mevzuat import komut
from hukukkit.mevzuat.istemci import MevzuatIstemcisi
from hukukkit.mevzuat.kart import AYM_UYARISI, ESKI_ANAHTARLAR, MevzuatKarti, kart_metni, kart_uret

IBARE = "(Değişik: 2/2/2098-9998/1 md.)"
# Dipnot ve tablo tarihleri: metinde YOK, dolayısıyla hiçbir çıktıda görünmemeli.
GIZLI = ("3/3/2097", "9997 sayılı", "04.04.2099", "4/4/2099")
YASAK = ("son değişiklik", "son_degisiklik", "değişiklik tarihi", "güncellik", "guncellik", "last-modified",
         '"degisiklik"', "kanundaki son", "maddedeki son")


def sayfa(ad, no, rg, govde_eki="", tablo_eki=""):
    return f"""<html><body>
<p align="center"><b>{ad}</b><a href="#_ftn1">[1]</a></p>
<p>Kanun Numarası : {no}</p>
<p>Kabul Tarihi : 1/1/{rg[-4:]}</p>
<p>Yayımlandığı Resmî Gazete : Tarih : {rg} Sayı : 99999</p>
<p><b>Sentetik başlık</b></p>
<p><b>MADDE 1-</b> (1) {IBARE} Bu cümle yalnız sınama için uydurulmuştur.<a href="#_ftn2">[2]</a>{govde_eki}</p>
<p>(2) İkinci uydurma fıkra.</p>
<p align="center"><b>YÜRÜRLÜĞE GİRİŞ TARİHLERİNİ GÖSTERİR TABLO</b></p>
<table><tr><td>9998</td><td>1</td><td>4/4/2099</td></tr>{tablo_eki}</table>
<div id="ftn1"><p>[1] Uydurma ad dipnotu.</p></div>
<div id="ftn2"><p>[2] 3/3/2097 tarihli ve 9997 sayılı Kanunun 1 inci maddesiyle değiştirilmiştir.</p></div>
</body></html>""".encode("utf-8")


# (kanun no, sentetik ad, RG tarihi, beklenen RG linki)
ORNEKLER = (
    ("6100", "UYDURMA USUL KANUNU (SENTETİK)", "4/2/2011", "https://www.resmigazete.gov.tr/eskiler/2011/02/20110204.htm"),
    ("492", "UYDURMA HARÇ KANUNU (SENTETİK)", "7/7/1964", "https://www.resmigazete.gov.tr/arsiv/99999.pdf"),
)


def linkler(no):
    return (f"https://www.mevzuat.gov.tr/mevzuat?MevzuatNo={no}&MevzuatTur=1&MevzuatTertip=5",
            f"https://www.mevzuat.gov.tr/MevzuatMetin/1.5.{no}.pdf")


class Ortak(Taban):
    def temiz(self, cikti: str):
        kucuk = cikti.lower()
        for yok in YASAK + GIZLI:
            self.assertNotIn(yok.lower(), kucuk)

    def araclar(self, *yanitlar):
        self.tasiyici = Tasiyici(*yanitlar)
        return Araclar(onbellek=self.kok, dizin_ayardan=False, mevzuat_tasiyici=self.tasiyici, saat=self.saat.simdi,
                       uyu=self.saat.uyu, gunluk=[].append)

    def cli(self, html, *argv):
        out, err = io.StringIO(), io.StringIO()
        t = Tasiyici(metin_yaniti(html))
        with redirect_stdout(out), redirect_stderr(err):
            kod = komut.main(list(argv) + ["--onbellek", str(self.kok), "--onbellek-yok"], tasiyici=t,
                             saat=self.saat.simdi, uyu=self.saat.uyu)
        self.assertEqual(kod, 0, err.getvalue())
        self.assertEqual([c[1].split("/")[2] for c in t.cagrilar], ["www.mevzuat.gov.tr"])    # metin resmî kaynaktan
        return out.getvalue()


class KartVeKomut(Ortak):
    def test_kart_alanlari(self):
        for no, ad, rg, rg_linki in ORNEKLER:
            with self.subTest(no=no):
                i, t = self.kur(metin_yaniti(sayfa(ad, no, rg)), onbellek=False)
                k = kart_uret(i, f"1.5.{no}", "1")
                sayfa_linki, pdf_linki = linkler(no)
                self.assertEqual((k.kanun_adi, k.madde, k.kenar_basligi, k.kaynak),
                                 (ad, "m.1", "Sentetik başlık", "mevzuat.gov.tr"))
                self.assertEqual((k.sayfa_linki, k.pdf_linki, k.rg_linki), (sayfa_linki, pdf_linki, rg_linki))
                self.assertEqual(k.metin, f"MADDE 1- (1) {IBARE} Bu cümle yalnız sınama için uydurulmuştur.\n"
                                          "(2) İkinci uydurma fıkra.")
                self.assertEqual(len(t.cagrilar), 1)                       # ek istek yok
                metin = kart_metni(k)
                for var in (k.metin, sayfa_linki, pdf_linki, rg_linki, "alındı: "):
                    self.assertIn(var, metin)
                d = k.sozluk()
                self.assertEqual(d.keys() & set(ESKI_ANAHTARLAR), set())
                self.temiz(metin + json.dumps(d, ensure_ascii=False))
                self.assertEqual(MevzuatKarti.sozlukten(json.loads(json.dumps(d))), k)

    def test_eski_cikti_anahtarlari_yok_sayilir(self):
        no, ad, rg, _ = ORNEKLER[0]
        i, _ = self.kur(metin_yaniti(sayfa(ad, no, rg)))
        k = kart_uret(i, f"1.5.{no}", "1")
        eski = dict(k.sozluk(), degisiklik=True, madde_son_degisiklik="01.01.2098", kanun_son_degisiklik="04.04.2099",
                    son_degisiklik="04.04.2099", pdf_son_degisiklik="x")
        k2 = MevzuatKarti.sozlukten(eski)
        self.assertEqual(k2, k)
        self.temiz(kart_metni(k2))

    def test_cli_madde_ve_kart(self):
        for no, ad, rg, rg_linki in ORNEKLER:
            html = sayfa(ad, no, rg)
            for argv in (("madde", f"1.5.{no}", "1"), ("madde", f"1.5.{no}", "1", "--json"),
                         ("kart", f"1.5.{no}", "1"), ("kart", f"1.5.{no}", "1", "--json")):
                with self.subTest(argv=argv):
                    out = self.cli(html, *argv)
                    for var in (IBARE, "Bu cümle yalnız sınama için uydurulmuştur.", *linkler(no), rg_linki):
                        self.assertIn(var, out)
                    self.assertNotIn("NOT:", out)
                    self.temiz(out)

    def test_eski_pdf_secenekleri_kaldirildi(self):
        for secenek in ("--pdf-basligi", "--pdf-yok"):
            with self.subTest(secenek=secenek), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                komut.main(["kart", "1.5.492", "1", secenek, "--onbellek", str(self.kok)], tasiyici=Tasiyici())


class Mcp(Ortak):
    def test_mevzuat_kart_ve_madde(self):
        for no, ad, rg, rg_linki in ORNEKLER:
            for arac, arg in (("mevzuat_kart", {"kanun": f"1.5.{no}", "maddeler": ["1"]}),
                              ("mevzuat_madde", {"kanun": f"1.5.{no}", "madde": "1"})):
                with self.subTest(no=no, arac=arac):
                    r = self.araclar(metin_yaniti(sayfa(ad, no, rg))).cagir(arac, arg)
                    s = r["structuredContent"]
                    kart = s["kartlar"][0]
                    self.assertEqual((kart["resmi_baglanti"], kart["pdf_baglantisi"]), linkler(no))
                    self.assertEqual(kart["rg_baglantisi"], rg_linki)
                    self.assertIn(IBARE, kart["kart_metni"])
                    self.assertNotIn("metin", kart["kart"])                       # metin bir kez: kart_metni
                    if arac == "mevzuat_madde":
                        self.assertIn(IBARE, s["madde"]["metin"])
                    for var in linkler(no):
                        self.assertIn(var, s["kaynak_linkleri"])
                    self.assertTrue(s["kaynak_linkleri"].startswith("## KAYNAK LİNKLERİ (doğrulama için)"))
                    self.temiz(r["content"][0]["text"])

    def test_atif_listesi_metinsiz_ve_aciklamalar(self):
        no, ad, rg, _ = ORNEKLER[1]
        a = self.araclar(metin_yaniti(sayfa(ad, no, rg)))
        a.cagir("mevzuat_kart", {"kanun": f"1.5.{no}", "maddeler": ["1"]})
        r = a.cagir("atif_listesi", {})
        self.assertNotIn("uydurulmuştur", r["content"][0]["text"])
        self.assertIn(linkler(no)[1], r["structuredContent"]["kaynak_linkleri"])
        self.temiz(r["content"][0]["text"])
        tanim = {t["name"]: t for t in a.tanimlar()}
        for arac in ("mevzuat_kart", "mevzuat_madde", "atif_listesi", "dogrula"):
            with self.subTest(arac=arac):
                self.temiz(json.dumps(tanim[arac], ensure_ascii=False))


class Dogrula(Ortak):
    def rapor(self, no, html):
        t = Tasiyici(metin_yaniti(html))
        i = MevzuatIstemcisi(None, tasiyici=t, saat=self.saat.simdi, uyu=self.saat.uyu)
        return dogrula_sozluk(atif_listesi=[{"tur": "madde", "kanun": f"1.5.{no}" if no == "492" else "HMK",
                                             "madde": "1"}], kaynak=ResmiKaynak(None, i))

    def test_rapor_tarih_iddiasiz_linkli(self):
        no, ad, rg, _ = ORNEKLER[0]
        s = self.rapor(no, sayfa(ad, no, rg))
        self.assertEqual(s["kartlar"][0]["sonuc"], "EŞLEŞTİ", s["rapor"])
        for var in linkler(no):
            self.assertIn(var, s["kaynak_linkleri"])
        self.assertIn("Madde metninin ilk satırı", s["rapor"])
        self.assertNotIn("AYM", s["rapor"])
        self.temiz(json.dumps(s, ensure_ascii=False))

    def test_aym_uyarisi_ilk_satir_not_metni_yok(self):
        no, ad, rg, _ = ORNEKLER[0]
        aym = "<tr><td>Anayasa Mahkemesi'nin uydurma iptal kararı</td><td>1</td><td>5/5/2096</td></tr>"
        s = self.rapor(no, sayfa(ad, no, rg, tablo_eki=aym))
        satirlar = s["rapor"].splitlines()
        bas = next(n for n, x in enumerate(satirlar) if x.startswith("### 1. Madde"))
        self.assertEqual(satirlar[bas + 1], f"- {AYM_UYARISI}")
        self.assertEqual(s["rapor"].count("AYM iptal notu"), 1)
        self.assertNotIn("5/5/2096", s["rapor"])
        self.temiz(s["rapor"])


if __name__ == "__main__":
    unittest.main()
