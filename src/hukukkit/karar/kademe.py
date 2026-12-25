"""Kademe sırası, karar sonucu ayıklama ve içtihat değişikliği izi. Ağ erişimi yoktur; araç lehe/aleyhe HÜKÜM VERMEZ.

Kademe (kartta `kademe_no`; daire türü YALNIZ künyeden okunur: hukukkit.daire.daire_turu):
  1 Genel kurullar (Yargıtay HGK / CGK; Danıştay İDDK / VDDK). Kol seçilince ilgili kurul Bedesten'de `birimAdi`
    süzgeciyle TEK istekle ayrıca aranır (karar.arama.GENEL_KURUL_BIRIMI, adım 8); sonuç yoksa kademe boş kalır ve
    "genel kurul kararı bulunamadı" uyarısı yazılır. İçtihadı Birleştirme Büyük Genel Kurulu / Danıştay İBK künyeli
    bir karar kendiliğinden gelirse burada görünür; ayrıca aranmaz
  2 Daireler (Yargıtay hukuk/ceza daireleri; idarede Danıştay daireleri; KYB etiketiyle kanun yararına bozma)
  3 BAM/BİM (bölge adliye mahkemesi hukuk/ceza daireleri; bölge idare mahkemeleri)
  0 Yerel mahkemeler (yalnız yerel=true)
  4 Tür belirsiz (künyeden daire türü çıkarılamadı; elenmedi)
  5 Anayasa Mahkemesi (ayrı blok, en sonda)
Okunmuş karar metninde içtihadı birleştirme kararına atıf cümlesi varsa kartta tek satırlık not çıkar (ib_atif_var);
not alaka sınıfını, sırayı ve kademeyi değiştirmez, ek istek atılmaz.
Her kademede önce ALAKALI, sonra KISMEN, en sonda ALAKA DOĞRULANMADI; ALAKALI içinde karar tarihi yeniden→eskiye (aynı
tarihte sunucu sırası), öteki sınıflarda kaynağın sunucu sırası (karar.siralama). Çıktıda yalnız ALAKALI kartlar gösterilir, öteki sınıflar sayılır. "En yeni" bloğu kademe bloklarından
SONRA ayrı başlıkla gelir (EN_YENI_BASLIK); kademe sırasına karışmaz.

Karar sonucu: metnin hüküm bölümünden (son "SONUÇ"/"HÜKÜM"/"KARAR" başlığından sonrası; yoksa
son hüküm cümleleri, metnin son kısmı) ANA SONUÇ = metinde İLK GÖRÜLEN sonuç sözcüğü (sabit öncelik sırası yok);
öteki sonuç sözcükleri görülme sırasıyla `ayrıntı` alanına yazılır. Bulunamazsa "ana sonuç ayıklanamadı". Tahmin yoktur.

AYM: kayıt türü KÜNYEDEN okunur (aym_kayit_turu): başvuru numarası (B. No) varsa bireysel başvuru, E./K.
varsa norm denetimi. İkisinin sözlüğü ayrıdır; Yargıtay etiketleri AYM kartında çıkmaz. İHLAL ve İHLAL YOK YALNIZ
bireysel başvuru kaydında üretilir.
  Bireysel başvuru: İHLAL, İHLAL YOK, KABUL EDİLEMEZ, İPTAL, RET, DÜŞME.
  Norm denetimi: İPTAL, İPTAL TALEBİNİN REDDİ, ANAYASAYA AYKIRI DEĞİL, KISMEN İPTAL (hükümde iptal ile ret ya da
  aykırı değil birlikte), bunlardan hiçbiri yoksa "DİĞER: «metindeki sonuç ifadesi»"; ifade de yoksa "ana sonuç
  ayıklanamadı". AYM'de hüküm bölümü, karşı oy / ek, değişik, farklı gerekçe başlığından önceki son HÜKÜM başlığıdır.

İçtihat izi: aynı daire/kurul (künyeden) ve aynı aramada (aynı konu) ALAKALI ya da KISMEN bulunan kararlar eskiden
yeniye tek satırlık seri olur (tarih, daire, ana sonuç; aynı tarihliler "aynı gün" olarak yan yana). "Aynı dairede
sonuç değişimi" uyarısı yalnız FARKLI tarihli kararların ana sonuç YÖNÜ değişirse verilir (tek sözlük:
ANA_SONUC_YONU; ret ↔ kabul/bozma, onama ↔ bozma/kaldırma). Onama davanın reddi demek değildir: onanan kararın yönü
bilinmediği için onama, ret ve kabulle karşılaştırılmaz. Usul sonuçları (GÖNDERME, DİRENME, İADE, …) seride "[usul]" olarak görünür,
karşılaştırmaya girmez; iki yanındaki kayıtlar usul kaydı yokmuş gibi karşılaştırılır. "Üst kademede daha yeni
karar" yalnız aynı kolun üst kademesi için (ust_kademe_mi; kol ve kademe künyeden), AYM için ayrı "AYM'de daha yeni
karar" uyarısı (yalnız tarih karşılaştırması). Bunlar değerlendirme değildir.
"""
from __future__ import annotations

