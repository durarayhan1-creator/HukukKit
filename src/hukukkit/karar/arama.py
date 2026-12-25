"""Tek arama arayüzü: Bedesten (Yargıtay, Danıştay, istinaf, yerel, KYB), UYAP Emsal ve Danıştay Karar Arama görünümleri
(istekleri bedesten.adalet.gov.tr/emsal-karar'a gider), Yargıtay Karar Arama sitesi ve Anayasa Mahkemesi (bireysel
başvuru, norm denetimi) birlikte. Ağ yalnız kaynak istemcileri üzerinden kullanılır (her kaynağın kendi hız sınırı ve
engel kaydı; yineleme ag.Erisim'de).

Akış:
  1. Bütün argümanlar istek atılmadan denetlenir (harf/rakam, tarih, adet, mahkeme türü).
  2. Her sorgu ve her kaynak listesi (Bedesten türleri tek liste; UYAP Emsal, Danıştay KA, Yargıtay KA, AYM bireysel
     başvuru ve norm denetimi ayrı listeler) için İLK KADEME TIRNAKLI İFADEdir (sorgu.kademeler; kullanıcı tırnak
     yazmasa da bütün olumlu sözcük dizisi tırnaklanır). Kaynak başına tek istek, KAYNAK_SONUC (10) sonuç (`adet`).
     İfade kaynak başına VE_ESIGI (10) sonuçtan azını verirse VE kademesi (bütün sözcükler zorunlu) EK istek olarak
     denenir; sonuçları ifade sonuçlarının ardına eklenir, tekilleşir (en çok `adet`). VEYA kademesi yoktur. İşleç
     kipinde (AND/OR/NOT) tek kademe. Karşı görüş aramasında VE dolgusu da yoktur (iki tırnaklı ifade birlikte zorunlu).
     Dönem pencereleri, çok sayfalı çekim ve RRF kaldırıldı (`pencere_sayisi`, `pencere_k`, `kaynak_sayfa_sayisi`
     geriye uyum için denetlenir, kullanılmaz).
  3. Sıra: kaynakların SUNUCU sırası. Bedesten, Yargıtay KA ve AYM'de sunucunun alaka sırası; UYAP Emsal ve Danıştay
     KA'da sunucu tarih azalan sıralar (alaka sırası yok). Listeler sıra sırasıyla dönüşümlü birleşir (sira_birlestir:
     her listenin 1. öğesi, sonra 2. öğesi …); kimliğe ve farklı kaynaklarda aynı künyeye göre tekilleşir (ilk görülen
     kalır). Birleşik sıra `alaka_sirasi`dır. Kart sırası siralama.sirala'dadır: kademe → alaka sınıfı → bu sıra (tarih
     anahtar değildir).
  4. En yeni bloğu (ayrı; ana sıraya karışmaz): yalnız ifade kademesiyle, tarih azalan. Bedesten: ifade +
     KARAR_TARIHI desc (tek ek istek, EN_YENI_ADAY sonuç); Yargıtay KA: ifade + tarih_desc (tek ek istek); UYAP Emsal /
     Danıştay KA: ana liste zaten tarih azalan (ek istek yok); AYM: ana listenin ifade sonuçları yerelde tarihe göre
     (sunucuda tarih sıralaması yok; en yeni garanti edilmez). Blok en çok EN_YENI_K (5) karardır; yalnız yerel ölçütle
     ALAKALI adaylar girer (en_yeni_blok); metni okunamayanlar `alaka["en_yeni"]["okunamayan"]`dadır. Ana listede olmayan
     aday `alaka_sirasi=None` taşır; bloğa girmezse sonuçtan çıkar. Özet `alaka["en_yeni"]`dedir. Düz metinle tarih
     sıralaması (eski "yenilik geçişi") yoktur. `yenilik_gecisi=0` bloğu kapatır.
  5. Alaka denetimi: her grupta (Bedesten'de mahkeme türü başına; öteki kaynaklarda liste başına) çağrı başına en çok
     `alaka_metin_sayisi` (10) YENİ metin, grup başına arama boyunca `metin_kotasi` (25; AYM `aym_metin_sayisi` 30,
     öteki 15) metin getir yoluyla (önbellekli, hız sınırlı) okunur ve siralama.alaka_olc ile ölçülür. Seçim
     iki evrelidir: 1) AYM dışındaki grupların en yeni adayları küresel karar tarihi sırasıyla (yeniden eskiye), ALAKALI
     sayısı EN_YENI_K'ye ulaşınca durulur (süre ve kota önce buraya); 2) her grupta ana liste sunucu sırasıyla, kalan
     kotayla. `istek_butcesi` (80) yalnız metin isteklerini durdurur: sayaca aramanın bütün istekleri girer, arama
     istekleri bütçeyle kesilmez. Sunucu eşleşmesi tek başına ALAKALI sayılmaz; metni okunmayan aday ALAKA
     DOĞRULANMADI olur. Bir kaynakta ilk erişim sınırı, ağ ya da kaynak hatasında o kaynağın metin çekimi durur,
     alınanlar korunur, uyarı (EK) yazılır. Özet `AramaSonucu.alaka`dadır; süre dolunca `kismi` notu, devam=true sürdürür.
  6. Metinsiz eleme: Yargıtay KA'da snippet'teki (`ozet_parca`) bütün geçişler yan atıfsa öğe metin okunmadan elenir;
     FUZZY_ONLY öğeleri istemci eler. Sayılar `alaka["elenen_metinsiz"]`dedir. AYM'de hariç terim sunucuda etkisizdir;
     istemcinin bildirdiği `haric_yerel` terimler uyarıya yazılır, yerelde alaka ölçümünde uygulanır.
  7. Tamamlama (kol.TAMAMLAMA; kaynakları kol seçtiyse, yani `mahkeme` verilmediyse): bir kaynak listesi hata verirse (429, ADALET_ERROR, 5xx, bakım → ERİŞİLEMEDİ) bir kez
     denenmiş sayılır, atlanır, bekleme yoklaması yapılmaz; tamamlayıcı kaynak (Yargıtay: Bedesten ↔ Yargıtay KA;
     Danıştay: Bedesten ↔ Danıştay KA; istinaf/yerel: UYAP Emsal) kol listesinde olmasa da aranır. Uyarı:
     "X ERİŞİLEMEDİ; Y ile tamamlandı" (ya da "tamamlanamadı").
  8. Genel kurul sorgusu (kademe 1; `kol` hukuk/ceza/idare/vergi iken): ana listelerden SONRA Bedesten searchDocuments'a
     TEK istek: ilk sorgunun tırnaklı ifadesi + `birimAdi` (GENEL_KURUL_BIRIMI: HGK, CGK, Danıştay İDDK, VDDK).
     Genel kurul kararı var varsayılmaz: sonuç yoksa "genel kurul kararı bulunamadı" uyarısı, kademe 1 boş kalır.
     Gevşetme, VE eki, varyant, ikinci sorgu ve arama katmanında yeniden deneme yoktur. Kaynak hatasında (429, 5xx,
     ERİŞİLEMEDİ, ADALET_ERROR) atlanır, uyarı "genel kurul sorgusu: kaynak hatası, atlandı". Sonuçlar ayrı liste olarak
     birleşir (aynı karar kimlikle tekilleşir), normal alaka ölçütünden geçer; künyeden kademe 1'e düşer (künyesi genel
     kurul olmayan öğe alınmaz, `birim_disi` sayılır). Çalışmaz: kol yok/belirsiz, karşı görüş araması (istek
     bütçesi), `mahkeme` açıkça verilmiş ve kurulun kurumunu (Yargıtay/Danıştay) içermiyor (AYM, istinaf, yerel:
     bu kaynaklarda Yargıtay/Danıştay kurulu yoktur ve kullanıcı kaynağı daraltmıştır), daire/esas/karar süzgeci,
     sayfa > 1, ana sorgu ifade değil (işleç kipi). Durum `alaka["genel_kurul"]`dadır.
Bir liste erişilemezse öteki listelerin sonucu döner; erişilemeyen liste `uyarilar`a yazılır (EK satırı olur). Bütün
listeler erişilemezse ilk hata yükseltilir.
"""
from __future__ import annotations

import contextlib
import dataclasses
import json
import re
import time

from ..ag import YAVAS_BEKLEME
from .anayasa import AnayasaIstemcisi
from .emsal import DanistayIstemcisi, EmsalIstemcisi
from .yargitay_site import YargitaySiteIstemcisi
from .hatalar import AgHatasi, ErisimSiniriHatasi, KararHatasi, KaynakHatasi, SorguReddedildi
from .istemci import (EN_COK_SAYFA_BOYU, EN_COK_SORGU, SIRALAMALAR, VARSAYILAN_SAYFA_BOYU, VARSAYILAN_SIRALAMA,
                      BedestenIstemcisi, _no_coz, _tarih_coz, harf_rakam_var, kaynaklari_coz)
from .sorgu import KADEME_IFADE, kademeler
from .pencere import (DIGER_METIN_KOTASI, alaka_metin_coz, aym_metin_coz, ayar_coz, istek_butcesi_coz,
                      metin_kotasi_coz, sayfa_sayisi_coz, sure_butcesi_coz, yenilik_coz)
from .siralama import (ALAKALI, DOGRULANMADI, KISMEN, SINIFLAR, _alaka, alaka_olc, en_yeni_tarih, kademe_sinifi,
                       makul_tarih, parca_yan_atif)
from .tipler import (KAYNAK_ADI, KAYNAK_AYM, AramaOgesi, AramaSonucu, Kunye, KararMetni, aym_kimlik_coz,
                     site_kimlik_coz, zaman_iso)

KAYNAK_SONUC = 10         # kaynak listesi başına sonuç (adet verilmezse)
VE_ESIGI = 10             # ifade kademesi kaynak başına bundan az sonuç verirse VE kademesi eklenir
EN_YENI_K = 5             # en yeni bloğunda en çok karar
EN_YENI_ADAY = 10         # en yeni bloğu için kaynak başına aday (tarih azalan ek istek sayfa boyu)
EN_YENI_ILKE = ("en yeni bloğu: yalnız tırnaklı ifade (ifade kademesi), karar tarihi azalan, en çok 5; yerel ölçütle "
                "ALAKALI; ana sıraya karışmaz")
AYM_TURLERI_KISA = ("aym_bb", "aym_norm")
EN_COK_SORGULAR = 5
DEVAM_SURUM = 6           # devam kaydının biçim sürümü; başka sürüm ya da eksik alan: kayıt yok sayılır, arama yeniden yapılır
KADEME_SUZGEC = "süzgeç"
# Kademe 1 (genel kurullar) ayrı sorgusu: kol -> (Bedesten türü, searchDocuments `birimAdi` süzgeci). Adlar kaynaktaki
# yazımla aynı olmalıdır ("İdari Dava Daireleri Kurulu" yazımı sonuç vermez).
GENEL_KURUL_BIRIMI = {
    "hukuk": ("yargitay", "Hukuk Genel Kurulu"),
    "ceza": ("yargitay", "Ceza Genel Kurulu"),
    "idare": ("danistay", "İdare Dava Daireleri Kurulu"),
    "vergi": ("danistay", "Vergi Dava Daireleri Kurulu"),
}
_GK_AILESI = {"yargitay": ("yargitay", "yargitay_site"), "danistay": ("danistay", "danistay_ka")}
GK_BULUNAMADI = "genel kurul kararı bulunamadı"
GK_KAYNAK_HATASI = "kaynak hatası, atlandı"
_AYM_ADI = {"aym_bb": "Anayasa Mahkemesi bireysel başvuru", "aym_norm": "Anayasa Mahkemesi norm denetimi"}
_SITE_ADI = {"uyap_emsal": "UYAP Emsal", "danistay_ka": "Danıştay Karar Arama", "yargitay_site": "Yargıtay Karar Arama"}
# Künye tekilleştirmesinde aynı kurum sayılan türler (tekilleştirme hukukkit.daire.AILE kullanır; bu tablo onunla aynı).
EN_COK_BELLEK = 300        # alaka denetiminde çekilen metinlerin süreç içi belleği (kimlik -> KararMetni)
_AILE = {"danistay": "danistay", "danistay_ka": "danistay", "istinaf": "adli", "yerel": "adli", "uyap_emsal": "adli",
         "yargitay": "yargitay", "yargitay_site": "yargitay", "kyb": "kyb", "aym_bb": "aym_bb", "aym_norm": "aym_norm"}


