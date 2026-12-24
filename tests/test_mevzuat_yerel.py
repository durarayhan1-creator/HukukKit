"""Yerel dosya (--dosya), zaman aşımında aynı isteğin yinelenmemesi ve bölüm teşhisi testleri. Ağsız; YALNIZ UYDURMA VERİ."""
import _yol  # noqa: F401

import email.generator
import email.policy
import html
import io
import json
import plistlib
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from test_mevzuat_istemci import RG_200, Taban, Tasiyici, metin_yaniti

from hukukkit.hatalar import AgHatasi
from hukukkit.karar.atif import atif_listesi, kart_sozlukten
from hukukkit.karar.tipler import Durum
from hukukkit.mevzuat import komut
from hukukkit.mevzuat.ayristir import ayristir, bolum_raporu
from hukukkit.mevzuat.kart import ESKI_ANAHTARLAR, MevzuatKarti, kart_dosyadan, kart_metni, kart_uret
from hukukkit.mevzuat.tipler import ARAMA_SAYFASI, RG_ANA_SAYFA, YEREL_KAYNAK
from hukukkit.mevzuat.yerel import YerelDosyaHatasi, dosya_oku

HTML = (_yol.FIXTURES / "mevzuat" / "sentetik-kanun.html").read_text(encoding="utf-8")
ADRES = "https://www.mevzuat.gov.tr/anasayfa/MevzuatFihristDetayIframe?MevzuatTur=1&amp;MevzuatNo=9999&amp;MevzuatTertip=5"
TAM_SAYFA = (f'<html><body><h1>Mevzuat Bilgi Sistemi</h1><iframe id="mevzuatDetayIframe" src="{ADRES}"></iframe>'
             '</body></html>')



def iki_zaman_asimi(ileti="ağ hatası: zaman aşımı"):
    """Zaman aşımı + yeniden denemenin zaman aşımı (ag.Erisim zaman aşımında bir kez yeniden dener)."""
    return (AgHatasi(ileti), AgHatasi(ileti))

class Dosyali(unittest.TestCase):
    def setUp(self):
        g = tempfile.TemporaryDirectory()
        self.addCleanup(g.cleanup)
        self.dizin = Path(g.name)

    def yaz(self, ad, icerik):
        yol = self.dizin / ad
        (yol.write_bytes if isinstance(icerik, bytes) else lambda m: yol.write_text(m, encoding="utf-8"))(icerik)
        return yol


class Okuma(Dosyali):
    def test_cerceve_html(self):
        s = dosya_oku(self.yaz("a.html", HTML))
        self.assertEqual((s.bicim, len(s.belge.maddeler)), ("HTML", 6))
        self.assertIsNone(s.sayfa_kimligi)
        self.assertTrue(any("adresi" in n for n in s.notlar))

    def test_tam_sayfa_icerik_yok_acikca_soyler(self):
        s = dosya_oku(self.yaz("tam.html", TAM_SAYFA))
        self.assertEqual(s.belge.maddeler, ())
        self.assertEqual(s.sayfa_kimligi.dize, "1.5.9999")
        self.assertTrue(any("kayıt tam sayfa" in n and "MevzuatFihristDetayIframe" in n for n in s.notlar), s.notlar)
        self.assertIn("madde başı ('MADDE N-') bulunamadı: dosya mevzuat metnini taşımıyor ya da biçimi farklı",
                      bolum_raporu(s.belge))

    def test_tek_dosya_srcdoc(self):
        tek = TAM_SAYFA.replace("></iframe>", f' srcdoc="{html.escape(HTML, quote=True)}"></iframe>')
        s = dosya_oku(self.yaz("tek.html", tek))
        self.assertEqual(len(s.belge.maddeler), 6)
        self.assertIn("srcdoc", s.bicim)
        self.assertEqual(s.sayfa_kimligi.dize, "1.5.9999")

    def test_mhtml(self):
        ileti = MIMEMultipart("related")
        ileti["Snapshot-Content-Location"] = "https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=9999&MevzuatTur=1&MevzuatTertip=5"
        ust = MIMEText(TAM_SAYFA, "html", "utf-8")
        ic = MIMEText(HTML, "html", "utf-8")
        ic["Content-Location"] = ADRES.replace("&amp;", "&")
        ileti.attach(ust)
        ileti.attach(ic)
        tampon = io.BytesIO()
        email.generator.BytesGenerator(tampon, policy=email.policy.SMTP).flatten(ileti)
        s = dosya_oku(self.yaz("k.mhtml", tampon.getvalue()))
        self.assertTrue(s.bicim.startswith("MHTML"), s.bicim)
        self.assertEqual(len(s.belge.maddeler), 6)
        self.assertEqual(s.sayfa_kimligi.dize, "1.5.9999")

    def test_webarchive(self):
        arsiv = {"WebMainResource": {"WebResourceData": TAM_SAYFA.encode()},
                 "WebSubframeArchives": [{"WebMainResource": {"WebResourceData": HTML.encode()}}]}
        s = dosya_oku(self.yaz("k.webarchive", plistlib.dumps(arsiv, fmt=plistlib.FMT_BINARY)))
        self.assertIn("webarchive alt çerçeve 1", s.bicim)
        self.assertEqual(len(s.belge.maddeler), 6)

    def test_okunamayan_dosyalar(self):
        with self.assertRaises(YerelDosyaHatasi):
            dosya_oku(self.dizin / "yok.html")
        with self.assertRaises(YerelDosyaHatasi):
            dosya_oku(self.yaz("d.txt", "düz metin, etiket yok"))
        with self.assertRaises(YerelDosyaHatasi):
            dosya_oku(self.yaz("b.webarchive", b"bplist00bozuk"))

    def test_bolum_raporu_eksikleri_sayar(self):
        b = ayristir("<p><b>UYDURMA</b></p><p><b>MADDE 1-</b> (1) x.<a href='#_ftn3'>[3]</a></p>")
        rapor = " | ".join(bolum_raporu(b))
        self.assertIn("künye bloğu", rapor)
        self.assertIn("yürürlük tablosu başlığı", rapor)
        self.assertIn("1 dipnot işaretinin metni bulunamadı", rapor)
        self.assertEqual(bolum_raporu(ayristir(HTML.encode())), ())