import re

from ..daire import (AYM, DAIRE, GENEL_KURUL, ISTINAF, YEREL, daire_norm, daire_turu, kunye_adi, kurum_ailesi,
                     sade, tarih_coz)

BELIRSIZ_NO = 4
SIRA = (GENEL_KURUL, DAIRE, ISTINAF, YEREL, BELIRSIZ_NO, AYM)
_SIRA_INDEKS = {k: i for i, k in enumerate(SIRA)}
AYM_TARIH_NOTU = "AYM'de tarih sıralı arama yok; en yeni karar garanti edilmez."
BASLIK = {
    GENEL_KURUL: "Kademe 1 — Genel kurullar (Yargıtay HGK/CGK; Danıştay İDDK/VDDK)",
    DAIRE: "Kademe 2 — Daireler (Yargıtay hukuk/ceza daireleri; idarede Danıştay daireleri)",
    ISTINAF: "Kademe 3 — BAM/BİM (bölge adliye mahkemesi daireleri; bölge idare mahkemeleri)",
    YEREL: "Yerel mahkemeler (yalnız yerel=true)",
    BELIRSIZ_NO: "Kademe 4 — Tür belirsiz (künyeden daire türü çıkarılamadı; elenmedi)",
    AYM: "Kademe 5 — Anayasa Mahkemesi (ayrı blok, en sonda)",
}
EN_YENI_BASLIK = "En yeni kararlar — yalnız tırnaklı ifade, karar tarihi azalan, en çok 5 (ana sıraya karışmaz)"
NOT = {
    AYM: "AYM kararlarının bağlayıcı etkisi vardır (norm denetiminde iptal; bireysel başvuruda ihlal) — " + AYM_TARIH_NOTU,
    BELIRSIZ_NO: "daire türü künyeden okunamadı; kol denetimi uygulanmadı",
}


# ------------------------------------------------------------------ içtihadı birleştirme atıf notu
# Yalnız okunmuş metinde (ek istek yok). Kalıplar sade() (küçük ASCII) metin üzerinde. İfadenin hemen ardı ret, yok
# sayma ya da talep anlatımıysa atıf sayılmaz: "içtihadı birleştirme yoluna gidilmesine yer olmadığına", "içtihadı
# birleştirme talebinin reddine", "içtihadı birleştirme kararı verilmesine gerek olmadığına", "içtihadı birleştirme
# kararı bulunmadığından". Öteki her geçiş (ör. "… tarihli İçtihadı Birleştirme Kararı uyarınca") atıftır.
IB_ATIF_NOTU = "içtihadı birleştirme kararına atıf var"
IB_ATIF_KALIPLARI = {
    "ifade": (r"\bictihad[ia] birlestirme buyuk genel kurulu",       # İçtihadı Birleştirme Büyük Genel Kurulu
              r"\bictihatlari birlestirme kurulu",                    # Danıştay İçtihatları Birleştirme Kurulu
              r"\bictiha(?:d[ia]|tlari) birlestirme\b"),              # içtihadı birleştirme (kararı, …)
    # ifadenin hemen ardı (ilk 80 karakter): talep ya da ret / yok sayma anlatımı
    "ret": (r"\s*(?:yoluna|yolu|talebi|talebinin|talepli|istemi|isteminin|istemli|basvurusu|basvurusunun|icin)\b",
            r"\s*(?:karar\w*\s+)?(?:verilmesine|gidilmesine)\s+(?:yer|gerek|mahal|luzum)\b",
            r"\s*karar\w*\s+(?:bulunmad|yok\b|mevcut degil)",
            r"\s*karar\w*\s+(?:talebinin|isteminin|talebi|istemi)\b"),
}
_R_IB_ATIF = re.compile("|".join(IB_ATIF_KALIPLARI["ifade"]))
_R_IB_RET = re.compile("|".join(f"(?:{k})" for k in IB_ATIF_KALIPLARI["ret"]))


def ib_atif_var(metin: str | None) -> bool:
    """Okunmuş karar metninde içtihadı birleştirme kararına atıf var mı (ret / yok sayma / talep anlatımı hariç)."""
    if not metin:
        return False
    t = " ".join(sade(metin).split())
    return any(not _R_IB_RET.match(t[m.end():m.end() + 80]) for m in _R_IB_ATIF.finditer(t))