def tekil_anahtarlar(oge: AramaOgesi) -> list[tuple]:
    """Aynı kararı gösteren anahtarlar: kimlik (site öneki atılarak; siteler Bedesten belge kimliği uzayındadır) ve tam
    künye (kurum ailesi, normalleştirilmiş daire, esas, karar, çözülmüş tarih; hukukkit.daire.kunye_anahtari, dogrula ile
    aynı işlev). Künye anahtarı yalnız FARKLI kaynaklardan gelen öğeleri birleştirir (rrf_birlestir)."""
    from ..daire import kunye_anahtari
    site = site_kimlik_coz(oge.kimlik)
    anahtarlar: list[tuple] = [("k", site[1] if site else oge.kimlik)]
    kunye = kunye_anahtari(oge.mahkeme_turu, oge.mahkeme, oge.esas_no, oge.karar_no, oge.karar_tarihi)
    if kunye is not None:
        anahtarlar.append(("kunye",) + kunye)
    return anahtarlar


class KararIstemcisi:
    """Bütün karar kaynaklarını tek arayüzde toplar: `ara`, `getir`, `kunye`, `saat`, `istek_sayisi`.

    Mahkeme türü değerleri (`mahkeme`): yargitay, danistay, istinaf, yerel, kyb (Bedesten); uyap_emsal (UYAP Emsal sitesi);
    danistay_ka (Danıştay Karar Arama sitesi); aym_bb, aym_norm (AYM). Takma adlar: emsal (istinaf + yerel), uyap
    (uyap_emsal), karararama (danistay_ka), aym/bireysel (aym_bb), norm (aym_norm), hepsi. Verilmezse Bedesten türleri.
    Kimlik biçimleri (`getir`): Bedesten belge kimliği, "emsal:<id>", "danistay-ka:<id>", "aym-bb:<uuid>", "aym-nd:<uuid>"."""

    def __init__(self, bedesten: BedestenIstemcisi, aym: AnayasaIstemcisi | None = None, *, saat=None,
                 emsal: EmsalIstemcisi | None = None, danistay: DanistayIstemcisi | None = None,
                 yargitay_site: YargitaySiteIstemcisi | None = None):
        self.bedesten = bedesten
        ortak = dict(bekleme=bedesten.bekleme, saat=bedesten.saat, onbellek_kullan=bedesten.onbellek_kullan)
        self.aym = aym if aym is not None else AnayasaIstemcisi(bedesten.onbellek, **ortak)
        self.emsal = emsal if emsal is not None else EmsalIstemcisi(bedesten)
        self.danistay = danistay if danistay is not None else DanistayIstemcisi(bedesten)
        self.yargitay_site = (yargitay_site if yargitay_site is not None
                              else YargitaySiteIstemcisi(bedesten.onbellek, uyu=bedesten._erisim.uyu, **ortak))
        self.saat = saat or bedesten.saat
        self.metin_bellek: dict[str, KararMetni] = {}     # alaka denetiminde çekilen metinler (kart üretiminde kullanılır)
        self._bitis: float | None = None                  # çağrının süre sınırı (saat() değeri; ara sarmalayıcısı kurar)
        self._liste_bitis: float | None = None            # liste (arama) aşamasının süre sınırı (liste_payi verilince)
        self._sure: int = 0

    @contextlib.contextmanager
    def sure_siniri(self):
        """Blok içindeki isteklerde çağrının süre sınırı (`_bitis`) erişim nesnelerine uygulanır: 429 beklemesi sınırı
        aşacaksa beklenmez, istek zaman aşımı kalan süreyle sınırlanır, süre dolduysa yeniden denenmez."""
        erisimler = self._erisimler()
        eski = [getattr(e, "son_an", None) for e in erisimler]
        for e in erisimler:
            e.son_an = self._bitis
        try:
            yield
        finally:
            for e, v in zip(erisimler, eski):
                e.son_an = v

    def sure_doldu(self) -> bool:
        return self._bitis is not None and self.saat() >= self._bitis

    def liste_suresi_doldu(self) -> bool:
        """Liste (arama) aşamasında yeni liste isteği atılmaz mı: süre doldu ya da liste payı (liste_payi) bitti."""
        return self.sure_doldu() or (self._liste_bitis is not None and self.saat() >= self._liste_bitis)

    @property
    def _onbellek(self):
        return getattr(self.bedesten, "onbellek", None)

    def _durum_oku(self, tur: str, anahtar: str, omur: float) -> dict | None:
        ob = self._onbellek
        if ob is None or not getattr(self.bedesten, "onbellek_kullan", True):
            return None
        try:
            return ob.oku(tur, anahtar, omur)
        except (OSError, ValueError):
            return None

    def _durum_yaz(self, tur: str, anahtar: str, veri: dict) -> None:
        ob = self._onbellek
        if ob is None:
            return
        try:
            ob.yaz(tur, anahtar, veri)
        except (OSError, ValueError, TypeError):
            pass

    def sinif_oku(self, kimlik: str, sorgu: str) -> tuple | None:
        """(karar kimliği + sorgu) için önbellekteki alaka sınıfı (metinden ölçülmüş); yoksa None."""
        from .onbellek import OMUR_KARAR, ozet
        v = self._durum_oku("sinif", ozet("sinif", kimlik, sorgu), OMUR_KARAR)
        if not v or v.get("sinif") not in SINIFLAR:
            return None
        return (v["sinif"], v.get("gecis"), v.get("not"))

    def sinif_yaz(self, kimlik: str, sorgu: str, sinif: str, gecis, notu) -> None:
        from .onbellek import ozet
        if not sorgu or not sorgu.strip():
            return                                  # boş sorgunun sınıfı başka çağrılara yayılmasın
        self._durum_yaz("sinif", ozet("sinif", kimlik, sorgu), {"sinif": sinif, "gecis": gecis, "not": notu})

    @property
    def siteler(self) -> dict:
        return {"uyap_emsal": self.emsal, "danistay_ka": self.danistay, "yargitay_site": self.yargitay_site}

    @property
    def istek_sayisi(self) -> int:
        return (self.bedesten.istek_sayisi + self.aym.istek_sayisi + self.emsal.istek_sayisi
                + self.danistay.istek_sayisi + self.yargitay_site.istek_sayisi)

    def _kaynak(self, kimlik):
        if aym_kimlik_coz(kimlik):
            return self.aym
        site = site_kimlik_coz(kimlik)
        if site:
            return self.siteler[site[0]]
        return self.bedesten

    def getir(self, kimlik) -> KararMetni:
        if isinstance(kimlik, str) and kimlik in self.metin_bellek:
            return self.metin_bellek[kimlik]
        return self._kaynak(kimlik).getir(kimlik)

    def _bellege(self, kimlik: str, karar: KararMetni) -> None:
        self.metin_bellek[kimlik] = karar
        while len(self.metin_bellek) > EN_COK_BELLEK:
            self.metin_bellek.pop(next(iter(self.metin_bellek)))

    def numaradan(self, esas, karar) -> tuple:
        """Resmî kaynağın son günlerde döndürdüğü, bu numaralı kayıtlar (önbellek; ağa gitmez)."""
        islev = getattr(self.bedesten, "numaradan", None)
        return islev(esas, karar) if islev else ()

    def kunye(self, kimlik) -> Kunye | None:
        return self._kaynak(kimlik).kunye(kimlik)

    def metin_onbellekte(self, kimlik) -> bool:
        """Metin süreç belleğinde ya da disk önbelleğinde mi (istek gerektirmez)."""
        if isinstance(kimlik, str) and kimlik in self.metin_bellek:
            return True
        kaynak = self._kaynak(kimlik)
        islev = getattr(kaynak, "metin_onbellekte", None)
        try:
            return bool(islev(kimlik)) if islev else False
        except Exception:                                   # önbellek okunamazsa: istek sayılır
            return False

    def _erisim_anahtari(self, kimlik) -> int:
        """Kimliğin kaynağının erişim nesnesi kimliği (UYAP Emsal ve Danıştay KA Bedesten'inkini paylaşır)."""
        k = self._kaynak(kimlik)
        e = getattr(k, "_erisim", None)
        if e is None and getattr(k, "bedesten", None) is not None:     # UYAP Emsal / Danıştay KA: emsal erişimi
            b = k.bedesten
            e = getattr(b, "_erisim_emsal", None) or getattr(b, "_erisim", None)
        return id(e) if e is not None else id(k)

    def _erisimler(self) -> list:
        """Ayrı engel kayıtlı erişim nesneleri: Bedesten searchDocuments ("karar"), getEmsalKarar/getDocContent ("emsal";
        UYAP Emsal ve Danıştay KA), AYM, Yargıtay KA."""
        sonuc = []
        adaylar = [getattr(self.bedesten, "_erisim", None), getattr(self.bedesten, "_erisim_emsal", None),
                   getattr(self.aym, "_erisim", None), getattr(self.yargitay_site, "_erisim", None)]
        for e in adaylar:
            if e is not None and all(e is not x for x in sonuc):
                sonuc.append(e)
        return sonuc

    # ------------------------------------------------------------------ arama
    def ara(self, sorgu: str | None = None, *, sure_butcesi=None, liste_payi: float | None = None,
            **ayarlar) -> AramaSonucu:
        """Bkz. `_ara`. `sure_butcesi` (sn; None ya da 0 sınırsız; MCP karar_ara varsayılanı 45): çağrının toplam çalışma süresi. Süre dolunca
        yeni arama/metin isteği atılmaz; alınanlarla dönülür, `alaka["kismi"]` notu yazılır; `devam=True` aynı aramayı
        önbellekteki aday listesi ve metinlerle sürdürür. Süre sınırı kaynakların erişim nesnelerine de verilir (429
        beklemesi sınırı aşacaksa beklenmez; istek zaman aşımı kalan süreyle sınırlanır).

        liste_payi (0-1; yalnız süre sınırı varken): liste (arama) aşaması kalan sürenin en çok bu payını kullanır;
        kalanı alaka denetimi metinlerine ayrılır. Pay bitince aranmayan listeler "ARANMADI" olur, devam=true arar
        (karşı görüş: liste aşaması bütçeyi tüketince hiç metin okunmuyor, kartlar DOĞRULANMADI kalıyordu)."""
        if liste_payi is not None and not (isinstance(liste_payi, (int, float)) and 0 < liste_payi <= 1):
            raise ValueError("liste_payi 0 ile 1 arasında olmalı")
        sure = 0 if sure_butcesi is None else sure_butcesi_coz(sure_butcesi)
        eski = (self._bitis, self._sure, self._liste_bitis)
        bitis = self.saat() + sure if sure else None
        if self._bitis is not None and bitis is not None:
            bitis = min(bitis, self._bitis)          # iç içe çağrı (karşı görüş) dış sınırı aşmaz
        elif self._bitis is not None:
            bitis = self._bitis
        self._bitis, self._sure = bitis, (sure or eski[1])
        if liste_payi is not None and bitis is not None:
            simdi = self.saat()
            self._liste_bitis = simdi + max(0.0, bitis - simdi) * liste_payi
        try:
            with self.sure_siniri():
                return self._ara(sorgu, **ayarlar)
        finally:
            self._bitis, self._sure, self._liste_bitis = eski

    def _ara(self, sorgu: str | None = None, *, sorgular=None, mahkeme=None, adet: int | None = None,
            siralama: str = VARSAYILAN_SIRALAMA, tarih_bas=None, tarih_bit=None, sayfa: int = 1, daire=None, esas=None,
            karar=None, pencere_sayisi=None, pencere_k=None, kaynak_sayfa_sayisi=None, alaka_metin_sayisi=None,
            istek_butcesi=None, yenilik: bool | None = None, aym_metin_sayisi=None, kol: str | None = None,
            yerel: bool = False, alaka_denetimi: bool = False, zenginlestir: bool = False,
            alaka_sorgusu: str | None = None, karsi_gorus: bool = False,
            devam: bool = False, metin_kotasi=None, yeni_metin: bool = True,
            yalniz_onbellek: bool = False, haric: frozenset | None = None) -> AramaSonucu | None:
        """Bkz. modül açıklaması. Geçersiz argümanda istek atılmadan `SorguReddedildi`.

        kol (hukuk | ceza | idare | vergi | otomatik; None: kol yok, eski davranış): kaynak seçimi, kol dışı daire
        elemesi ve kademe ataması (karar.kol, karar.kademe). `mahkeme` verilirse kaynak `mahkeme`dir; kol dışı eleme
        yalnız kol açıkça verildiyse yapılır. yerel=True: yerel (birinci derece) kararlar da aranır ve listede kalır.
        alaka_denetimi=True: alaka/tarih modlarında da metin okunur. zenginlestir=True: sözlükteki ilgili terimler ek
        sorgu olur. alaka_sorgusu: alaka ölçümünde gönderilen sorgu yerine kullanılan konu sorgusu (karşı görüş
        araması). karsi_gorus=True: öğeler "karşı görüş" etiketi taşır. yalniz_onbellek=True: ağa gidilmez; aynı
        argümanlarla yapılmış önceki aramanın kaydı önbellekteki metin/sınıflarla döner, kayıt yoksa None. haric
        (`tekil_anahtarlar` kümesi): bu kararlar adaylardan metin okunmadan çıkarılır (karşı görüş: ana listedekiler);
        sayısı `alaka["atlanan_tekrar"]`."""
        liste_sorgu = self._sorgulari_coz(sorgu, sorgular)
        if not all(isinstance(x, bool) for x in (yerel, alaka_denetimi, zenginlestir, devam)):
            raise SorguReddedildi("yerel, alaka_denetimi, zenginlestir ve devam true/false olmalı; istek atılmadı")
        kol_karari = None
        eleme = False
        yan = frozenset()            # yalnız ilk sorguyla aranan kaynaklar (kol.yan_kaynaklar)
        kol_kaynagi = False         # kaynakları kol seçti (mahkeme verilmedi): tamamlama yalnız bu durumda
        if kol is not None:
            from .kol import kaynaklar as kol_kaynaklari, siniflandir, yan_kaynaklar
            from .kol import zenginlestir as _zengin
            kol_karari = siniflandir(liste_sorgu, kol)
            if zenginlestir and liste_sorgu:
                liste_sorgu = self._sorgulari_coz(None, _zengin(liste_sorgu, EN_COK_SORGULAR))
            if mahkeme is None:
                mahkeme = kol_kaynaklari(kol_karari, yerel)
                eleme = kol_kaynagi = True
                yan = yan_kaynaklar(kol_karari)
            else:
                eleme = kol_karari.yontem == "verildi"
        elif zenginlestir and liste_sorgu:
            from .kol import zenginlestir as _zengin
            liste_sorgu = self._sorgulari_coz(None, _zengin(liste_sorgu, EN_COK_SORGULAR))
        if alaka_sorgusu is not None and not isinstance(alaka_sorgusu, str):
            raise SorguReddedildi("alaka_sorgusu metin olmalı; istek atılmadı")
        if adet is None:
            adet = KAYNAK_SONUC
        if isinstance(adet, bool) or not isinstance(adet, int) or not 1 <= adet <= EN_COK_SAYFA_BOYU:
            raise SorguReddedildi(f"adet 1 ile {EN_COK_SAYFA_BOYU} arasında tamsayı olmalı; istek atılmadı")
        if isinstance(sayfa, bool) or not isinstance(sayfa, int) or sayfa < 1:
            raise SorguReddedildi("sayfa 1 ya da daha büyük tamsayı olmalı; istek atılmadı")
        if siralama not in SIRALAMALAR:
            raise SorguReddedildi(f"sıralama {', '.join(SIRALAMALAR)} değerlerinden biri olmalı; istek atılmadı")
        bedesten_turleri, aym_turleri, site_turleri = kaynaklari_coz(mahkeme)
        if daire is not None and not isinstance(daire, str):
            raise SorguReddedildi("daire adı metin olmalı; istek atılmadı")
        daire = (daire or "").strip() or None
        esas_no, karar_no = _no_coz(esas, "esas"), _no_coz(karar, "karar")
        bas, bit = _tarih_coz(tarih_bas, "başlangıç tarihi"), _tarih_coz(tarih_bit, "bitiş tarihi")
        if bas and bit and bas > bit:
            raise SorguReddedildi("başlangıç tarihi bitiş tarihinden sonra olamaz; istek atılmadı")
        suzgec_var = bool(daire or esas_no or karar_no)
        if not liste_sorgu and not suzgec_var:
            raise SorguReddedildi("sorgu boş; istek atılmadı")
        if not liste_sorgu and not bedesten_turleri:
            raise SorguReddedildi("Anayasa Mahkemesi, UYAP Emsal ve Danıştay Karar Arama araması sorgu ister; "
                                  "istek atılmadı")
        # her sorgu için kademeler (istek atmadan): anlamlı parça yoksa ret
        planlar: list[tuple[str, list[tuple[str, str]]]] = []
        for s in liste_sorgu:
            k = kademeler(s)
            if not k:
                raise SorguReddedildi("sorguda aranacak harf ya da rakam yok; istek atılmadı")
            if any(len(m) > EN_COK_SORGU for _, m in k):
                raise SorguReddedildi(f"sorgu çok uzun (en çok {EN_COK_SORGU} karakter); istek atılmadı")
            planlar.append((s, k))
        if not planlar:
            planlar.append(("", [(KADEME_SUZGEC, "")]))

        ayar_coz(pencere_sayisi, pencere_k)          # geriye uyum: denetlenir, kullanılmaz (pencereler kaldırıldı)
        sayfa_sayisi_coz(kaynak_sayfa_sayisi)        # geriye uyum: denetlenir, kullanılmaz (kaynak başına tek sayfa)
        n_metin = alaka_metin_coz(alaka_metin_sayisi)
        n_aym = aym_metin_coz(aym_metin_sayisi, n_metin)
        butce = istek_butcesi_coz(istek_butcesi)
        kota_ust = metin_kotasi_coz(metin_kotasi)
        en_yeni_acik = (yenilik_coz(yenilik) and siralama == "alaka_tarih" and not (esas_no or karar_no)
                        and not karsi_gorus)
        ilk_istek = self.istek_sayisi
        for e in self._erisimler():    # 429 bekleme hakkı ag.Erisim'de (kaynak başına 10 dk'da bir)
            if hasattr(e, "uyari_429"):
                e.uyari_429 = None

        durum_anahtari = _durum_anahtari(liste_sorgu, bedesten_turleri, aym_turleri, site_turleri, adet, siralama, bas, bit,
                                         sayfa, daire, esas_no, karar_no, kol, yerel, zenginlestir,
                                         alaka_sorgusu, karsi_gorus, en_yeni_acik)
        sorgu_sozleri = _sorgu_sozleri(alaka_sorgusu, planlar)
        if yalniz_onbellek:
            kayit = self._devam_oku(durum_anahtari, sorgu_sozleri)
            if kayit is None:
                return None
            return self._devam_et(kayit, durum_anahtari, siralama, n_metin, butce, ilk_istek, n_aym, kota_ust,
                                  alaka_denetimi, adet, sayfa, yeni_metin=False, sorgu_sozleri=sorgu_sozleri)
        onceki = self._devam_oku(durum_anahtari, sorgu_sozleri) if devam else None
        if onceki is not None and onceki.get("tam"):
            return self._devam_et(onceki, durum_anahtari, siralama, n_metin, butce, ilk_istek, n_aym, kota_ust,
                                  alaka_denetimi, adet, sayfa, yeni_metin, sorgu_sozleri=sorgu_sozleri)
        arama_eksik: list[str] = []                         # süre dolduğu için aranmayan listeler
        cagri = int(onceki.get("cagri") or 0) + 1 if onceki else 1
        okunan: dict[str, list[str]] = ({k: list(v) for k, v in onceki["okunan"].items()} if onceki else {})
        devam_notu = None
        if devam and onceki is None:
            devam_notu = ("devam: önceki arama durumu önbellekte bulunamadı (ya da eski biçimde); arama yeniden yapıldı "
                          "(arama yanıtları önbellekteyse ağa gidilmedi)")
        elif onceki is not None:
            devam_notu = f"devam: önceki arama süre dolduğu için eksikti; eksik listeler arandı ({cagri}. çağrı)"

        listeler: list[list[AramaOgesi]] = []
        ozetler: list[dict] = []
        uyarilar: list[str] = []
        hatalar: list[KararHatasi] = []
        toplamlar: list[int | None] = []
        onbellekten: list[bool] = []
        en_yeni_listeleri: list[list[AramaOgesi]] = []
        sayac = {"yan_atif": 0, "fuzzy": 0}
        yan_elenen: set[str] = set()
        haric_yerel: list[tuple[str, str]] = []           # (kaynak adı, terim)
        esik = min(VE_ESIGI, adet)

        def say(r, tur: str) -> None:
            e = getattr(r, "elenen", 0)                      # Yargıtay KA FUZZY_ONLY (istemci eler)
            if isinstance(e, int) and not isinstance(e, bool):
                sayac["fuzzy"] += e
            ad = _AYM_ADI.get(tur) or _SITE_ADI.get(tur) or tur
            for t in getattr(r, "haric_yerel", ()) or ():     # AYM / Yargıtay KA: sunucuya gönderilmeyen hariç terim
                if isinstance(t, str) and (ad, t) not in haric_yerel:
                    haric_yerel.append((ad, t))

        def yan_ele(ogeler, tur: str, olcu: str) -> list[AramaOgesi]:
            """Yargıtay KA: snippet'teki bütün geçişler yan atıfsa öğe metin okunmadan elenir."""
            if tur != "yargitay_site":
                return list(ogeler)
            kalan = []
            for o in ogeler:
                if parca_yan_atif(olcu, getattr(o, "ozet_parca", None)):
                    yan_elenen.add(o.kimlik)
                    sayac["yan_atif"] = len(yan_elenen)
                    continue
                kalan.append(o)
            return kalan

        def yurut(tur: str, kaynak: str, ad: str, sorgu_metni: str, kademe_listesi, cagir) -> bool:
            """Tek kaynak listesi: ilk kademe (ifade) tek istek; sonuç kaynak başına `esik`ten azsa VE kademesi EK
            istek olarak eklenir (tekilleşir, en çok `adet`). Karşı görüşte VE dolgusu yoktur. ERİŞİLEMEDİ: False."""
            ozet = {"kaynak": kaynak, "ad": ad, "tur": tur, "sorgu": sorgu_metni, "kademe": None,
                    "gonderilen_sorgu": None, "toplam": None, "durum": "sonuç yok", "denenen": [], "istek_sayisi": 0}
            ozetler.append(ozet)
            if self.liste_suresi_doldu():
                _aranmadi(ozet, self._sure, arama_eksik)
                return True
            once = self.istek_sayisi
            toplanan: list[AramaOgesi] = []
            gorulen: set[str] = set()
            alinan = 0
            for i, (kademe, gonderilen) in enumerate(kademe_listesi):
                if i > 0:
                    if karsi_gorus or len(toplanan) >= esik:
                        break
                    if self.liste_suresi_doldu():
                        ozet["ve_notu"] = f"VE kademesi aranmadı: süre bütçesi doldu ({self._sure} sn)"
                        break
                ozet["denenen"].append(kademe)
                try:
                    r = cagir(gonderilen)
                except SorguReddedildi:
                    if i == 0:
                        raise
                    ozet["ve_notu"] = "VE kademesi kaynakta uygulanamadı (sorgu reddedildi); istek atılmadı"
                    break
                except KararHatasi as hata:
                    hatalar.append(hata)
                    neden = " ".join(str(hata).split()) or type(hata).__name__
                    ozet["istek_sayisi"] = self.istek_sayisi - once
                    if i == 0:
                        ozet.update(durum="ERİŞİLEMEDİ", kademe=kademe, gonderilen_sorgu=gonderilen or None,
                                    neden=neden)
                        uyarilar.append(f"{ad} araması ({kademe} kademesi): ERİŞİLEMEDİ — {neden}")
                        return not _tamamlanir(hata)
                    ozet["ve_notu"] = f"VE kademesi ERİŞİLEMEDİ — {neden} (ifade sonuçları korunur)"
                    uyarilar.append(f"{ad} araması ({kademe} kademesi): ERİŞİLEMEDİ — {neden} (ifade sonuçları korunur)")
                    break
                alinan += 1
                say(r, tur)
                onbellekten.append(r.onbellekten)
                if i == 0:
                    ozet.update(kademe=kademe, gonderilen_sorgu=gonderilen or None, toplam=r.toplam_bildirilen)
                else:
                    ozet.update(ek_kademe=kademe, ek_sorgu=gonderilen or None, ek_toplam=r.toplam_bildirilen)
                eklenen = 0
                for o in yan_ele(r.ogeler, tur, alaka_sorgusu or sorgu_metni):
                    if len(toplanan) >= adet or o.kimlik in gorulen:
                        continue
                    gorulen.add(o.kimlik)
                    toplanan.append(dataclasses.replace(o, kademe=kademe, gonderilen_sorgu=gonderilen or None))
                    eklenen += 1
                if i > 0:
                    ozet["ek_eklenen"] = eklenen
            ozet["istek_sayisi"] = self.istek_sayisi - once
            t_ilk = ozet.get("toplam")
            toplamlar.append(ozet.get("ek_toplam") if isinstance(ozet.get("ek_toplam"), int) else t_ilk)
            bulundu = bool(toplanan) or (t_ilk or 0) > 0
            ozet.update(durum="bulundu" if bulundu else "sonuç yok", tekil_sonuc=len(toplanan))
            listeler.append(toplanan)
            return True

        def en_yeni_kaydet(ozet: dict, tur: str, ifade_q: str | None, cagir=None, yerel_tarih: bool = False) -> None:
            """En yeni bloğu adayları (yalnız tırnaklı ifade): Bedesten ve Yargıtay KA'da ifade + tarih azalan TEK
            ek istek; UYAP Emsal / Danıştay KA'da ana liste zaten tarih azalan (ek istek yok); AYM'de ana listenin
            ifade sonuçları yerelde tarihe göre."""
            if not en_yeni_acik or ozet.get("durum") != "bulundu":
                return
            if not ifade_q or ozet.get("kademe") != KADEME_IFADE:
                ozet["en_yeni"] = {"durum": "UYGULANMADI", "istek": 0, "sonuc": 0,
                                   "neden": "ifade kademesi yok ya da sonuç vermedi (işleç kipi ya da 0 sonuç)"}
                return
            if cagir is None:
                ana = [o for o in (listeler[-1] if listeler else []) if o.kademe == KADEME_IFADE]
                if yerel_tarih:
                    ana = sorted(ana, key=_tarih_anahtari)
                    yontem = "ana listenin ifade sonuçları yerelde tarihe göre (sunucuda tarih sıralaması yok)"
                else:
                    yontem = "ana liste (sunucu sırası zaten karar tarihi azalan); ek istek yok"
                secilen = ana[:EN_YENI_ADAY]
                ozet["en_yeni"] = {"yontem": yontem, "sonuc": len(secilen), "istek": 0,
                                   "durum": "bulundu" if secilen else "sonuç yok"}
                en_yeni_listeleri.append([dataclasses.replace(o, yenilik=True) for o in secilen])
                return
            bilgi = {"yontem": "ifade + tarih azalan ek istek", "sonuc": 0, "durum": "sonuç yok", "istek": 0,
                     "gonderilen_sorgu": ifade_q}
            ozet["en_yeni"] = bilgi
            if self.liste_suresi_doldu():
                bilgi.update(durum="ARANMADI", neden=f"süre bütçesi doldu ({self._sure} sn)")
                return
            once = self.istek_sayisi
            try:
                r = cagir(ifade_q)
            except SorguReddedildi as hata:
                bilgi.update(durum="UYGULANMADI", neden=" ".join(str(hata).split()))
                return
            except KararHatasi as hata:
                neden = " ".join(str(hata).split()) or type(hata).__name__
                bilgi.update(durum="ERİŞİLEMEDİ", neden=neden, istek=self.istek_sayisi - once)
                uyarilar.append(f"{ozet.get('ad')} en yeni bloğu: ERİŞİLEMEDİ — {neden} (ana liste korunur)")
                return
            say(r, tur)
            secilen = yan_ele(r.ogeler, tur, alaka_sorgusu or ozet.get("sorgu") or "")[:EN_YENI_ADAY]
            bilgi.update(sonuc=len(secilen), durum="bulundu" if secilen else "sonuç yok", istek=self.istek_sayisi - once)
            en_yeni_listeleri.append([dataclasses.replace(o, kademe=KADEME_IFADE, gonderilen_sorgu=ifade_q, yenilik=True)
                                      for o in secilen])

        def bedesten_cagir(turler):
            return lambda q: self.bedesten.arama(q, turler, bas, bit, sayfa, sayfa_boyu=adet, siralama=siralama,
                                                 daire=daire, esas=esas, karar=karar)

        def site_cagir(tur: str):
            if tur in AYM_TURLERI_KISA:
                return lambda q: self.aym.arama(q, tur, sayfa, sayfa_boyu=adet, siralama=siralama, tarih_bas=bas,
                                                tarih_bit=bit)
            return lambda q: self.siteler[tur].arama(q, sayfa, sayfa_boyu=adet, siralama=siralama, tarih_bas=bas,
                                                     tarih_bit=bit)

        def bedesten_listesi(turler, s: str, kademe_listesi, ifade_q) -> bool:
            ad = "Bedesten (" + ", ".join(turler) + ")"
            ok = yurut("bedesten", KAYNAK_ADI, ad, s, kademe_listesi, bedesten_cagir(turler))
            if ok and s:
                en_yeni_kaydet(ozetler[-1], "bedesten", ifade_q, lambda q: self.bedesten.arama(
                    q, turler, bas, bit, 1, sayfa_boyu=EN_YENI_ADAY, siralama="tarih", daire=daire))
            return ok

        def site_listesi(tur: str, s: str, kademe_listesi, ifade_q) -> bool | None:
            kaynak = KAYNAK_AYM if tur in AYM_TURLERI_KISA else self.siteler[tur].kaynak
            ad = _AYM_ADI.get(tur) or _SITE_ADI[tur]
            if suzgec_var:
                neden = "daire/esas/karar süzgeci bu kaynakta uygulanmaz; liste aranmadı"
                ozetler.append({"kaynak": kaynak, "ad": ad, "tur": tur, "sorgu": s, "kademe": None,
                                "gonderilen_sorgu": None, "toplam": None, "durum": "UYGULANMADI", "denenen": [],
                                "neden": neden})
                uyarilar.append(f"{ad}: {neden}")
                return None
            ok = yurut(tur, kaynak, ad, s, kademe_listesi, site_cagir(tur))
            if ok:
                if tur == "yargitay_site":
                    en_yeni_kaydet(ozetler[-1], tur, ifade_q, lambda q: self.siteler[tur].arama(
                        q, 1, sayfa_boyu=EN_YENI_ADAY, siralama="tarih", tarih_bas=bas, tarih_bit=bit))
                else:
                    en_yeni_kaydet(ozetler[-1], tur, ifade_q, None, yerel_tarih=tur in AYM_TURLERI_KISA)
            return ok

        kaynak_sorgu: dict[str, str] = {}
        tamamlama: list[tuple[str, tuple[str, ...]]] = []          # (erişilemeyen liste adı, tamamlayıcı türler)
        for sorgu_sirasi, (s, kademe_listesi) in enumerate(planlar):
            bas_liste, bas_yeni = len(listeler), len(en_yeni_listeleri)
            ifade_q = dict(kademe_listesi).get(KADEME_IFADE)
            planli = set(bedesten_turleri) | set(site_turleri) | set(aym_turleri)
            ek_bedesten: list[str] = []
            ek_site: list[str] = []
            if bedesten_turleri:
                if not bedesten_listesi(bedesten_turleri, s, kademe_listesi, ifade_q) and s and kol_kaynagi:
                    yedek = _tamamlayici(bedesten_turleri)
                    if yedek:
                        tamamlama.append((ozetler[-1]["ad"], yedek))
                        ek_site += [t for t in yedek if t not in planli and t not in ek_site
                                    and t not in _BEDESTEN_TURLERI]
                        planli |= set(yedek)
            sirasi = [t for t in [*site_turleri, *aym_turleri] if sorgu_sirasi == 0 or t not in yan]
            i = 0
            while s and i < len(sirasi + ek_site):
                tur = (sirasi + ek_site)[i]
                i += 1
                if site_listesi(tur, s, kademe_listesi, ifade_q) is False and kol_kaynagi:
                    yedek = _tamamlayici((tur,))
                    if yedek:
                        tamamlama.append((ozetler[-1]["ad"], yedek))
                        yeni = [t for t in yedek if t not in planli]
                        planli |= set(yedek)
                        ek_bedesten += [t for t in yeni if t in _BEDESTEN_TURLERI]
                        ek_site += [t for t in yeni if t not in _BEDESTEN_TURLERI and t not in ek_site]
            if ek_bedesten and s:
                bedesten_listesi(ek_bedesten, s, kademe_listesi, ifade_q)
            for liste in listeler[bas_liste:] + en_yeni_listeleri[bas_yeni:]:
                for o in liste:
                    kaynak_sorgu.setdefault(o.kimlik, alaka_sorgusu if alaka_sorgusu else s)
        yan_adlari = [_AYM_ADI.get(t) or _SITE_ADI[t] for t in [*site_turleri, *aym_turleri] if t in yan]
        if yan_adlari and len(planlar) > 1:
            uyarilar.append(f"{', '.join(yan_adlari)}: yalnız ilk sorguyla arandı (öteki {len(planlar) - 1} sorgu ana "
                            "mahkemede arandı); bu kaynakta başka sorgu için 'mahkeme' belirterek arayın")
        for ad, yedek in tamamlama:
            for t in yedek:
                oz = next((o for o in reversed(ozetler) if o.get("tur") == t or (
                    o.get("tur") == "bedesten" and t in o.get("ad", "") and o.get("ad") != ad)), None)
                adi = _AYM_ADI.get(t) or _SITE_ADI.get(t) or _bedesten_adi(_BEDESTEN_ONEK + t)
                if oz is not None and oz.get("durum") in ("bulundu", "sonuç yok"):
                    uyarilar.append(f"{ad} ERİŞİLEMEDİ; {adi} ile tamamlandı")
                else:
                    uyarilar.append(f"{ad} ERİŞİLEMEDİ; {adi} ile tamamlanamadı ("
                                    f"{(oz or {}).get('durum') or 'aranmadı'})")
        for ad in dict.fromkeys(a for a, _ in haric_yerel):
            uyarilar.append(f"{ad}: hariç terimler sunucuya gönderilmedi (sunucuda etkisiz), alaka ölçümünde yerelde "
                            f"uygulandı: {', '.join(t for a, t in haric_yerel if a == ad)}")
        gk_ozet = None
        if kol_karari is not None:
            s0, k0 = planlar[0]
            gk_liste, gk_ozet, gk_uyari, gk_onbellek = self._genel_kurul(
                kol_karari, kol_kaynagi, bedesten_turleri, site_turleri, karsi_gorus, suzgec_var, sayfa, s0,
                dict(k0).get(KADEME_IFADE), bas, bit, adet, siralama, listeler, ozetler)
            if gk_uyari:
                uyarilar.append(gk_uyari)
            if gk_onbellek is not None:
                onbellekten.append(gk_onbellek)
            if gk_liste:
                listeler.append(gk_liste)
                for o in gk_liste:
                    kaynak_sorgu.setdefault(o.kimlik, alaka_sorgusu if alaka_sorgusu else s0)

        if hatalar and not listeler:
            raise hatalar[0]
        ogeler = sira_birlestir(listeler)
        ogeler = _en_yeni_ekle(ogeler, [o for liste in en_yeni_listeleri for o in liste])
        kol_ozeti = None
        oncelikli: tuple = ()
        if kol_karari is not None:
            from .kademe import kademe_no as _kademe_no
            from .kol import ele
            once = len(ogeler)
            if eleme:
                ogeler, kol_disi, yerel_elenen = ele(ogeler, kol_karari, yerel)
            else:
                kol_disi, yerel_elenen = 0, 0
            yeni_ogeler = []
            for o in ogeler:
                no, ad = _kademe_no(o.mahkeme_turu, o.mahkeme)
                yeni_ogeler.append(dataclasses.replace(o, kademe_no=no, daire_turu=ad, karsi_gorus=karsi_gorus))
            ogeler = yeni_ogeler
            from .kademe import BELIRSIZ_NO
            kol_ozeti = {**kol_karari.sozluk(), "kaynaklar": list(bedesten_turleri) + list(site_turleri)
                         + list(aym_turleri), "eleme": "uygulandı" if eleme else
                         "uygulanmadı (mahkeme verildi, kol otomatik)", "aday": once,
                         "elenen_kol_disi": kol_disi, "elenen_yerel": yerel_elenen,
                         "tur_belirsiz": sum(1 for o in ogeler if o.kademe_no == BELIRSIZ_NO),
                         "yerel": yerel, "karsi_gorus": karsi_gorus}
            if kol_karari.aym_isareti:
                oncelikli = AYM_TURLERI_KISA
        atlanan = 0
        if haric:                            # çıkarılacak kararlara metin hakkı harcanmaz
            once = len(ogeler)
            ogeler = [o for o in ogeler if not any(a in haric for a in tekil_anahtarlar(o))]
            atlanan = once - len(ogeler)
        aday_ogeler = ogeler
        arama_uyarilari = [u for u in uyarilar if isinstance(u, str)]
        ogeler, alaka = self._alaka_denetle(ogeler, kaynak_sorgu, siralama, n_metin, butce, ilk_istek, uyarilar,
                                            n_aym, alaka_denetimi=alaka_denetimi, oncelikli=oncelikli,
                                            kota_ust=kota_ust, okunan=okunan, yeni_metin=yeni_metin)
        bilinen = [t for t in toplamlar if isinstance(t, int)]
        toplam = sum(bilinen) if bilinen and len(bilinen) == len(toplamlar) else None
        kaynaklar = sorted({o["kaynak"] for o in ozetler})
        kaynak_adi = " + ".join(kaynaklar) or KAYNAK_ADI
        alaka = self._kismi_yaz(alaka, arama_eksik, cagri=cagri, devam_notu=devam_notu)
        alaka["atlanan_tekrar"] = atlanan
        elenen = {"yan_atif": sayac["yan_atif"], "fuzzy_only": sayac["fuzzy"]}
        alaka["elenen_metinsiz"] = elenen
        if gk_ozet is not None:
            alaka["genel_kurul"] = gk_ozet
        ogeler, alaka = _en_yeni_uygula(ogeler, alaka, en_yeni_acik)
        if yeni_metin:                           # çıktı sayfası çağrısı devam kaydını ezmez
            self._devam_yaz(durum_anahtari, {
            "surum": DEVAM_SURUM, "tam": not arama_eksik, "cagri": cagri, "ogeler": [dataclasses.asdict(o) for o in aday_ogeler],
            "kaynak_sorgu": kaynak_sorgu, "ozetler": ozetler, "uyarilar": arama_uyarilari, "toplam": toplam,
            "onbellekten": bool(onbellekten) and all(onbellekten), "kaynak": kaynak_adi, "kol": kol_ozeti,
            "oncelikli": list(oncelikli), "okunan": okunan, "atlanan": atlanan, "elenen": elenen,
            "en_yeni_acik": en_yeni_acik, "genel_kurul": gk_ozet}, sorgu_sozleri)
        uyarilar = _uyari_tekille(uyarilar)
        self._uyari_429(uyarilar)
        return AramaSonucu(
            ogeler=tuple(ogeler), toplam_bildirilen=toplam,
            sayfa=sayfa, sayfa_boyu=adet, siralama=siralama, alinma_zamani=zaman_iso(self.saat()),
            onbellekten=bool(onbellekten) and all(onbellekten), kaynak=kaynak_adi,
            uyarilar=tuple(uyarilar), listeler=tuple(ozetler), istek_sayisi=self.istek_sayisi - ilk_istek, alaka=alaka,
            kol=kol_ozeti)

    # ------------------------------------------------------------------ genel kurul sorgusu (kademe 1)
    def _genel_kurul(self, kol_karari, kol_kaynagi: bool, bedesten_turleri, site_turleri, karsi_gorus: bool,
                     suzgec_var: bool, sayfa: int, sorgu: str, ifade_q: str | None, bas, bit, adet: int,
                     siralama: str, listeler: list[list[AramaOgesi]], ozetler: list[dict] = ()):
        """Kademe 1 için TEK istek (modül açıklaması, adım 8). (öğeler, özet, uyarı ya da None, önbellekten ya da None)
        döner. Özet: {"durum", "istek", "sonuc", "birim", "tur", "kol", "gonderilen_sorgu", "toplam", "tekrar",
        "birim_disi", "not"}. Yeniden deneme, gevşetme, VE eki ve ikinci sorgu yoktur."""
        kol = kol_karari.kol
        tur, birim = GENEL_KURUL_BIRIMI.get(kol, (None, None))
        ozet = {"durum": "UYGULANMADI", "istek": 0, "sonuc": 0, "birim": birim, "tur": tur, "kol": kol,
                "gonderilen_sorgu": None, "toplam": None, "tekrar": 0, "birim_disi": 0, "not": None}

        def uygulanmadi(neden: str):
            ozet["not"] = f"genel kurul sorgusu atılmadı: {neden}"
            return [], ozet, None, None

        if birim is None:
            return uygulanmadi("kol belirsiz; hangi kurulun aranacağı belli değil (tek istek kuralı)")
        if karsi_gorus:
            return uygulanmadi("karşı görüş aramasında ayrı genel kurul sorgusu atılmaz (istek bütçesi)")
        if not kol_kaynagi and not (set(_GK_AILESI[tur]) & (set(bedesten_turleri) | set(site_turleri))):
            return uygulanmadi("mahkeme açıkça verildi ve Yargıtay/Danıştay kaynağı içermiyor (AYM, istinaf, yerel)")
        if suzgec_var:
            return uygulanmadi("daire/esas/karar süzgeci verildi")
        if sayfa != 1:
            return uygulanmadi("yalnız ilk sayfada aranır")
        if not sorgu or not ifade_q:
            return uygulanmadi("ana sorgu tırnaklı ifade değil (işleç kipi)")
        ozet["gonderilen_sorgu"] = ifade_q
        etiket = f"genel kurul sorgusu ({birim}, {ifade_q})"
        onceki_hata = next((o for o in ozetler if o.get("tur") == "bedesten" and o.get("durum") == "ERİŞİLEMEDİ"), None)
        if onceki_hata is not None:            # aynı kaynak bu çağrıda hata verdi: istek atılmaz (yeniden deneme yok)
            ozet.update(durum="KAYNAK HATASI", neden=onceki_hata.get("neden"))
            ozet["not"] = (f"{etiket}: {GK_KAYNAK_HATASI} — Bedesten ana listesi bu aramada ERİŞİLEMEDİ; istek "
                           "atılmadı")
            return [], ozet, ozet["not"], None
        if self.sure_doldu():             # tek istek ve en üst kademe: liste payı (liste_payi) dolsa da atılır
            ozet["durum"] = "ARANMADI"
            ozet["not"] = f"{etiket}: aranmadı, süre bütçesi doldu ({self._sure} sn)"
            return [], ozet, ozet["not"], None
        once = self.istek_sayisi
        try:
            r = self.bedesten.arama(ifade_q, [tur], bas, bit, 1, sayfa_boyu=adet, siralama=siralama, daire=birim)
        except SorguReddedildi as hata:
            ozet["istek"] = self.istek_sayisi - once
            return uygulanmadi(" ".join(str(hata).split()))
        except KararHatasi as hata:
            neden = " ".join(str(hata).split()) or type(hata).__name__
            ozet.update(durum="KAYNAK HATASI", istek=self.istek_sayisi - once, neden=neden)
            ozet["not"] = f"{etiket}: {GK_KAYNAK_HATASI} — {neden}"
            return [], ozet, ozet["not"], None
        from ..daire import GENEL_KURUL
        from .kademe import kademe_no as _kademe_no
        ozet.update(istek=self.istek_sayisi - once, toplam=r.toplam_bildirilen)
        gorulen = {o.kimlik for liste in listeler for o in liste}
        secilen: list[AramaOgesi] = []
        for o in r.ogeler:
            if _kademe_no(o.mahkeme_turu, o.mahkeme)[0] != GENEL_KURUL:
                ozet["birim_disi"] += 1            # süzgeç dışı künye: kademe 1'e konmaz
                continue
            if o.kimlik in gorulen:
                ozet["tekrar"] += 1                # ana listede de var (birleştirmede tekilleşir)
            secilen.append(dataclasses.replace(o, kademe=KADEME_IFADE, gonderilen_sorgu=ifade_q))
        ozet["sonuc"] = len(secilen)
        if not secilen:
            ozet["durum"] = "sonuç yok"
            ozet["not"] = f"{etiket}: {GK_BULUNAMADI}"
            return [], ozet, ozet["not"], r.onbellekten
        ozet["durum"] = "bulundu"
        return secilen, ozet, None, r.onbellekten

    # ------------------------------------------------------------------ alaka denetimi
    def _alaka_denetle(self, ogeler: list[AramaOgesi], kaynak_sorgu: dict, siralama: str, n_metin: int, butce: int,
                       ilk_istek: int, uyarilar: list[str], n_aym: int | None = None, *, alaka_denetimi: bool = False,
                       oncelikli: tuple = (), kota_ust: int | None = None,
                       okunan: dict | None = None, yeni_metin: bool = True) -> tuple[list[AramaOgesi], dict]:
        """Her öğeye alaka sınıfı yazar (bkz. modül açıklaması, adım 5); (öğeler, özet) döner. `oncelikli` gruplar
        (ör. sorguda AYM işareti varsa AYM listeleri) metin denetiminde önce işlenir (bütçe önce onlara harcanır)."""
        if n_aym is None:
            n_aym = n_metin
        if kota_ust is None:
            kota_ust = max(n_metin, 0)
        if okunan is None:
            okunan = {}
        sonuc: dict[str, tuple[str, int | None, str]] = {}
        gruplar: dict[str, list[AramaOgesi]] = {}
        for o in ogeler:
            gruplar.setdefault(_grup(o), []).append(o)
        # Metin bütçesi önce üst kademe kaynaklarına harcanır (Yargıtay/Danıştay, sonra istinaf/UYAP Emsal, sonra AYM);
        # `oncelikli` (ör. sorguda AYM işareti) en öne alınır.
        gruplar = dict(sorted(gruplar.items(), key=lambda kv: (kv[0] not in oncelikli, _GRUP_SIRASI.get(kv[0], 50))))
        engel_kaydi: dict[str, list[str]] = {}               # engel nedeni -> grup adları (uyarı bir kez yazılır)
        dokum: list[dict] = []
        durum = {"butce_doldu": False, "sure_doldu": False}
        devreler: list[dict] = []                            # okuma yapılacak grupların durumu (iki evre arasında taşınır)
        for tur, adaylar in gruplar.items():
            bedesten = tur.startswith(_BEDESTEN_ONEK)
            ad = _SITE_ADI.get(tur) or _AYM_ADI.get(tur) or _bedesten_adi(tur)
            tavan = _tavan(tur, kota_ust, n_aym)
            onceki_okunan = okunan.setdefault(tur, [])
            adim = max(n_metin, 0) if yeni_metin else 0     # alaka_metin_sayisi: her grupta çağrı başına yeni metin
            kota = min(adim, max(0, tavan - len(onceki_okunan)))   # bu çağrıda ağa gidecek yeni metin
            bilgi = {"tur": tur, "ad": ad, "aday": len(adaylar), "cekilen": 0, "okunan": 0, "alakali": 0,
                     "onbellekten": 0, "istek": 0, "en_cok": kota, "tavan": tavan, "durum": "tamam"}
            dokum.append(bilgi)
            # Önbellekteki metin (süreç belleği ya da disk) ve önbellekteki sınıf her zaman sınıflanır: kotaya
            # sayılmaz, ağa gitmez. Aynı karar aynı sorguda bir çağrıda ALAKALI, ötekinde DOĞRULANMADI çıkmaz.
            for o in adaylar:
                if o.kimlik in sonuc:
                    continue
                sorgu_o = kaynak_sorgu.get(o.kimlik, "")
                karar = None
                if self.metin_onbellekte(o.kimlik):
                    try:
                        karar = self.getir(o.kimlik)
                    except KararHatasi:
                        karar = None
                if karar is not None and karar.metin and karar.metin.strip():
                    self._bellege(o.kimlik, karar)
                    olcum = alaka_olc(sorgu_o, karar.metin)
                    sonuc[o.kimlik] = (olcum.sinif, olcum.gecis, olcum.not_)
                    self.sinif_yaz(o.kimlik, sorgu_o, olcum.sinif, olcum.gecis, olcum.not_)
                    bilgi["okunan"] += 1
                    bilgi["onbellekten"] += 1
                    bilgi["alakali"] += olcum.sinif == ALAKALI
                    continue
                sakli = self.sinif_oku(o.kimlik, sorgu_o)
                if sakli is not None:
                    sonuc[o.kimlik] = (sakli[0], sakli[1], f"{sakli[2] or ''} (önbellekteki sınıf)".strip())
                    bilgi["onbellekten"] += 1
                    bilgi["alakali"] += sakli[0] == ALAKALI
            if siralama != "alaka_tarih" and not alaka_denetimi:
                for o in adaylar:
                    if o.kimlik not in sonuc:
                        sonuc[o.kimlik] = (DOGRULANMADI, None, f"bu modda metin okunmadı ({siralama} sıralaması; "
                                                             "alaka_denetimi=true ile metin okunur)")
                bilgi["durum"] = f"uygulanmadı ({siralama} sıralaması: bu modda metin okunmadı; alaka_denetimi=true ile okunur)"
                continue
            devreler.append({"tur": tur, "adaylar": adaylar, "bedesten": bedesten, "ad": ad, "tavan": tavan,
                             "onceki_okunan": onceki_okunan, "adim": adim, "kota": kota, "bilgi": bilgi,
                             "engel": None})

        def cek(g: dict, o: AramaOgesi) -> None:
            bilgi = g["bilgi"]
            if self.sure_doldu():
                durum["sure_doldu"] = True
                return
            bilgi["cekilen"] += 1
            once = self.istek_sayisi
            try:
                karar = self.getir(o.kimlik)
            except SorguReddedildi as hata:
                sonuc[o.kimlik] = (DOGRULANMADI, None, f"metin istenemedi: {' '.join(str(hata).split())}")
                return
            except KararHatasi as hata:
                neden = " ".join(str(hata).split()) or type(hata).__name__
                sonuc[o.kimlik] = (DOGRULANMADI, None, f"metin alınamadı (ERİŞİLEMEDİ): {neden}")
                if isinstance(hata, (ErisimSiniriHatasi, AgHatasi, KaynakHatasi)):
                    g["engel"] = neden                  # ilk ağ/kaynak hatasında bu kaynağın metin çekimi durur
                return
            finally:
                bilgi["istek"] += self.istek_sayisi - once
            self._bellege(o.kimlik, karar)
            g["onceki_okunan"].append(o.kimlik)
            if karar.metin is None or not karar.metin.strip():
                sonuc[o.kimlik] = (DOGRULANMADI, None, f"metin okunamadı: {karar.neden or 'metin boş'}")
                return
            bilgi["okunan"] += 1
            sorgu_o = kaynak_sorgu.get(o.kimlik, "")
            olcum = alaka_olc(sorgu_o, karar.metin)
            if olcum.sinif == ALAKALI:
                bilgi["alakali"] += 1
            sonuc[o.kimlik] = (olcum.sinif, olcum.gecis, olcum.not_)
            self.sinif_yaz(o.kimlik, sorgu_o, olcum.sinif, olcum.gecis, olcum.not_)

        def dur(g: dict) -> bool:
            bilgi = g["bilgi"]
            if not durum["sure_doldu"] and bilgi["cekilen"] < g["kota"] and self.sure_doldu():
                durum["sure_doldu"] = True
            return bool(g["engel"]) or bilgi["cekilen"] >= g["kota"] or durum["sure_doldu"]

        def uygun(g: dict, o: AramaOgesi) -> bool:
            # Bütçe yalnız ağa gidecek metin isteğini durdurur: önbellekteki (süreç belleği ya da disk) metin sayılmaz.
            if o.kimlik in sonuc or dur(g):
                return False
            if self.istek_sayisi - ilk_istek >= butce and not self.metin_onbellekte(o.kimlik):
                durum["butce_doldu"] = True
                return False
            return True

        # Seçim iki evrelidir (bütün kaynaklarda aynı; sunucu eşleşmesi tek başına ALAKALI sayılmaz):
        # 1) en yeni bloğu: BÜTÜN grupların `yenilik` adayları küresel karar tarihi sırasıyla (yeniden eskiye) okunur;
        #    küresel ALAKALI sayısı EN_YENI_K'ye ulaşınca durulur. Süre ve kota önce buna harcanır.
        # 2) ana liste: her grupta sunucu sırasıyla, grubun kalan kotasıyla. Kota/bilgi/engel durumu evreler arası
        #    taşınır.
        #    AYM grupları 1. evreye girmez (kademe 5; sunucuda tarih sıralaması yok, en yeni garanti edilmez): AYM
        #    metinleri 2. evrede kendi grup sırasıyla okunur.
        yeni_adaylar = sorted(((g, o) for g in devreler if g["tur"] not in _AYM_ADI
                               for o in g["adaylar"] if o.yenilik),
                              key=lambda go: _tarih_anahtari(go[1]))
        for g, o in yeni_adaylar:
            if durum["sure_doldu"] or sum(1 for _, x in yeni_adaylar
                                          if sonuc.get(x.kimlik, (None,))[0] == ALAKALI) >= EN_YENI_K:
                break
            if dur(g):
                continue
            if uygun(g, o):
                cek(g, o)
        for g in devreler:
            ana_sira = sorted((o for o in g["adaylar"] if o.alaka_sirasi is not None), key=_alaka)
            for o in ana_sira:
                if dur(g):
                    break
                if uygun(g, o):
                    cek(g, o)
        for g in devreler:
            tur, adaylar, bedesten, ad, tavan = g["tur"], g["adaylar"], g["bedesten"], g["ad"], g["tavan"]
            onceki_okunan, adim, kota, bilgi = g["onceki_okunan"], g["adim"], g["kota"], g["bilgi"]
            engel = g["engel"]
            if engel:
                bilgi["durum"] = f"ERİŞİLEMEDİ — {engel}"
                anahtar = self._erisim_anahtari(adaylar[0].kimlik)    # ortak engel kaydı: uyarı bir kez
                if anahtar not in engel_kaydi:
                    engel_kaydi[anahtar] = (engel, [])
                    uyarilar.append(("alaka", anahtar))      # yer tutucu: grup adları sonda tek satırda yazılır
                engel_kaydi[anahtar][1].append(ad)
            elif durum["sure_doldu"] and bilgi["cekilen"] < kota:
                bilgi["durum"] = f"süre bütçesi doldu ({self._sure} sn)"
            elif durum["butce_doldu"]:
                bilgi["durum"] = f"istek bütçesi doldu ({butce})"
            okunmayan = 0
            for o in adaylar:
                if o.kimlik not in sonuc:
                    okunmayan += 1
                    if engel:
                        neden = f"metin çekilmedi: kaynak erişilemedi ({engel})"
                    elif durum["sure_doldu"] and bilgi["cekilen"] < kota:
                        neden = f"metin çekilmedi: süre bütçesi doldu ({self._sure} sn); devam=true ile sürer"
                    elif durum["butce_doldu"] and bilgi["cekilen"] < kota:
                        neden = f"metin çekilmedi: istek bütçesi doldu ({butce}); devam=true ile sürer"
                    elif adim == 0 and not yeni_metin:
                        neden = "metin çekilmedi (çıktı sayfası çağrısında yeni metin okunmaz; önbellektekiler sınıflandı)"
                    elif adim == 0:
                        neden = "metin çekilmedi (kaynak başına en çok 0 metin)"
                    elif len(onceki_okunan) >= tavan:
                        neden = f"metin çekilmedi: metin kotası doldu (kaynak başına en çok {tavan} metin)"
                    else:
                        neden = (f"metin çekilmedi: bu çağrıda kaynak başına en çok {adim} yeni metin "
                                 f"(kota {len(onceki_okunan)}/{tavan}); devam=true ile sürer")
                    if bedesten:
                        neden += f"; sunucu eşleşmesi tek başına alaka sayılmaz ({kademe_sinifi(o.kademe)[1]})"
                    sonuc[o.kimlik] = (DOGRULANMADI, None, neden)
            bilgi["okunmayan"] = okunmayan
            bilgi["toplam_okunan"] = len(onceki_okunan)
            bilgi["devam_mumkun"] = bool(okunmayan and not engel and adim > 0 and len(onceki_okunan) < tavan)
        for i, u in enumerate(uyarilar):
            if isinstance(u, tuple) and u[0] == "alaka":
                neden, adlar = engel_kaydi[u[1]]
                uyarilar[i] = f"{', '.join(adlar)} alaka denetimi: ERİŞİLEMEDİ — {neden} (alınan metinler korunur)"
        yeni = []
        for o in ogeler:
            sinif, gecis, notu = sonuc[o.kimlik]
            yeni.append(dataclasses.replace(o, alaka_sinifi=sinif, alaka_gecis=gecis, alaka_notu=notu))
        sayim = {c: sum(1 for o in yeni if o.alaka_sinifi == c) for c in SINIFLAR}
        ozet = {"ilke": "ana liste: kademe → alaka sınıfı → ALAKALI içinde karar tarihi yeniden→eskiye (aynı tarihte "
                        "sunucu sırası); öteki sınıflarda kaynak sunucu sırası (ALAKALI gösterilir; KISMEN ve ALAKA "
                        "DOĞRULANMADI yalnız sayılır); en yeni ayrı bloktur",
                "en_yeni_alakali_tarih": en_yeni_tarih(yeni, (ALAKALI,)),
                "en_yeni_kismen_tarih": en_yeni_tarih(yeni, (KISMEN,)),
                "siniflar": sayim, "metin_sayisi": n_metin, "aym_metin_sayisi": n_aym, "istek_butcesi": butce,
                "metin_kotasi": kota_ust,
                "okunan_metin": sum(d["okunan"] for d in dokum),
                "okunan_alakali": sum(d["alakali"] for d in dokum),
                "onbellekten_siniflanan": sum(d.get("onbellekten", 0) for d in dokum),
                "okunmayan_aday": sum(d.get("okunmayan", 0) for d in dokum),
                "devam_mumkun": any(d.get("devam_mumkun") for d in dokum),
                "sure_doldu": bool(durum["sure_doldu"]),
                "metin_denetimi": dokum}
        if any(d["tur"] in _AYM_ADI for d in dokum):
            ozet["aym_notu"] = "AYM'de tarih sıralı arama yok; en yeni karar garanti edilmez."
        return yeni, ozet

    # ------------------------------------------------------------------ süre bütçesi ve kademeli okuma (devam)
    def _uyari_429(self, uyarilar: list[str]) -> None:
        for e in self._erisimler():
            metin = getattr(e, "uyari_429", None)     # yinelenen istek de 429 ise yalnız hata iletisi yazılır
            if metin:
                yavas = getattr(e, "yavas_bekleme", None)       # Bedesten 8 sn, öteki kaynaklar 2 sn (ag.YAVAS_ARALIGI)
                aralik = yavas() if callable(yavas) else YAVAS_BEKLEME
                uyarilar.append(f"{_ERISIM_ADI.get(e.ad, e.ad)}: {metin}; bu kaynakta istek aralığı 30 dk boyunca "
                                f"{aralik:g} sn")

    def _devam_oku(self, anahtar: str, sorgu_sozleri: tuple = ()) -> dict | None:
        v = self._durum_oku("devam", anahtar, OMUR_DEVAM)
        if not isinstance(v, dict) or not isinstance(v.get("ogeler"), list):
            return None
        v = _sorgu_ac(v, sorgu_sozleri)
        return v if _devam_gecerli(v) else None

    def _devam_yaz(self, anahtar: str, veri: dict, sorgu_sozleri: tuple = ()) -> None:
        veri = _sorgu_gizle(veri, sorgu_sozleri)        # sorgu metni diske yazılmaz (onbellek.py başlığı)
        try:
            json.dumps(veri, ensure_ascii=False)
        except (TypeError, ValueError):
            return
        self._durum_yaz("devam", anahtar, veri)

    def _kismi_yaz(self, alaka: dict, arama_eksik: list[str], *, cagri: int, devam_notu: str | None = None) -> dict:
        """Kısmî sonuç notu: süre doldu ya da çağrı metin sınırı nedeniyle okunmayan aday kaldıysa."""
        alaka = dict(alaka)
        alaka["cagri"] = cagri
        if devam_notu:
            alaka["devam_notu"] = devam_notu
        n, m = alaka.get("okunan_metin", 0), alaka.get("okunmayan_aday", 0)
        sure = alaka.get("sure_doldu") or bool(arama_eksik)
        if sure:
            neden = "süre doldu"
        elif alaka.get("devam_mumkun"):
            neden = f"bu çağrıda kaynak başına en çok {alaka.get('metin_sayisi')} yeni metin okundu"
        elif any(d.get("okunmayan") and d.get("toplam_okunan", 0) >= d.get("tavan", 0)
                 for d in alaka.get("metin_denetimi") or ()):
            neden = "metin kotası doldu"
        else:
            return alaka
        devam_var = bool(arama_eksik) or bool(alaka.get("devam_mumkun"))
        metin = f"kısmî: {neden}; {n} metin okundu, {m} aday okunmadı"
        metin += "; devam için devam=true" if devam_var else ("" if neden == "metin kotası doldu" else "; metin kotası doldu")
        if arama_eksik:
            metin += f"; aranmayan listeler: {', '.join(arama_eksik)}"
        alaka["kismi"] = {"neden": neden, "okunan_metin": n, "okunmayan_aday": m, "devam": devam_var,
                          "aranmayan_listeler": list(arama_eksik), "not": metin}
        return alaka

    def _devam_et(self, onceki: dict, anahtar: str, siralama: str, n_metin: int, butce: int, ilk_istek: int,
                  n_aym: int, kota_ust: int, alaka_denetimi: bool, adet: int, sayfa: int,
                  yeni_metin: bool = True, *, sorgu_sozleri: tuple = ()) -> AramaSonucu:
        """devam=true: önbellekteki aday listesiyle yeni arama atmadan sıradaki metin grubunu okur."""
        ogeler = [_devam_ogesi(d) for d in onceki["ogeler"]]
        kaynak_sorgu = {k: v for k, v in (onceki.get("kaynak_sorgu") or {}).items() if isinstance(v, str)}
        okunan = {k: list(v) for k, v in (onceki.get("okunan") or {}).items() if isinstance(v, list)}
        cagri = int(onceki.get("cagri") or 1) + (1 if yeni_metin else 0)   # çıktı sayfası gezmek çağrı saymaz
        uyarilar: list = []
        sonuc_ogeler, alaka = self._alaka_denetle(ogeler, kaynak_sorgu, siralama, n_metin, butce, ilk_istek, uyarilar,
                                                  n_aym, alaka_denetimi=alaka_denetimi,
                                                  oncelikli=tuple(onceki.get("oncelikli") or ()), kota_ust=kota_ust,
                                                  okunan=okunan, yeni_metin=yeni_metin)
        alaka = self._kismi_yaz(alaka, [], cagri=cagri,
                                devam_notu=f"devam: {cagri}. çağrı; aday listesi önbellekten (yeni arama atılmadı)")
        alaka["atlanan_tekrar"] = onceki["atlanan"] if type(onceki.get("atlanan")) is int else 0
        elenen = onceki.get("elenen")
        alaka["elenen_metinsiz"] = (elenen if isinstance(elenen, dict) else {"yan_atif": 0, "fuzzy_only": 0})
        if isinstance(onceki.get("genel_kurul"), dict):       # devam: genel kurul sorgusu yinelenmez, önceki durum
            g = onceki["genel_kurul"]
            alaka["genel_kurul"] = {**g, "onceki_istek": g.get("istek", 0), "istek": 0, "devam": True}
        sonuc_ogeler, alaka = _en_yeni_uygula(sonuc_ogeler, alaka, onceki.get("en_yeni_acik") is True)
        if yeni_metin:
            yeni = dict(onceki)
            yeni.update(cagri=cagri, okunan=okunan)
            self._devam_yaz(anahtar, yeni, sorgu_sozleri)
        uyarilar = list(onceki.get("uyarilar") or []) + _uyari_tekille(uyarilar)
        self._uyari_429(uyarilar)
        return AramaSonucu(
            ogeler=tuple(sonuc_ogeler), toplam_bildirilen=onceki.get("toplam"), sayfa=sayfa, sayfa_boyu=adet,
            siralama=siralama, alinma_zamani=zaman_iso(self.saat()), onbellekten=True,
            kaynak=onceki.get("kaynak") or KAYNAK_ADI, uyarilar=tuple(uyarilar),
            listeler=tuple(onceki.get("ozetler") or ()), istek_sayisi=self.istek_sayisi - ilk_istek, alaka=alaka,
            kol=onceki.get("kol"))

    @staticmethod
    def _sorgulari_coz(sorgu, sorgular) -> list[str]:
        ham: list = []
        if sorgu is not None:
            if not isinstance(sorgu, str):
                raise SorguReddedildi("sorgu metin olmalı; istek atılmadı")
            ham.append(sorgu)
        if sorgular is not None:
            if isinstance(sorgular, str) or not isinstance(sorgular, (list, tuple)):
                raise SorguReddedildi("sorgular metin listesi olmalı; istek atılmadı")
            ham.extend(sorgular)
        sonuc: list[str] = []
        for s in ham:
            if not isinstance(s, str):
                raise SorguReddedildi("sorgular metin listesi olmalı; istek atılmadı")
            s = " ".join(s.split())
            if not s:
                continue
            if not harf_rakam_var(s):
                raise SorguReddedildi("sorguda harf ya da rakam yok; istek atılmadı")
            if len(s) > EN_COK_SORGU:
                raise SorguReddedildi(f"sorgu çok uzun (en çok {EN_COK_SORGU} karakter); istek atılmadı")
            if s not in sonuc:
                sonuc.append(s)
        if len(sonuc) > EN_COK_SORGULAR:
            raise SorguReddedildi(f"en çok {EN_COK_SORGULAR} sorgu verilebilir; istek atılmadı")
        return sonuc