class YerelKart(Dosyali):
    def test_okundu_yerel_yol(self):
        k = kart_dosyadan(self.yaz("a.html", HTML), "1.5.9999", "2")
        self.assertEqual((k.durum, k.kaynak, k.yol), (Durum.OKUNDU, YEREL_KAYNAK, "yerel dosya"))
        self.assertIn("yerel dosyadan alındı", k.durum_nedeni)
        self.assertTrue(k.metin.startswith("MADDE "))
        self.assertTrue(k.aym_iptal)
        self.assertTrue(k.pdf_linki.endswith("1.5.9999.pdf"))
        self.assertEqual(k.rg_linki, "https://www.resmigazete.gov.tr/eskiler/2099/02/20990203.htm")   # künyeden, isteksiz
        # `aciklama` alanı yok; kayıt tarihi bilinmediği kimlik satırında yazılır
        self.assertFalse(hasattr(k, "aciklama"))
        self.assertIn("kaynak: kullanıcı kaydı, yerel dosya (kaydın tarihi bilinmiyor)", kart_metni(k))
        self.assertTrue(any("dosya özeti" in e for e in k.eksik_bolumler))
        self.assertNotIn(str(self.dizin), json.dumps(k.sozluk(), ensure_ascii=False))     # yol karta yazılmaz
        self.assertEqual(kart_sozlukten(k.sozluk()), k)
        eski = dict(k.sozluk(), guncellik="DOĞRULANDI")           # eski çıktı: güncellik anahtarı yok sayılır
        del eski["yol"]
        k2 = MevzuatKarti.sozlukten(eski)
        self.assertEqual(k2.yol, "yerel dosya")                  # eski yerel kart: kaynaktan çıkarılır
        for ad in ESKI_ANAHTARLAR:
            self.assertNotIn(ad, k2.sozluk())

    def test_kimlik_karsilastirmasi(self):
        yol = self.yaz("a.html", HTML)
        self.assertEqual(kart_dosyadan(yol, "9999", "1").durum, Durum.OKUNDU)
        self.assertEqual(kart_dosyadan(yol, "Deneme Usulü Kanunu", "1").durum, Durum.OKUNDU)
        self.assertEqual(kart_dosyadan(yol, "HMK", "1").durum, Durum.YALNIZ_KUNYE)       # kısaltma 6100: numara tutmaz
        self.assertEqual(kart_dosyadan(yol, "1.5.9998", "1").durum, Durum.YALNIZ_KUNYE)
        self.assertEqual(kart_dosyadan(yol, "Başka Kanun", "1").durum, Durum.YALNIZ_KUNYE)
        k = kart_dosyadan(yol, "9999", "1")
        self.assertIsNone(k.kimlik)                               # adres yok, kimlik verilmedi: link uydurulmaz
        self.assertIsNone(k.sayfa_linki)
        self.assertIn("doğrulanamadı", atif_listesi([k]).kaynak_linkleri)
        self.assertIn("kaynak: kullanıcı kaydı, yerel dosya", atif_listesi([k]).kaynak_linkleri)

    def test_tam_sayfada_madde_yok(self):
        k = kart_dosyadan(self.yaz("tam.html", TAM_SAYFA), "1.5.9999", "1")
        self.assertEqual(k.durum, Durum.YALNIZ_KUNYE)
        self.assertTrue(any("kayıt tam sayfa" in e for e in k.eksik_bolumler))