def kademe_no(mahkeme_turu: str | None, mahkeme: str | None) -> tuple[int, str]:
    """(kademe no, daire türü adı); tür belirsizse (BELIRSIZ_NO, "tür belirsiz")."""
    tur = daire_turu(mahkeme_turu, mahkeme)
    return (BELIRSIZ_NO if tur.kademe is None else tur.kademe), tur.ad


def sira_anahtari(no: int | None) -> int:
    return _SIRA_INDEKS.get(no, len(SIRA))


def baslik(no: int | None) -> str:
    return BASLIK.get(no, BASLIK[BELIRSIZ_NO])


def baslik_satiri(no: int | None, devam: bool = False) -> str:
    notu = NOT.get(no)
    return f"=== {baslik(no)}{' (devam)' if devam else ''}{' — ' + notu if notu else ''} ==="


# ------------------------------------------------------------------ karar sonucu
# (ad, desen) — desenler sade() (küçük ASCII) metin üzerinde; sıra: uzun/özel biçim önce (kısmen kabul > kabul).
# Yargıtay/Danıştay/BAM/BİM sözlüğü. AYM kartında bu sözlük kullanılmaz (_AYM_SONUCLAR).
_SONUCLAR = (
    # Temyiz/istinaf dilekçesinin miktar, süre, kesinlik ya da usul yönünden reddi esasa ret değildir (içtihat izinde
    # ret/onama sayılmaz). "esastan reddine" ve "itirazların reddiyle onanmasına" bu desene girmez: RET/ONAMA kalır.
    ("USUL RETİ", r"(?:temyiz|istinaf) (?:dilekcesinin|basvurusunun) "
                  r"(?:miktar itibariyle|miktar yonunden|sure itibariyle|sure yonunden|usulden|kesinlik nedeniyle|"
                  r"kesinlik yonunden) redd(?:ine|i)"),
    ("DÜZELTİLEREK ONAMA", r"duzeltil(?:erek|mek suretiyle) onan"),
    ("KISMEN KABUL", r"kismen kabul"),
    ("KISMEN RET", r"kismen red"),
    ("ONAMA", r"onanmasina|onandi|onanarak"),
    ("BOZMA", r"bozulmasina|bozuldugu|bozmanin|bozularak"),
    ("KALDIRMA", r"kaldirilmasina|kaldirilarak"),
    ("DİRENME", r"direnilmesine|direnme karari|onceki kararda direnil"),
    ("KARAR VERİLMESİNE YER OLMADIĞI", r"karar verilmesine (?:yer|mahal) olmadig"),
    ("KABUL EDİLEMEZ", r"kabul edilemez olduguna"),
    ("İPTAL", r"iptaline"),
    ("DÜŞME", r"dusmesine|dusurulmesine"),
    ("BERAAT", r"beraatine"),
    ("MAHKÛMİYET", r"mahkumiyetine|cezalandirilmasina"),
    ("GERİ ÇEVİRME", r"geri cevrilmesine"),
    ("GÖNDERME", r"gonderilmesine"),
    ("İADE", r"iadesine"),
    ("KABUL", r"kabulune|kabulu ile|kabul edilmesine"),
    ("RET", r"reddine|reddiyle|reddi ile|reddedilmesine"),
)
# Anayasa Mahkemesi sözlükleri: yalnız metinde görülen ifade; Yargıtay etiketleri (BOZMA, ONAMA, KALDIRMA, GÖNDERME, …)
# yoktur. Kayıt türü künyeden seçilir (aym_kayit_turu). İHLAL etiketleri yalnız bireysel başvuru sözlüğündedir.
AYM_BIREYSEL = "bireysel"
AYM_NORM = "norm"
_AYM_BIREYSEL_SONUCLAR = (
    ("İHLAL YOK", r"ihlal edilmedig|hak ihlali (?:yok|bulunmad|olmad)|ihlal olmad"),
    ("İHLAL", r"ihlal edildig"),
    ("KABUL EDİLEMEZ", r"kabul edilemez"),
    ("İPTAL", r"iptaline"),
    ("DÜŞME", r"dusmesine"),
    ("RET", r"reddine"),
)
KISMEN_IPTAL = "KISMEN İPTAL"
DIGER = "DİĞER"
_AYM_NORM_SONUCLAR = (
    (KISMEN_IPTAL, r"kismen ipta(?:line|llerine)"),
    ("İPTAL TALEBİNİN REDDİ", r"(?:iptali? (?:talebinin|taleplerinin|isteminin|istemlerinin)|itiraz(?:in|larin)|"
                              r"iptal ve yururlugun durdurulmasi (?:taleplerinin|istemlerinin)) "
                              r"redd(?:ine|edilmesine)"),
    ("ANAYASAYA AYKIRI DEĞİL", r"aykiri olmadigina"),
    ("İPTAL", r"ipta(?:line|llerine)(?! (?:iliskin|dair|yonelik|karar verilmesi))"),
)
# Norm denetiminde sözlük dışı sonuç: metindeki ifade aynen yazılır (tahmin yok).
_R_DIGER_SONU = re.compile(r"(?:reddine|reddedilmesine|olmadigina|ertelenmesine|durdurulmasina|gonderilmesine|"
                           r"iadesine|dusmesine|dusurulmesine|birlestirilmesine|incelenmesine|ayrilmasina)")
