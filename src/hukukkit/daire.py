"""Daire/kurul adı, kurum ailesi, numara ve tarih normalleştirmesi: bütün karar kaynakları (Bedesten, Yargıtay Karar
Arama, Danıştay Karar Arama, UYAP Emsal, AYM) için TEK yer. Ağ yok.

Kullananlar: dogrula/karsilastir.py (daire karşılaştırması), dogrula/kaynak.py (kaynaklar arası tekilleştirme),
karar/arama.py (rrf_birlestir künye tekilleştirmesi).

Yalnız YAZIM birleştirilir: kurum öneki ("Yargıtay", "Danıştay", "Anayasa Mahkemesi", "T.C."), kısaltmalar (HD/CD/D.,
HGK/CGK/İDDK/VDDK, BAM), büyük/küçük harf (Türkçe İ/ı), boşluk ve noktalama. Daire numarası ve daire türü (hukuk/ceza)
korunur: "3. Hukuk Dairesi" ile "13. Hukuk Dairesi" ya da "3. Ceza Dairesi" aynı sayılmaz.
"""
from __future__ import annotations

import datetime as _dt
import re
import unicodedata

_TR = str.maketrans("çğıöşüâîû", "cgiosuaiu")
_KURUM = re.compile(r"\b(t ?c|yargitay|danistay|anayasa mahkemesi|aym|baskanligi|mahkemesi?|kapatilan)\b")

# Künye tekilleştirmesinde aynı kurum sayılan mahkeme türleri.
AILE = {"yargitay": "yargitay", "yargitay_site": "yargitay", "danistay": "danistay", "danistay_ka": "danistay",
        "istinaf": "adli", "yerel": "adli", "uyap_emsal": "adli", "kyb": "kyb", "aym_bb": "aym_bb",
        "aym_norm": "aym_norm"}

# Sıra sayı sözcükleri (ASCII sade biçim): "Onuncu Daire" -> "10. Daire". Yalnız ardından (hukuk/ceza/idari/vergi)
# "daire" geliyorsa çevrilir ("Birinci Başkanlık" dokunulmaz).
_BIRLER = ("birinci", "ikinci", "ucuncu", "dorduncu", "besinci", "altinci", "yedinci", "sekizinci", "dokuzuncu")
_SIRA = {**{w: i + 1 for i, w in enumerate(_BIRLER)}, "onuncu": 10, "yirminci": 20,
         **{f"on {w}": 11 + i for i, w in enumerate(_BIRLER)}, **{f"on{w}": 11 + i for i, w in enumerate(_BIRLER)},
         **{f"yirmi {w}": 21 + i for i, w in enumerate(_BIRLER[:5])},
         **{f"yirmi{w}": 21 + i for i, w in enumerate(_BIRLER[:5])}}
_R_SIRA = re.compile(r"\b(" + "|".join(sorted((re.escape(k) for k in _SIRA), key=len, reverse=True)) + r")\b"
                     r"(?=\s+(?:(?:hukuk|ceza|idari|vergi)\s+)?dair)")

_R_NO = re.compile(r"\s*(\d{4})\s*/\s*(?:\d{1,3}\s*[-–]\s*)?(\d{1,7})\s*")
_R_TARIH_TR = re.compile(r"\s*(\d{1,2})[./-](\d{1,2})[./-](\d{4})\s*")
_R_TARIH_ISO = re.compile(r"\s*(\d{4})-(\d{2})-(\d{2})(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?\s*")


def sade(s: str | None) -> str:
    """Türkçe metni küçük harfli ASCII'ye indirger: "Danıştay 4. Daire" -> "danistay 4. daire"."""
    s = unicodedata.normalize("NFC", s or "").replace("İ", "i").replace("I", "ı").lower().replace("̇", "")
    return re.sub(r"\s+", " ", s.translate(_TR)).strip()