class ZamanAsimi(Taban):
    def test_ayni_istek_yinelenmez(self):
        zaman_asimi = AgHatasi("ağ hatası: zaman aşımı (TimeoutError)")
        i, t = self.kur(*[zaman_asimi] * 4)                       # HTML + bağımsız PDF yedeği, her biri bir yeniden deneme
        k1 = kart_uret(i, "1.5.9999", "1")
        k2 = kart_uret(i, "1.5.9999", "2")
        self.assertEqual(len(t.cagrilar), 4)                      # ikinci kart ağa gitmedi (aynı istekler)
        for k in (k1, k2):
            self.assertEqual(k.durum, Durum.ERISILEMEDI)
            self.assertEqual(k.arama_linki, ARAMA_SAYFASI)
            self.assertIn("--dosya", k.yonerge)
            self.assertIn("tarayıcıda", k.yonerge)
        self.assertIn("yeniden atılmadı", k2.durum_nedeni)
        self.assertIn("ağ hatası", k2.durum_nedeni)
        self.assertEqual(self.saat.uykular, [1.0, 1.0, 1.0])                # HTML ile PDF arasında hız sınırı
        ek = atif_listesi([k1]).ek
        self.assertIn("--dosya ile okutun", ek)

    def test_bagimsiz_istek_hemen_atilir(self):
        i, t = self.kur(*iki_zaman_asimi("ağ hatası: zaman aşımı"), *iki_zaman_asimi("ağ hatası: zaman aşımı"), metin_yaniti(), RG_200)
        self.assertEqual(kart_uret(i, "1.5.9999", "1").durum, Durum.ERISILEMEDI)
        self.assertEqual(kart_uret(i, "1.5.9998", "1").durum, Durum.YALNIZ_KUNYE)   # başka kimlik: ağa gider
        self.assertEqual(len(t.cagrilar), 5)                      # 2 x (ilk + bir yeniden deneme) + 1; RG bağlantısı isteksiz kurulur

    def test_zaman_asimi_engel_kaydi_koymaz(self):
        i, _ = self.kur(*iki_zaman_asimi("ağ hatası: zaman aşımı"), *iki_zaman_asimi("ağ hatası: zaman aşımı"))
        kart_uret(i, "1.5.9999", "1")
        self.assertFalse((self.kok / "durum" / "mevzuat_engel.json").exists())
        i2, t2 = self.kur(metin_yaniti(), RG_200)        # yeni çalıştırma yeniden deneyebilir
        self.assertEqual(kart_uret(i2, "1.5.9999", "1", rg_denetle=True).durum, Durum.OKUNDU)
        self.assertEqual(len(t2.cagrilar), 2)                      # metin + RG HEAD


class Komut(Dosyali):
    def calistir(self, *argv, yanitlar=()):
        t = Tasiyici(*yanitlar)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                kod = komut.main(list(argv), tasiyici=t, uyu=lambda s: None)
            except SystemExit as e:
                kod = e.code
        return kod, out.getvalue(), err.getvalue(), t

    def test_madde_dosya_agsiz(self):
        yol = str(self.yaz("a.html", HTML))
        kod, out, err, t = self.calistir("madde", "1.5.9999", "2", "--dosya", yol)
        self.assertEqual((kod, t.cagrilar), (0, []))
        self.assertIn(f"KAYNAK: {YEREL_KAYNAK}", out)
        self.assertIn("yol: yerel dosya", out)
        self.assertIn("a) Deneme: Uydurma işlemi,", out)
        self.assertNotIn(yol, out)
        kod, out, _, _ = self.calistir("madde", "1.5.9999", "2", "--dosya", yol, "--json")
        veri = json.loads(out)
        self.assertEqual((veri["kaynak"], veri["kimlik_tutarli"], veri["bulundu"]), (YEREL_KAYNAK, True, True))

    def test_kart_dosya_ve_eksik_bolum(self):
        kod, out, _, t = self.calistir("kart", "1.5.9999", "1", "--dosya", str(self.yaz("tam.html", TAM_SAYFA)))
        self.assertEqual((kod, t.cagrilar), (0, []))
        self.assertIn("ayrıştırma: kayıt tam sayfa", out)
        self.assertIn("yol: yerel dosya", out)
        self.assertNotIn("güncellik", out)
        kod, out, _, _ = self.calistir("kart", "1.5.9999", "1", "2", "--dosya", str(self.yaz("a.html", HTML)), "--json")
        self.assertEqual([k["yol"] for k in json.loads(out)["kartlar"]], ["yerel dosya", "yerel dosya"])

    def test_dosya_hatasi_cikis_2(self):
        kod, _, err, t = self.calistir("kart", "1.5.9999", "1", "--dosya", str(self.dizin / "yok.html"))
        self.assertEqual((kod, t.cagrilar), (2, []))
        self.assertIn("--dosya: dosya okunamadı", err)

    def test_zaman_asiminda_yonerge(self):
        kod, out, err, _ = self.calistir("madde", "1.5.9999", "1", "--onbellek", str(self.dizin / "o"),
                                         yanitlar=[*iki_zaman_asimi("ağ hatası: zaman aşımı"), *iki_zaman_asimi("ağ hatası: zaman aşımı")])
        self.assertEqual(kod, 1)
        self.assertIn("YÖNERGE:", err)
        self.assertIn("--dosya", err)


if __name__ == "__main__":
    unittest.main()