_DIGER_EN_COK_SOZCUK = 7
_R_HUKUM = re.compile(r"(?m)^\s*(?:S\s*O\s*N\s*U\s*[ÇC]|H\s*[ÜU]\s*K\s*[ÜU]\s*M|K\s*A\s*R\s*A\s*R|SONUÇ|HÜKÜM|KARAR)"
                      r"\s*[:：]?\s*(?:\n|$|[A-ZÇĞİÖŞÜ(:])")
_R_HUKUM_SATIR = re.compile(r"\b(?:SONUÇ|HÜKÜM|KARAR|Sonuç|Hüküm)\s*:")
SONUC_YOK = "ana sonuç ayıklanamadı"
_HUKUM_PENCERESI = 4000
_SON_KISIM = 2500
_AYM_HUKUM_PENCERESI = 20000          # norm denetiminde hüküm çok bentli olabilir; karşı oy zaten kesilir
_R_AYM_BASLIK = re.compile(r"(?m)^[ \t]*(?:[IVXL]{1,7}[ \t]*[.\-–)][ \t]*)?(HÜKÜM|SONUÇ)[ \t]*[:：]?"
                           r"(?=[ \t]*(?:\r?$|[A-ZÇĞİÖŞÜ(]))")
_R_AYM_EK_GORUS = re.compile(r"(?:karsi ?oy|ek gerekce|degisik gerekce|farkli gerekce)")


def aym_kayit_turu(kunye) -> str:
    """AYM kaydının türü, KÜNYEDEN: başvuru numarası (B. No) -> bireysel başvuru; E. ya da K. -> norm denetimi.
    Hiçbiri yoksa kaynağın mahkeme türü (aym_bb); o da değilse norm denetimi (İHLAL etiketi üretilmez)."""
    if (kunye.basvuru_no or "").strip():
        return AYM_BIREYSEL
    if (kunye.esas_no or "").strip() or (kunye.karar_no or "").strip():
        return AYM_NORM
    return AYM_BIREYSEL if kunye.mahkeme_turu == "aym_bb" else AYM_NORM


def _ek_gorussuz(metin: str) -> str:
    """AYM metninde ilk karşı oy / ek, değişik, farklı gerekçe BAŞLIĞINDAN önceki kısım. Başlık: büyük harfle başlayan,
    kısa, virgülle bitmeyen satır (hüküm içindeki "... karşıoyuyla ve OYÇOKLUĞUYLA," satırları başlık sayılmaz)."""
    konum = 0
    for satir in metin.splitlines(keepends=True):
        s = satir.strip()
        if konum and s and len(s) <= 70 and s[0].isupper() and not s.endswith((",", ";")):
            t = re.sub(r"^(?:[ivxl]+|[a-z0-9])\s*[.\-–)]\s*", "", sade(s))
            if _R_AYM_EK_GORUS.match(t) and "oycoklugu" not in t:
                return metin[:konum]
        konum += len(satir)
    return metin


def _aym_hukum_bolumu(metin: str) -> str:
    """AYM hüküm bölümü: karşı oydan önceki son "HÜKÜM" (yoksa "SONUÇ") başlığından sonrası ("VI. HÜKÜM" gibi
    numaralı başlıklar dahil); numaralı/yalın başlık yoksa genel kural (hukum_bolumu)."""
    govde = _ek_gorussuz(metin)
    basliklar = list(_R_AYM_BASLIK.finditer(govde))
    for ad in ("HÜKÜM", "SONUÇ"):
        for m in reversed(basliklar):
            if m.group(1) == ad and govde[m.end():].strip():
                return govde[m.start():m.start() + _AYM_HUKUM_PENCERESI]
    return hukum_bolumu(govde)