def daire_norm(s: str | None) -> str:
    """Daire/kurul adını karşılaştırılabilir biçime getirir: "3. HD" ve "Yargıtay 3. Hukuk Dairesi" -> "3 hukuk daire";
    "HGK" -> "hukuk genel kurul"; "Danıştay 4. D." -> "4 daire"; "İstanbul BAM 12. HD" -> "istanbul bolge adliye 12 hukuk
    daire"."""
    t = sade(s)
    t = re.sub(r"[.,;:()/'’\-]", " ", t)
    t = _R_SIRA.sub(lambda m: str(_SIRA[re.sub(r"\s+", " ", m.group(1))]), t)
    t = re.sub(r"\bbam\b", "bolge adliye", t)
    t = re.sub(r"\bbolge adliye mahkemesi\b", "bolge adliye", t)
    t = re.sub(r"\by?hgk\b", "hukuk genel kurulu", t)
    t = re.sub(r"\by?cgk\b", "ceza genel kurulu", t)
    t = re.sub(r"\bbgk\b", "buyuk genel kurulu", t)
    t = re.sub(r"\biddk\b", "idari dava daireleri kurulu", t)
    t = re.sub(r"\bidare dava daireleri\b", "idari dava daireleri", t)      # Bedesten künyesindeki yazım
    # Kaynak, Uyuşmazlık Mahkemesi kararının künyesine yalnız "Hukuk Bölümü" / "Ceza Bölümü" yazar.
    t = re.sub(r"^\s*(hukuk|ceza) bolumu\s*$", r"uyusmazlik \1 bolumu", t)
    t = re.sub(r"\bvddk\b", "vergi dava daireleri kurulu", t)
    t = re.sub(r"\b(\d+)\s*hd\b", r"\1 hukuk dairesi", t)
    t = re.sub(r"\b(\d+)\s*cd\b", r"\1 ceza dairesi", t)
    t = re.sub(r"\b(\d+)\s*(d|dairesi|daire)\b", r"\1 daire", t)
    t = re.sub(r"\bdairesi\b", "daire", t)
    t = re.sub(r"\bkurulu\b", "kurul", t)
    t = _KURUM.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


def kurum_ailesi(tur: str | None, mahkeme: str | None = None) -> str:
    """Mahkeme türü -> kurum ailesi ("yargitay_site" -> "yargitay", "uyap_emsal" -> "adli"); bilinmeyen tür kendisidir.
    UYAP Emsal hem Yargıtay/Danıştay hem bölge/yerel mahkeme kararı döndürür: tür "uyap_emsal" iken aile daire/mahkeme
    adındaki kurumdan belirlenir ("Yargıtay …" -> yargitay, "Danıştay …" -> danistay, öteki -> adli)."""
    if tur == "uyap_emsal" and mahkeme:
        t = sade(mahkeme)
        if re.search(r"\byargitay\b", t):
            return "yargitay"
        if re.search(r"\bdanistay\b", t):
            return "danistay"
    return AILE.get(tur or "", tur or "")


def no_sade(no: str | None) -> str | None:
    """"2099/3-10", " 2099/010 " -> "2099/10" (daire eki ve baştaki sıfır atılır); çözülemezse kırpılmış metin."""
    if not no:
        return None
    m = _R_NO.fullmatch(no)
    return f"{m.group(1)}/{int(m.group(2))}" if m else (no.strip() or None)


def tarih_coz(s) -> _dt.date | None:
    """"25.11.2099", "25/11/2099", "2099-11-25", "2099-11-25T00:00:00Z" -> date; çözülemezse None."""
    if isinstance(s, _dt.datetime):
        return s.date()
    if isinstance(s, _dt.date):
        return s
    if not isinstance(s, str):
        return None
    m = _R_TARIH_TR.fullmatch(s)
    parca = (m.group(3), m.group(2), m.group(1)) if m else None
    if not m:
        m = _R_TARIH_ISO.fullmatch(s)
        parca = m.groups() if m else None
    if not parca:
        return None
    try:
        return _dt.date(*(int(x) for x in parca))
    except ValueError:
        return None


def kunye_anahtari(tur: str | None, daire: str | None, esas: str | None, karar: str | None, tarih) -> tuple | None:
    """Kaynaklar arası aynı karar anahtarı: (kurum ailesi, normalleştirilmiş daire, esas, karar, tarih date). Esas, karar
    ya da çözülmüş tarih yoksa None (künyeyle tekilleştirilmez). Normalleştirilmiş daire/mahkeme adı boşsa da None: iki
    ayrı mahkemenin aynı E/K/tarihli kararı tek karar sayılmaz."""
    e, k, t = no_sade(esas), no_sade(karar), tarih_coz(tarih)
    d = daire_norm(daire)
    if not (e and k and t and d):
        return None
    return (kurum_ailesi(tur, daire), d, e, k, t)