from .onbellek import OMUR_DEVAM  # noqa: E402  (devam=true: aday listesi ve okunan metin kaydının ömrü)
_YARGITAY_BAM_GRUPLARI = frozenset({"bedesten:yargitay", "yargitay_site", "bedesten:istinaf", "uyap_emsal"})


_BEDESTEN_TURLERI = frozenset({"yargitay", "danistay", "istinaf", "yerel", "kyb"})
_TAMAMLAMA_YEDEK = {"yargitay": ("yargitay", "yargitay_site"), "danistay": ("danistay", "danistay_ka"),
                    "istinaf": ("uyap_emsal",), "yerel": ("uyap_emsal",)}   # karar.kol.TAMAMLAMA yoksa


def _tamamlanir(hata) -> bool:
    """Tamamlayıcı kaynağa geçilen hatalar: 429, 5xx, ADALET_ERROR (KaynakHatasi), bakım/HTML sayfası ve bunların
    ortak engel kaydı. CAPTCHA/doğrulama, giriş duvarı, 401/403, ağ hatası ve zaman aşımı tamamlama başlatmaz."""
    if isinstance(hata, KaynakHatasi):
        return True
    if not isinstance(hata, ErisimSiniriHatasi):
        return False
    neden = str(getattr(hata, "neden", "") or hata)
    if "doğrulama" in neden or "giriş" in neden or "oturum" in neden:
        return False
    kod = getattr(hata, "durum_kodu", None)
    if kod == 429 or (isinstance(kod, int) and 500 <= kod < 600):
        return True
    return any(x in neden for x in ("bakım", "çok fazla istek", "HTTP 429", "HTTP 5", "ADALET_ERROR"))