def _diger_ifadesi(bolum: str) -> str | None:
    """Hüküm bölümünde görülen sonuç ifadesi, metindeki yazımıyla (en çok 7 sözcük, noktalamayla sınırlı). Önce büyük
    harfle yazılmış "-NA/-NE" sonuç sözcüğü (AYM hüküm yazımı), yoksa bilinen sonuç sözcüğü; yoksa None."""
    sozcukler = bolum.split()
    sadeler = [sade(re.sub(r"[^\w]", "", w)) for w in sozcukler]

    def uygun(i: int, buyuk: bool) -> bool:
        w, t = re.sub(r"[^\w]", "", sozcukler[i]), sadeler[i]
        if t == "verilmesine" and i + 1 < len(sadeler) and sadeler[i + 1] in ("yer", "mahal"):
            return False                    # "KARAR VERİLMESİNE YER OLMADIĞINA": ifade sonda biter
        if buyuk:
            return len(w) >= 5 and w.isupper() and t.endswith(("na", "ne"))
        return bool(_R_DIGER_SONU.fullmatch(t))

    for buyuk in (True, False):
        for i in range(len(sozcukler)):
            if not uygun(i, buyuk):
                continue
            bas = i
            while (bas > 0 and i - bas < _DIGER_EN_COK_SOZCUK - 1
                   and not sozcukler[bas - 1].endswith((",", ";", ".", ":", ")"))
                   and sadeler[bas - 1] not in ("hukum", "sonuc")):
                bas -= 1
            ifade = " ".join(sozcukler[bas:i + 1]).rstrip(",;.:")
            return re.sub(r"[()+«»]", "", ifade)
    return None




_R_KARSI_OY = re.compile(r"(?:\(?(?:x+|\*+)\)?\s*)?(?:karsi ?oy|muhalefet serhi|ayrisik oy|azlik oyu|ek gerekce|"
                         r"degisik gerekce|farkli gerekce)")
_R_KARSI_OY_SATIR_ICI = re.compile(r"(?<![\w])(?:KARŞI\s?OY|MUHALEFET ŞERHİ|AYRIŞIK OY|AZLIK OYU)(?![\w])")


def _karsi_oysuz(metin: str) -> str:
    """Hüküm başlığından sonra gelen karşı oy / ek ya da değişik gerekçe bölümü atılır: oradaki "SONUÇ" kararın sonucu
    değildir. Başlık ayrı satırda ya da (tek satıra inmiş metinde) büyük harfle yazılı olmalıdır."""
    ilk = min((m.start() for r in (_R_HUKUM_SATIR, _R_HUKUM) for m in r.finditer(metin)), default=None)
    if ilk is None:
        return metin
    konum = 0
    for satir in metin.splitlines(keepends=True):
        s = satir.strip()
        if konum > ilk and s and len(s) <= 70 and not s.endswith((",", ";")) and not s[0].islower():
            t = sade(s)
            if _R_KARSI_OY.match(t) and "oycoklugu" not in t:
                return metin[:konum]
        konum += len(satir)
    m = _R_KARSI_OY_SATIR_ICI.search(metin, ilk + 1)
    return metin[:m.start()] if m else metin


def hukum_bolumu(metin: str) -> str:
    """Hüküm bölümü: son "SONUÇ:"/"HÜKÜM:"/"KARAR:" başlığından sonrası (en çok 4000 karakter); başlık yoksa son hüküm
    cümleleri (metnin son kısmı)."""
    metin = _karsi_oysuz(metin)
    son = None
    for m in _R_HUKUM_SATIR.finditer(metin):
        son = m
    if son is None:
        for m in _R_HUKUM.finditer(metin):
            son = m
    if son is not None and metin[son.end():].strip():
        return metin[son.start():son.start() + _HUKUM_PENCERESI]
    return metin[-_SON_KISIM:]


_R_BAGLI = re.compile(r"(?:y?l[ae]|\s+ile)$")    # "-(y)la/-(y)le", " ile": zarf-fiil, asıl hüküm sonra gelir