# ------------------------------------------------------------------ daire türü (kol + kademe), yalnız künyeden
# Kademe numaraları (karar.kademe ile aynı): 1 genel kurul / dava daireleri kurulu (içtihadı birleştirme kurulu
# künyeli karar da burada; ayrıca aranmaz), 2 daire (KYB dahil), 3 istinaf (BAM) / BİM, 5 Anayasa Mahkemesi,
# 0 yerel (birinci derece), None tür belirsiz (karar.kademe'de 4).
# Kol: "hukuk", "ceza", "idari" (idare ve vergi birlikte: Danıştay, BİM, idare/vergi mahkemeleri), "adli" (Yargıtay
# İBBGK / Büyük Genel Kurul: hukuk ve ceza ortak), "aym", None (belirsiz). Daire NUMARASI hiçbir kurala girmez:
# yalnız adın türü (hukuk/ceza dairesi, kurul, mahkeme türü) okunur; iş bölümü uyumu denetlenmez.
GENEL_KURUL, DAIRE, ISTINAF, AYM, YEREL = 1, 2, 3, 5, 0

_YEREL_HUKUK = ("asliye hukuk", "sulh hukuk", "is mahkemesi", "aile mahkemesi", "ticaret mahkemesi",
                "tuketici mahkemesi", "icra hukuk", "kadastro mahkemesi", "fikri ve sinai", "deniz ticaret",
                "asliye ticaret", "icra mahkemesi")
_YEREL_CEZA = ("agir ceza", "asliye ceza", "sulh ceza", "cocuk mahkemesi", "cocuk agir ceza", "icra ceza",
               "infaz hakimligi", "cocuk mahkemesi")
_YEREL_IDARI = ("idare mahkemesi", "vergi mahkemesi")


_KADEME_ADI = {GENEL_KURUL: "genel kurul", DAIRE: "daire", ISTINAF: "istinaf",
               AYM: "Anayasa Mahkemesi", YEREL: "yerel (birinci derece)", None: "tür belirsiz"}


class DaireTuru(tuple):
    """(kol, kademe, ad): ör. ("hukuk", 2, "Yargıtay hukuk dairesi"). kademe None ise "tür belirsiz"."""
    __slots__ = ()

    def __new__(cls, kol, kademe, ad):
        return super().__new__(cls, (kol, kademe, ad))

    kol = property(lambda self: self[0])
    kademe = property(lambda self: self[1])
    ad = property(lambda self: self[2])

    @property
    def belirsiz(self) -> bool:
        return self[1] is None


BELIRSIZ = DaireTuru(None, None, "tür belirsiz")


def _var(t: str, *ifadeler: str) -> bool:
    return any(re.search(r"\b" + re.escape(i) + r"\b", t) for i in ifadeler)


def daire_turu(mahkeme_turu: str | None, mahkeme: str | None) -> DaireTuru:
    """KYB (kanun yararına bozma; Bedesten `kyb` türü): kademe 2 (daire), ad "KYB — <daire türü>", kol künyedeki daireden
    (tanınmazsa "adli"). Öteki türler `_daire_turu`."""
    if mahkeme_turu == "kyb":
        alt = _daire_turu("yargitay", mahkeme)
        ad = f"KYB — {alt.ad}" if alt.kademe is not None else "KYB (kanun yararına bozma)"
        return DaireTuru(alt.kol or "adli", DAIRE, ad)
    return _daire_turu(mahkeme_turu, mahkeme)