def _tamamlama_tablosu() -> dict:
    try:
        from .kol import TAMAMLAMA
    except ImportError:
        return _TAMAMLAMA_YEDEK
    return TAMAMLAMA if isinstance(TAMAMLAMA, dict) else _TAMAMLAMA_YEDEK


def _tamamlayici(turler) -> tuple[str, ...]:
    """Erişilemeyen türlerin tamamlayıcıları (kol.TAMAMLAMA; türlerin kendisi hariç, sıra korunur). Site/KA türü
    erişilemezse ters yön: o türü tamamlayan Bedesten türü (ör. yargitay_site -> yargitay)."""
    tablo = _tamamlama_tablosu()
    sonuc: list[str] = []
    for t in turler:
        adaylar = list(tablo.get(t, ()))
        # ters yön yalnız karşılıklı çiftlerde (kaydın ilk öğesi türün kendisi: yargitay ↔ yargitay_site,
        # danistay ↔ danistay_ka); UYAP Emsal erişilemezse istinaf/yerel Bedesten'e geçilmez
        adaylar += [k for k, v in tablo.items() if t in v and k != t and k in _BEDESTEN_TURLERI and v and v[0] == k]
        for c in adaylar:
            if c not in turler and c not in sonuc:
                sonuc.append(c)
    return tuple(sonuc)