def sonuc_coz(metin: str | None, aym: str | None = None) -> tuple[str, str | None]:
    """(ana sonuç, ayrıntı). Ana sonuç: hüküm bölümünde METİNDE İLK GÖRÜLEN sonuç sözcüğü (sabit öncelik sırası yok).
    Ayrıntı: öteki sonuç sözcükleri, görülme sırasıyla (" + " ile; yoksa None). Sözcük yoksa ("ana sonuç
    ayıklanamadı", None).

    aym: None (Yargıtay/Danıştay/istinaf sözlüğü) | AYM_BIREYSEL | AYM_NORM (aym_kayit_turu). Norm denetiminde iptal
    ile ret/aykırı değil birlikteyse ana sonuç KISMEN İPTAL (bileşenler ayrıntıda); sözlükte ifade yoksa "DİĞER:
    «metindeki ifade»"."""
    if aym not in (None, AYM_BIREYSEL, AYM_NORM):
        raise ValueError(f"bilinmeyen AYM kayıt türü: {aym!r}")
    if not metin or not metin.strip():
        return SONUC_YOK + " (metin okunmadı)", None
    ham = _aym_hukum_bolumu(metin) if aym else hukum_bolumu(metin)
    bolum = sade(ham)
    sozluk = {None: _SONUCLAR, AYM_BIREYSEL: _AYM_BIREYSEL_SONUCLAR, AYM_NORM: _AYM_NORM_SONUCLAR}[aym]
    bulunan: list[tuple[int, str, bool]] = []
    kapali: list[tuple[int, int]] = []
    for ad, desen in sozluk:
        for m in re.finditer(desen, bolum):
            if any(b <= m.start() < s for b, s in kapali):
                continue
            kapali.append((m.start(), m.end()))       # yalnız eşleşmenin kendisi: "kısmen kabul" içindeki "kabul"
            bagli = bool(_R_BAGLI.search(m.group(0))) or bolum[m.end():m.end() + 5].startswith(" ile")
            bulunan.append((m.start(), ad, bagli))
    if not bulunan:
        ifade = _diger_ifadesi(ham) if aym == AYM_NORM else None
        return (f"{DIGER}: «{ifade}»" if ifade else SONUC_YOK), None
    sira: list[str] = []
    for _, ad, _b in sorted(bulunan):
        if ad not in sira:
            sira.append(ad)
    if aym == AYM_NORM and "İPTAL" in sira and len(sira) > 1:
        return KISMEN_IPTAL, " + ".join(ad for ad in sira if ad != KISMEN_IPTAL)
    # Bağlı biçim ("itirazların reddiyle hükmün onanmasına"): asıl hüküm sonraki sözcüktür; bağlı sözcük ana sonuç
    # sayılmaz (yalnız ayrıntıya girer). Bağlı olmayan sözcük yoksa ilk görülen ana sonuçtur.
    ana = next((ad for _, ad, b in sorted(bulunan) if not b), sira[0])
    diger = [ad for ad in sira if ad != ana]
    return ana, (" + ".join(diger) or None)


def sonuc_ayikla(metin: str | None, aym: str | None = None) -> str:
    """Ana sonuç (sonuc_coz'un ilk ögesi)."""
    return sonuc_coz(metin, aym)[0]


KUNYE_DOGRULANAMADI = "künye metinde doğrulanamadı"


def okunan_metin(kart) -> str:
    """Kartın metin durumu: "okundu" yalnız OKUNDU kartta; metin alındı ama künye metinle doğrulanamadıysa bunu söyler."""
    if kart.durum.value == "OKUNDU":
        return "okundu"
    if (kart.karar_sonucu or "").endswith(f"({KUNYE_DOGRULANAMADI})") or kart.durum_nedeni.startswith("alaka denetiminde"):
        return f"metin alındı ({KUNYE_DOGRULANAMADI}; durum {kart.durum.value})"
    return "okunmadı"


def ilk_sonuc(sonuc: str | None) -> str | None:
    """Kart değerinden ana sonuç etiketi (künye eki atılır; eski çoklu biçimde ilk etiket); ayıklanamadıysa None."""
    if not sonuc or "ayıklanamadı" in sonuc:
        return None
    return sonuc.split(" (")[0].split(" + ")[0]


# ------------------------------------------------------------------ içtihat izi
# Ana sonuç yönü (TEK sözlük). Uyarı üreten değişimler: YON_RET ↔ YON_KABUL ve YON_ONAMA ↔ BOZMA/KALDIRMA; YON_USUL seride gösterilir ama
# karşılaştırılmaz; sözlükte olmayan sonuç (ör. "DİĞER: …", ayıklanamayan) da karşılaştırılmaz.
YON_RET = "ret"                # davayı/istemi reddeden
YON_ONAMA = "onama"            # kararı onayan; onanan kararın kabul mü ret mi olduğu buradan bilinmez
YON_KABUL = "kabul/bozma"      # bozan, kaldıran, davayı/istemi kabul eden (kısmen dahil)
YON_USUL = "usul"
ANA_SONUC_YONU = {
    **dict.fromkeys(("ONAMA", "DÜZELTİLEREK ONAMA"), YON_ONAMA),
    **dict.fromkeys(("RET", "BERAAT", "İHLAL YOK", "İPTAL TALEBİNİN REDDİ",
                     "ANAYASAYA AYKIRI DEĞİL"), YON_RET),
    **dict.fromkeys(("BOZMA", "KABUL", "KISMEN KABUL", "KISMEN RET", "KALDIRMA", "MAHKÛMİYET", "İPTAL", "KISMEN İPTAL",
                     "İHLAL"), YON_KABUL),
    **dict.fromkeys(("GÖNDERME", "DİRENME", "İADE", "GERİ ÇEVİRME", "USUL RETİ", "KARAR VERİLMESİNE YER OLMADIĞI", "DÜŞME",
                     "KABUL EDİLEMEZ"), YON_USUL),
}