def _daire_turu(mahkeme_turu: str | None, mahkeme: str | None) -> DaireTuru:
    """Kararın dairesini/kurulunu YALNIZ künyedeki adından (ve kaynağın mahkeme türünden) sınıflar. Tanınmayan künye
    `BELIRSIZ` döner (elenmez, kartta işaretlenir). Daire numarası kullanılmaz."""
    t = sade(mahkeme)
    t = re.sub(r"[.,;:()/'’\-]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    tur = mahkeme_turu or ""
    if tur in ("aym_bb", "aym_norm") or _var(t, "anayasa mahkemesi"):
        if _var(t, "genel kurul", "genel kurulu"):
            ad = "AYM Genel Kurul"
        elif _var(t, "bolum", "birinci bolum", "ikinci bolum"):
            ad = "AYM Bölüm"
        elif _var(t, "komisyon", "komisyonu"):
            ad = "AYM komisyon"
        else:
            ad = "Anayasa Mahkemesi"
        return DaireTuru("aym", AYM, ad)
    danistay = tur in ("danistay", "danistay_ka") or _var(t, "danistay")
    yargitay = tur in ("yargitay", "yargitay_site") or _var(t, "yargitay")
    # 1) kurullar: içtihadı birleştirme kurulu künyeli karar da genel kurullar kademesindedir (ayrıca aranmaz)
    if _var(t, "ibbgk", "ibk") or re.search(r"\bictiha[dt](?:lar)?i birlestirme\b", t):
        if danistay:
            return DaireTuru("idari", GENEL_KURUL, "Danıştay İçtihadı Birleştirme Kurulu")
        if yargitay or _var(t, "buyuk genel kurul", "ibbgk"):
            return DaireTuru("adli", GENEL_KURUL, "Yargıtay İçtihadı Birleştirme Büyük Genel Kurulu")
        return DaireTuru(None, GENEL_KURUL, "içtihadı birleştirme (kurum belirsiz)")
    if _var(t, "hgk", "yhgk") or _var(t, "hukuk genel kurulu", "hukuk genel kurul"):
        return DaireTuru("hukuk", GENEL_KURUL, "Hukuk Genel Kurulu")
    if _var(t, "cgk", "ycgk") or _var(t, "ceza genel kurulu", "ceza genel kurul"):
        return DaireTuru("ceza", GENEL_KURUL, "Ceza Genel Kurulu")
    if _var(t, "iddk") or _var(t, "idari dava daireleri kurulu", "idari dava daireleri genel kurulu",
                               "idare dava daireleri kurulu", "idare dava daireleri genel kurulu"):
        return DaireTuru("idari", GENEL_KURUL, "Danıştay İdari Dava Daireleri Kurulu")
    if _var(t, "vddk") or _var(t, "vergi dava daireleri kurulu", "vergi dava daireleri genel kurulu"):
        return DaireTuru("idari", GENEL_KURUL, "Danıştay Vergi Dava Daireleri Kurulu")
    if _var(t, "buyuk genel kurul", "buyuk genel kurulu", "bgk"):
        if danistay:
            return DaireTuru("idari", GENEL_KURUL, "Danıştay Genel Kurulu")
        return DaireTuru("adli", GENEL_KURUL, "Yargıtay Büyük Genel Kurulu")
    if danistay and _var(t, "genel kurul", "genel kurulu", "idari isler kurulu"):
        return DaireTuru("idari", GENEL_KURUL, "Danıştay kurulu")
    # 3) bölge mahkemeleri
    bam = tur == "istinaf" or _var(t, "bam", "bolge adliye", "istinaf")
    if _var(t, "bolge idare", "bim"):
        return DaireTuru("idari", ISTINAF, "Bölge İdare Mahkemesi")
    hukuk_d = bool(re.search(r"\bhukuk (?:dairesi|daire)\b|\b\d+\s*hd\b|\bhd\b", t))
    ceza_d = bool(re.search(r"\bceza (?:dairesi|daire)\b|\b\d+\s*cd\b|\bcd\b", t))
    if bam:
        if hukuk_d and not ceza_d:
            return DaireTuru("hukuk", ISTINAF, "BAM hukuk dairesi")
        if ceza_d and not hukuk_d:
            return DaireTuru("ceza", ISTINAF, "BAM ceza dairesi")
        if tur == "istinaf":            # Bedesten istinaf türü yalnız hukuk dairelerini içerir (ISTINAFHUKUK)
            return DaireTuru("hukuk", ISTINAF, "BAM hukuk dairesi")
        return DaireTuru(None, ISTINAF, "BAM (daire türü belirsiz)")
    # yerel mahkemeler (birinci derece)
    if tur == "yerel" or any(_var(t, i) for i in _YEREL_HUKUK + _YEREL_CEZA + _YEREL_IDARI):
        if any(_var(t, i) for i in _YEREL_CEZA):
            return DaireTuru("ceza", YEREL, "yerel ceza mahkemesi")
        if any(_var(t, i) for i in _YEREL_IDARI):
            return DaireTuru("idari", YEREL, "idare/vergi mahkemesi")
        return DaireTuru("hukuk", YEREL, "yerel hukuk mahkemesi")
    # 2) Yargıtay / Danıştay daireleri
    if hukuk_d and not ceza_d and not danistay:
        return DaireTuru("hukuk", DAIRE, "Yargıtay hukuk dairesi")
    if ceza_d and not hukuk_d and not danistay:
        return DaireTuru("ceza", DAIRE, "Yargıtay ceza dairesi")
    if danistay and re.search(r"\b\d+\s*daire|\b(?:idari|vergi) dava dairesi\b|\bdairesi?\b", t):
        return DaireTuru("idari", DAIRE, "Danıştay dairesi")
    return BELIRSIZ


def kademe_adi(kademe: int | None) -> str:
    return _KADEME_ADI.get(kademe, "tür belirsiz")


# ------------------------------------------------------------------ künye adı (yalnız GÖSTERİM)
# Kart, CLI ve MCP kartındaki mahkeme/daire gösterimi. Eşleştirme (daire_norm, kunye_anahtari) bundan etkilenmez:
# ham künye alanı (Kunye.mahkeme / AramaOgesi.mahkeme) değişmez, yalnız yazılan ad üretilir.
KURUM_ONEKI = {"yargitay": "Yargıtay", "yargitay_site": "Yargıtay", "danistay": "Danıştay", "danistay_ka": "Danıştay",
               "aym_bb": "Anayasa Mahkemesi", "aym_norm": "Anayasa Mahkemesi"}
_YARGITAY_KURUL = {"hukuk genel kurul": "HGK", "ceza genel kurul": "CGK", "buyuk genel kurul": "Büyük Genel Kurulu",
                   "ictihadi birlestirme buyuk genel kurul": "İBBGK",
                   "ictihatlari birlestirme buyuk genel kurul": "İBBGK", "ibbgk": "İBBGK"}
_R_YARGITAY_DAIRE = re.compile(r"(\d{1,2}) (hukuk|ceza) daire")


def _yargitay_kisa(mahkeme: str) -> str | None:
    """Yargıtay daire/kurul adının kısa biçimi ("7. Hukuk Dairesi", "7.HD" -> "7. HD"; "Hukuk Genel Kurulu" -> "HGK");
    tanınmazsa None. Daire numarası ve türü korunur."""
    t = daire_norm(mahkeme)
    m = _R_YARGITAY_DAIRE.fullmatch(t)
    if m:
        return f"{int(m.group(1))}. {'HD' if m.group(2) == 'hukuk' else 'CD'}"
    return _YARGITAY_KURUL.get(t)


def kunye_adi(mahkeme_turu: str | None, mahkeme: str | None) -> str | None:
    """Kartta gösterilecek mahkeme/daire adı (yalnız gösterim). Yargıtay (Bedesten "yargitay" ve Yargıtay Karar Arama
    "yargitay_site") kısa ve önekli: "Yargıtay 7. HD", "Yargıtay HGK", "Yargıtay CGK". Tanınmayan Yargıtay adı ile
    Danıştay/AYM adı yalnız kurum önekini alır (zaten önekliyse yinelenmez). Öteki türlerde ad aynen. Boş ad -> None."""
    ad = re.sub(r"\s+", " ", mahkeme or "").strip()
    if not ad:
        return None
    onek = KURUM_ONEKI.get(mahkeme_turu or "")
    if onek == "Yargıtay":
        kisa = _yargitay_kisa(ad)
        if kisa:
            return f"Yargıtay {kisa}"
    if onek and not sade(ad).startswith(sade(onek)):
        return f"{onek} {ad}"
    return ad