def sira_birlestir(listeler: list[list[AramaOgesi]]) -> list[AramaOgesi]:
    """Ana liste: kaynak listeleri SUNUCU SIRASIYLA dönüşümlü birleşir (her listenin 1. öğesi, sonra 2.
    öğesi …; aynı sırada liste sırası). Puanlama yoktur. Tekilleştirme `tekil_anahtarlar` ile: kimlik, ya da FARKLI
    kaynaklarda aynı künye (ilk görülen kalır). Dönen öğelerde `alaka_sirasi` 1'den başlar."""
    esle: dict[tuple, str] = {}
    kaynagi: dict[str, str] = {}
    sonuc: list[AramaOgesi] = []
    en_uzun = max((len(x) for x in listeler), default=0)
    for sira in range(en_uzun):
        for liste in listeler:
            if sira >= len(liste):
                continue
            oge = liste[sira]
            anahtarlar = tekil_anahtarlar(oge)
            if any(a in esle and (a[0] == "k" or kaynagi[esle[a]] != oge.kaynak) for a in anahtarlar):
                continue
            for a in anahtarlar:
                esle.setdefault(a, oge.kimlik)
            kaynagi[oge.kimlik] = oge.kaynak
            sonuc.append(dataclasses.replace(oge, alaka_sirasi=len(sonuc) + 1))
    return sonuc