_BOZAN = ("BOZMA", "KALDIRMA")


def _karsit(a: str, b: str) -> bool:
    """İki ana sonuç etiketi karşılaştırılabilir ve ters yönde mi."""
    for x, y in ((a, b), (b, a)):
        if ANA_SONUC_YONU[x] == YON_RET and ANA_SONUC_YONU[y] == YON_KABUL:
            return True
        if ANA_SONUC_YONU[x] == YON_ONAMA and y in _BOZAN:
            return True
    return False


def sonuc_yonu(sonuc: str | None) -> str | None:
    """Kart değerindeki ana sonucun yönü (YON_RET | YON_ONAMA | YON_KABUL | YON_USUL); ayıklanamayan ya da sözlük dışı: None."""
    return ANA_SONUC_YONU.get(ilk_sonuc(sonuc))


def _adim(gun, kartlar) -> str:
    """Serinin bir günü: tarih, daire, ana sonuç; usul sonucu "[usul]" ile; aynı gün kararlar yan yana."""
    parcalar = []
    for k in kartlar:
        daire = kunye_adi(k.kunye.mahkeme_turu, k.kunye.mahkeme) or "-"
        usul = " [usul]" if sonuc_yonu(k.karar_sonucu) == YON_USUL else ""
        parcalar.append(f"{daire} {k.karar_sonucu or SONUC_YOK}{usul}")
    if len(parcalar) == 1:
        return f"{_gun(gun)} {parcalar[0]}"
    return f"{_gun(gun)} aynı gün ({len(parcalar)} karar): " + " | ".join(parcalar)


def ust_kademe_mi(seri_tur, aday_tur) -> bool:
    """Aday karar, serinin AYNI KOLUNDAKİ üst kademesi mi (AYM hariç; o ayrı uyarıdır). Kol ve kademe yalnız künyeden
    (hukukkit.daire.daire_turu); daire numarası kullanılmaz.
      Yargıtay dairesi (hukuk/ceza) -> aynı kolun genel kurulu (HGK/CGK), Yargıtay Büyük Genel Kurulu, İBBGK
      BAM (hukuk/ceza)              -> aynı kolun Yargıtay dairesi ve genel kurulu, Büyük Genel Kurul, İBBGK
      Danıştay dairesi              -> İDDK/VDDK/Danıştay kurulu, Danıştay İBK
      BİM                           -> Danıştay dairesi, kurulu, İBK
    (içtihadı birleştirme kurulları genel kurullar kademesindedir; genel kurulun üst kademesi yoktur)
    Serinin kolu belirsizse (ör. "BAM (daire türü belirsiz)") adli yargının (Yargıtay) üst kademesi alınır; kurumu
    belirsiz içtihadı birleştirme kararı hiçbir serinin üst kademesi sayılmaz."""
    sk, sn = seri_tur.kol, seri_tur.kademe
    ak, an = aday_tur.kol, aday_tur.kademe
    if an is None or sn is None or an not in (GENEL_KURUL, DAIRE) or an >= sn:
        return False
    if sk == "idari":
        return ak == "idari"
    if sk in ("hukuk", "ceza"):
        uyum = ak in (sk, "adli")
    elif sk in ("adli", None):
        uyum = ak in ("hukuk", "ceza", "adli")
    else:
        return False
    if an == DAIRE:                 # daire yalnız istinafın üst kademesidir
        return sn == ISTINAF and uyum and ak != "adli"
    return uyum


def _gun(g) -> str:
    return g.strftime("%d.%m.%Y")