def rrf_birlestir(listeler: list[list[AramaOgesi]], k: int = 60) -> list[AramaOgesi]:
    """Geriye uyum adı (karar.__init__ ve eski çağıranlar): `sira_birlestir`. Puanlama yoktur;
    `k` yok sayılır."""
    return sira_birlestir(listeler)


def _en_yeni_ekle(ogeler: list[AramaOgesi], adaylar: list[AramaOgesi]) -> list[AramaOgesi]:
    """En yeni adaylarını ana listeye KARIŞTIRMADAN ekler: ana listede olan (kimlik ya da farklı kaynakta künye) öğe
    `yenilik=True` işaretlenir; olmayan, `alaka_sirasi=None` ve `yenilik=True` ile listenin sonuna girer (yalnız
    bloğa aday; ana sıraya girmez)."""
    if not adaylar:
        return ogeler
    ana: dict[tuple, int] = {}
    for i, o in enumerate(ogeler):
        for a in tekil_anahtarlar(o):
            ana.setdefault(a, i)
    sonuc = list(ogeler)
    ek: list[AramaOgesi] = []
    ek_anahtar: set[tuple] = set()
    for o in adaylar:
        anahtarlar = tekil_anahtarlar(o)
        i = next((ana[a] for a in anahtarlar if a in ana and (a[0] == "k" or sonuc[ana[a]].kaynak != o.kaynak)), None)
        if i is not None:
            sonuc[i] = dataclasses.replace(sonuc[i], yenilik=True)
            continue
        if any(a in ek_anahtar for a in anahtarlar):
            continue
        ek_anahtar.update(anahtarlar)
        ek.append(dataclasses.replace(o, alaka_sirasi=None, yenilik=True))
    return sonuc + ek