def ictihat_izi(kartlar, siniflar=("ALAKALI", "KISMEN")) -> dict:
    """Aynı daire/kuruldan (künye) en az iki karar varsa eskiden yeniye seri ve uyarılar. Girdi: karar kartları
    (`kademe_no`, `karar_sonucu`, `alaka_sinifi`, `karsi_gorus` alanlı). Karşı görüş bloğu da seriye katılır.

    - Aynı tarihli kararlar seride "aynı gün" olarak yan yana gösterilir; aralarında sonuç değişimi uyarısı yoktur.
    - "aynı dairede sonuç değişimi": yalnız FARKLI tarihli iki gün arasında ana sonuç YÖNLERİ (sonuc_yonu) farklıysa.
      Yalnız usul ya da yönü belirsiz sonuçlu gün atlanır (önceki ve sonraki gün doğrudan karşılaştırılır).
    - "üst kademede daha yeni karar": yalnız aynı kolun üst kademesinde (ust_kademe_mi) daha yeni tarihli karar varsa.
    - "AYM'de daha yeni karar": Anayasa Mahkemesinde daha yeni tarihli karar varsa (ayrı uyarı; "üst kademe" denmez)."""
    gruplar: dict[tuple, list] = {}
    adaylar: list = []
    for k in kartlar:
        if getattr(k, "alaka_sinifi", None) not in siniflar:
            continue
        gun = tarih_coz((k.kunye.karar_tarihi or "").strip())
        if gun is None:
            continue
        tur = daire_turu(k.kunye.mahkeme_turu, k.kunye.mahkeme)
        no = getattr(k, "kademe_no", None)
        if no in (GENEL_KURUL, DAIRE, AYM):
            adaylar.append((gun, k, tur))
        if no not in (GENEL_KURUL, DAIRE, ISTINAF):
            continue
        d = daire_norm(k.kunye.mahkeme)
        if not d:
            continue
        gruplar.setdefault((kurum_ailesi(k.kunye.mahkeme_turu, k.kunye.mahkeme), d), []).append((gun, k, tur))
    seriler = []
    for _, liste in gruplar.items():
        if len(liste) < 2:
            continue
        liste.sort(key=lambda gk: gk[0])          # yalnız tarih (eşit tarihte kart karşılaştırılmaz)
        ad = liste[-1][1].kunye.mahkeme or "-"
        gunler: list[tuple] = []                  # [(gün, [kart, …])]
        for g, k, _t in liste:
            if gunler and gunler[-1][0] == g:
                gunler[-1][1].append(k)
            else:
                gunler.append((g, [k]))
        uyarilar = []
        onceki = None                             # (gün, yönler, ana sonuçlar) — yönü belli son önceki gün
        for g, ks in gunler:
            yonler: set[str] = set()
            ana: list[str] = []
            for k in ks:
                yon = sonuc_yonu(k.karar_sonucu)
                if yon in (YON_RET, YON_ONAMA, YON_KABUL):
                    yonler.add(yon)
                    etiket = ilk_sonuc(k.karar_sonucu)
                    if etiket not in ana:
                        ana.append(etiket)
            if not yonler:
                continue
            if onceki and onceki[1] != yonler and any(_karsit(x, y) for x in onceki[2] for y in ana):
                uyarilar.append(f"aynı dairede sonuç değişimi: {_gun(onceki[0])} {' / '.join(onceki[2])} → "
                                f"{_gun(g)} {' / '.join(ana)} (yalnız ana sonuç yönü karşılaştırıldı)")
            onceki = (g, yonler, ana)
        son_gun, seri_tur = liste[-1][0], liste[-1][2]
        ust = sorted(((g, k) for g, k, t in adaylar if g > son_gun and ust_kademe_mi(seri_tur, t)),
                     key=lambda gk: gk[0])
        if ust:
            g, k = ust[-1]
            uyarilar.append(f"üst kademede daha yeni karar: {k.kunye.mahkeme or '-'} {_gun(g)} "
                            f"(daire serisinin son kararı {_gun(son_gun)}; yalnız tarih karşılaştırması)")
        aym = sorted(((g, k) for g, k, t in adaylar if g > son_gun and t.kademe == AYM), key=lambda gk: gk[0])
        if aym:
            g, k = aym[-1]
            uyarilar.append(f"AYM'de daha yeni karar: {k.kunye.mahkeme or 'Anayasa Mahkemesi'} {_gun(g)} "
                            f"(daire serisinin son kararı {_gun(son_gun)}; yalnız tarih karşılaştırması)")
        seri = " → ".join(_adim(g, ks) for g, ks in gunler)
        seriler.append({"daire": ad, "karar_sayisi": len(liste), "seri": seri, "satir": seri, "uyarilar": uyarilar})
    seriler.sort(key=lambda s: (-s["karar_sayisi"], s["daire"]))
    return {"not": "yalnız künye, tarih ve metinden ayıklanan ana sonuç; içtihat değişikliği değerlendirmesi değildir",
            "seriler": seriler}