def en_yeni_blok(ogeler) -> list:
    """En yeni bloğu: `yenilik` adaylarından tarih azalan, en çok EN_YENI_K; yalnız yerel ölçütle ALAKALI
    adaylar. Metni okunmamış (ALAKA DOĞRULANMADI) ya da ALAKALI çıkmayan (KISMEN) aday girmez; okunamayanlar
    `alaka["en_yeni"]["okunamayan"]`da listelenir (_en_yeni_uygula)."""
    adaylar = [o for o in ogeler if o.yenilik and makul_tarih(o) is not None and o.alaka_sinifi == ALAKALI]
    adaylar.sort(key=_tarih_anahtari)
    return adaylar[:EN_YENI_K]


def _en_yeni_uygula(ogeler: list[AramaOgesi], alaka: dict, acik: bool) -> tuple[list[AramaOgesi], dict]:
    """Bloğu hesaplar, `alaka["en_yeni"]`e yazar; bloğa girmeyen yalnız-aday öğeler sonuçtan çıkar (devam kaydında
    kalır)."""
    alaka = dict(alaka)
    if not acik:
        alaka["en_yeni"] = {"durum": "UYGULANMADI", "blok": [], "yalniz_blok": [], "ilke": EN_YENI_ILKE,
                            "neden": "yalnız alaka_tarih sıralamasında, esas/karar süzgeci ve karşı görüş dışında; "
                                     "yenilik_gecisi kapalı olabilir"}
        return ogeler, alaka
    blok = en_yeni_blok(ogeler)
    kimlikler = [o.kimlik for o in blok]
    yalniz = [o.kimlik for o in blok if o.alaka_sirasi is None]
    aday = sum(1 for o in ogeler if o.yenilik)
    # Okunamayan: blok sınırına girecekken (bloğun en eski kararından yeni ya da blok dolmamışken) metni okunmadığı
    # için ALAKA DOĞRULANMADI kalıp dışarıda kalan adaylar. Metni okunup ölçütle geçişi 0 çıkan (alaka_gecis 0) aday
    # okunamayan değildir (en_yeni_blok'un eski ayrımı: geçiş bilinmiyor = alaka_gecis None).
    sinir = _tarih_anahtari(blok[-1]) if len(blok) >= EN_YENI_K else None
    okunamayan = [{"kimlik": o.kimlik, "karar_tarihi": o.karar_tarihi, "neden": o.alaka_notu or "metin okunmadı"}
                  for o in sorted(ogeler, key=_tarih_anahtari)
                  if o.yenilik and makul_tarih(o) is not None and o.alaka_sinifi == DOGRULANMADI
                  and o.alaka_gecis is None and (sinir is None or _tarih_anahtari(o) < sinir)]
    alaka["en_yeni"] = {"durum": "bulundu" if blok else "sonuç yok", "blok": kimlikler, "yalniz_blok": yalniz,
                        "aday": aday, "ilke": EN_YENI_ILKE, "okunamayan": okunamayan}
    if okunamayan:
        alaka["en_yeni"]["not"] = (f"{len(okunamayan)} en yeni adayının metni okunamadığı için blok dışında kaldı"
                                   + ("; devam=true ile okunabilir" if alaka.get("devam_mumkun") else ""))
    kalan = set(kimlikler)
    sonuc = [o for o in ogeler if o.alaka_sirasi is not None or o.kimlik in kalan]
    alaka["siniflar"] = {c: sum(1 for o in sonuc if o.alaka_sinifi == c) for c in SINIFLAR}   # çıkanlar sayılmaz
    alaka["en_yeni_alakali_tarih"] = en_yeni_tarih(sonuc, (ALAKALI,))
    alaka["en_yeni_kismen_tarih"] = en_yeni_tarih(sonuc, (KISMEN,))
    return sonuc, alaka


def _tavan(tur: str, kota_ust: int, n_aym: int) -> int:
    """Grubun arama başına toplam metin kotası: Yargıtay/BAM `metin_kotasi`, AYM `aym_metin_sayisi`, öteki 15."""
    if tur in _AYM_ADI:
        return n_aym
    if tur in _YARGITAY_BAM_GRUPLARI:
        return kota_ust
    return DIGER_METIN_KOTASI


def _aranmadi(ozet: dict, sure: int, eksik: list[str]) -> None:
    ozet.update(durum="ARANMADI", neden=f"süre bütçesi doldu ({sure} sn); devam=true ile aranır")
    if ozet.get("ad") not in eksik:
        eksik.append(ozet.get("ad"))


def _devam_ogesi(d: dict) -> AramaOgesi:
    """Devam kaydındaki sözlükten arama öğesi; bilinmeyen (yeni sürüm) alanlar atlanır."""
    alanlar = {f.name for f in dataclasses.fields(AramaOgesi)}
    return AramaOgesi(**{k: v for k, v in d.items() if k in alanlar})


_ALAN_TURU = {"str": str, "int": int, "bool": bool}


def _ogesi_turleri_uygun(o: AramaOgesi) -> bool:
    """Diskten okunan öğenin alan türleri dataclass bildirimiyle uyuşuyor mu ("str", "int | None" …)."""
    for f in dataclasses.fields(AramaOgesi):
        parcalar = [p.strip() for p in str(f.type).split("|")]
        deger = getattr(o, f.name)
        if deger is None:
            if "None" not in parcalar:
                return False
            continue
        turler = [_ALAN_TURU[p] for p in parcalar if p in _ALAN_TURU]
        if turler and type(deger) not in turler:
            return False
    return True


_R_SORGU_IMI = re.compile("\ue000(\\d+)\ue001")
_SORGUSUZ_ALANLAR = ("ogeler", "okunan")          # yalnız kaynağın yanıtından gelen alanlar


def _sorgu_sozleri(alaka_sorgusu, planlar) -> tuple:
    """Bu çağrının sorgu metinleri ve sözcükleri, uzundan kısaya. Aynı devam anahtarı aynı argümanlardan doğduğu için
    sonraki çağrıda aynı sıra yeniden kurulur."""
    metinler = [alaka_sorgusu or ""] + [x for s, k in planlar for x in (s, *(m for _, m in k))]
    sozler = {m for m in metinler if m} | {w for m in metinler for w in re.findall(r"\w{2,}", m)}
    return tuple(sorted(sozler, key=lambda s: (-len(s), s)))


def _dizelerde(veri: dict, cevir) -> dict:
    def gez(x):
        if isinstance(x, str):
            return cevir(x)
        if isinstance(x, dict):
            return {k: gez(y) for k, y in x.items()}
        return [gez(y) for y in x] if isinstance(x, (list, tuple)) else x
    return {k: (y if k in _SORGUSUZ_ALANLAR else gez(y)) for k, y in veri.items()}


def _sorgu_gizle(veri: dict, sozler: tuple) -> dict:
    """Sorgu metni ve sözcükleri yerine sıra imi yazar; `_sorgu_ac` aynı sözlerle tam tersini yapar."""
    if not sozler:
        return veri
    no = {s: i for i, s in enumerate(sozler)}
    desen = re.compile("|".join(re.escape(s) for s in sozler))
    return _dizelerde(veri, lambda x: desen.sub(lambda m: f"\ue000{no[m.group(0)]}\ue001", x))


def _sorgu_ac(veri: dict, sozler: tuple) -> dict:
    def ac(m):
        i = int(m.group(1))
        return sozler[i] if i < len(sozler) else ""
    return _dizelerde(veri, lambda x: _R_SORGU_IMI.sub(ac, x))


def _devam_gecerli(v) -> bool:
    """Disk önbelleğindeki devam kaydı bu sürümün biçiminde ve eksiksiz mi. Uyumsuz kayıt (eski sürüm, eksik anahtar,
    yanlış tür) yok sayılır: arama yeniden yapılır ve kayıt üzerine yazılır."""
    def sozluk_listesi(x, *anahtarlar) -> bool:
        return isinstance(x, list) and all(isinstance(o, dict) and all(a in o for a in anahtarlar) for o in x)

    def metin_listesi(x) -> bool:
        return isinstance(x, list) and all(isinstance(m, str) for m in x)
    try:
        if not isinstance(v, dict) or v.get("surum") != DEVAM_SURUM:
            return False
        if not (isinstance(v["tam"], bool) and isinstance(v["cagri"], int) and isinstance(v["kaynak"], str)
                and isinstance(v["kaynak_sorgu"], dict) and (v["kol"] is None or isinstance(v["kol"], dict))
                and (v["toplam"] is None or isinstance(v["toplam"], int)) and metin_listesi(v["uyarilar"])
                and metin_listesi(v["oncelikli"]) and sozluk_listesi(v["ozetler"], "kaynak", "ad", "durum")
                and isinstance(v["okunan"], dict) and all(metin_listesi(x) for x in v["okunan"].values())
                and sozluk_listesi(v["ogeler"], "kimlik", "kaynak")):
            return False
        return all(_ogesi_turleri_uygun(_devam_ogesi(d)) for d in v["ogeler"])
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def _durum_anahtari(*parcalar) -> str:
    from .onbellek import ozet
    return ozet("devam", json.dumps(parcalar, ensure_ascii=False, default=str, sort_keys=True))


_GRUP_SIRASI = {"bedesten:yargitay": 0, "bedesten:danistay": 1, "yargitay_site": 2, "danistay_ka": 3, "bedesten:kyb": 4,
                "bedesten:istinaf": 5, "uyap_emsal": 6, "bedesten:yerel": 7, "aym_bb": 8, "aym_norm": 9}
_ERISIM_ADI = {"karar": "Bedesten", "emsal": "UYAP Emsal ve Danıştay KA (getEmsalKarar)", "aym": "Anayasa Mahkemesi",
               "yargitaysite": "Yargıtay Karar Arama"}
_BEDESTEN_ONEK = "bedesten:"
_BEDESTEN_ADI = {"yargitay": "Yargıtay", "danistay": "Danıştay", "istinaf": "istinaf", "yerel": "yerel hukuk",
                 "kyb": "kanun yararına bozma"}


def _bedesten_adi(tur: str) -> str:
    if tur.startswith(_BEDESTEN_ONEK):
        alt = tur[len(_BEDESTEN_ONEK):]
        return f"Bedesten ({_BEDESTEN_ADI.get(alt, alt)})"
    return tur


def _grup(o: AramaOgesi) -> str:
    """Alaka denetimi kotası grubu: Bedesten'de mahkeme türü (Yargıtay, Danıştay, istinaf, yerel, KYB), öteki
    kaynaklarda kaynak listesi."""
    if o.kaynak == KAYNAK_ADI:
        return _BEDESTEN_ONEK + (o.mahkeme_turu or "bilinmiyor")
    kimlik = o.kimlik
    site = site_kimlik_coz(kimlik)
    if site:
        return site[0]
    aym = aym_kimlik_coz(kimlik)
    if aym:
        return "aym_bb" if aym[0] == "BireyselBasvuru" else "aym_norm"
    return "diğer"


_R_KAPALI = re.compile(r"^(?P<ad>.+?) (?P<ne>araması \([^)]*\)|yenilik geçişi): ERİŞİLEMEDİ — (?P<neden>erişim sınırı: "
                       r"kaynak geçici olarak kapalı .*)$")


_R_ONCEKI = re.compile(r"önceki engel: ([^)]+)\)")


def _uyari_tekille(uyarilar: list[str]) -> list[str]:
    """Aynı engelin (ortak engel kaydı: "kaynak geçici olarak kapalı") her listede yinelenen uyarısını tek satıra
    indirir; ilk görülen yerde liste adlarıyla birlikte yazılır. Öteki uyarılar ve sıraları değişmez."""
    sonuc: list = []
    ekler: dict[int, list[str]] = {}
    for u in uyarilar:
        m = _R_KAPALI.match(u) if isinstance(u, str) else None
        if not m:
            sonuc.append(u)
            continue
        ad = f"{m.group('ad')} {m.group('ne')}"
        onceki = _R_ONCEKI.search(m.group("neden"))
        hedef = None
        for j, v in enumerate(sonuc):
            if not isinstance(v, str) or "ERİŞİLEMEDİ" not in v:
                continue
            vm = _R_KAPALI.match(v)
            v_onceki = _R_ONCEKI.search(vm.group("neden")) if vm else None
            if (vm and (vm.group("neden") == m.group("neden") or (onceki and v_onceki
                                                                   and v_onceki.group(1) == onceki.group(1)))) or (
                    onceki and not vm and onceki.group(1) in v.split(" — ", 1)[-1]):
                hedef = j
                break
        if hedef is None:
            sonuc.append(u)
            continue
        ekler.setdefault(hedef, []).append(ad)
    for j, adlar in ekler.items():
        sonuc[j] = f"{sonuc[j]} (aynı engel; ayrıca: {'; '.join(adlar)}; bir kez yazıldı)"
    return sonuc


def _tarih_anahtari(o: AramaOgesi) -> tuple:
    gun = makul_tarih(o)
    return (1, 0, _alaka(o)) if gun is None else (0, -gun.toordinal(), _alaka(o))


def ek_satirlari(sonuc: AramaSonucu) -> list[str]:
    """Erişilemeyen ya da aranmayan kaynak listeleri için EK satırları (atıf listesinin EK bloğu biçiminde)."""
    satirlar = []
    for o in sonuc.listeler:
        if o.get("durum") in ("ERİŞİLEMEDİ", "UYGULANMADI"):
            kademe = f" ({o['kademe']} kademesi)" if o.get("kademe") else ""
            satirlar.append(f"- {o.get('ad')} araması{kademe} — durum: {o['durum']} — neden: "
                            f"{o.get('neden') or 'neden belirtilmedi'} — bağlantı yok")
    return satirlar


def istemci_kur(onbellek=None, *, tasiyici=None, aym_tasiyici=None, saat=time.time, uyu=time.sleep, bekleme=None,
                onbellek_kullan: bool = True, pdf_cikarici=None, ysite_tasiyici=None) -> KararIstemcisi:
    """Bedesten + UYAP Emsal + Danıştay Karar Arama + AYM istemcisi (aynı önbellek klasörü). UYAP Emsal ve Danıştay Karar
    Arama Bedesten sunucusunu kullandığından Bedesten'in hız sınırını, engel kaydını ve taşıyıcısını paylaşır; AYM'nin
    kaydı ayrıdır. `tasiyici` ve `aym_tasiyici` (url, gövde, başlıklar, zaman aşımı) yalnız test içindir."""
    ek = {} if bekleme is None else {"bekleme": bekleme}
    b = BedestenIstemcisi(onbellek, tasiyici=tasiyici, saat=saat, uyu=uyu, onbellek_kullan=onbellek_kullan,
                          pdf_cikarici=pdf_cikarici, **ek)
    a = AnayasaIstemcisi(onbellek, tasiyici=aym_tasiyici, saat=saat, uyu=uyu, onbellek_kullan=onbellek_kullan, **ek)
    y = YargitaySiteIstemcisi(onbellek, tasiyici=ysite_tasiyici, saat=saat, uyu=uyu, onbellek_kullan=onbellek_kullan, **ek)
    return KararIstemcisi(b, a, saat=saat, yargitay_site=y)
