"""mevzuat.gov.tr PDF metninin ayrıştırıcısı: HTML yolu kullanılamazsa yedek. Ağ yok; pypdf yalnız `pdf_metni`nde yüklenir.

PDF metninde biçim (kalın, ortalı, bağlantı) bulunmaz: kenar başlığı, dipnot ve bölüm sınırı satır düzeninden çıkarılır.
Bu çıkarım sezgiseldir ve belgede uyarı olarak yazılır. Metin DÜZELTİLMEZ: bölünmüş kelime birleştirilmez, tire atılmaz.
"""
from __future__ import annotations

import re

from ..harf import tr_buyuk
from .ayristir import _govde_sonu_mu, madde_basi
from .tipler import PDF_NOTU, YOL_PDF, Belge, BelgeKunyesi, Fikra, Madde, MaddeAnahtari

SAYFA_AYRACI = "\f"

DIPNOT_UYARISI = "madde içinde sayıyla başlayan satır var; sayfa altı dipnotu metne karışmış olabilir, PDF'te okuyun"
BITIS_UYARISI = "maddenin nerede bittiği bulunamadı, belge sonuna kadar alındı; PDF'te okuyun"
TIRE_UYARISI = "satır sonunda tireyle bölünmüş kelime olabilir (birleştirilmedi); PDF'te okuyun"
_BASLIK_UYARISI = "PDF yolunda kenar başlığı satır düzeninden sezgisel olarak bulundu; PDF'te denetleyin"
_AYRILAN_DIPNOT = "{} dipnot sezgisel olarak madde metninden ayrıldı; PDF'te denetleyin"

_KUCUK = "a-zçğıöşüâîû"


# ------------------------------------------------------------------ PDF -> metin
def pdf_metni(veri: bytes) -> str:
    """PDF'in metni, sayfalar `SAYFA_AYRACI` ile ayrılmış. pypdf kurulu değilse ImportError yükselir."""
    import io

    from pypdf import PdfReader
    return SAYFA_AYRACI.join((sayfa.extract_text() or "").replace(SAYFA_AYRACI, "\n")
                             for sayfa in PdfReader(io.BytesIO(veri)).pages)


# ------------------------------------------------------------------ dipnotlar
_EN_COK_ATLAMA = 3              # kaçırılan dipnottan sonra yeniden eşleşme payı
_ONCEKI_SAYFA_KUYRUGU = 5       # işaret önceki sayfanın son bu kadar dolu satırında da aranır

_R_SAYILI_SATIR = re.compile(r"(\d{1,3})\s+(\S.*)")
_R_SIRA_EKI = re.compile(r"(?:[ıiuü]?nc[ıiuü])\b")
_R_DIPNOT_ACILISI = re.compile(
    r"\((?:Değişik|Ek|Mülga|İptal|Yürürlükten)\b"
    r"|\d{1,2}[./]\d{1,2}[./]\d{4}\s+tarihli\s+ve\b"
    r"|\d+\s+sayılı\s+Kanun"
    r"|Anayasa\s+Mahkemesi"
    r"|Bu\s+(?:madde|fıkra|bent|ibare|başlık|cümle)")
# İşaretin bitişik olduğu karakter: harf, kapanış ya da rakamı izlemeyen noktalama. Ölçü birimi (m2) ve madde/karar
# kısaltması (m.5, K.3) işaret taşımaz.
_ISARET_ONU = (r"(?:(?<=[^\W\d_])|(?<=[)\]}”’\"'»])|(?<=(?<!\d)[.,;:!?…]))"
               r"(?<!\b[mM])(?<!\b[ck]m)(?<!\b[mfbsEK]\.)(?<!\bmd\.)(?<!\b[Nn]o\.)")
_R_YAPISIK = re.compile(_ISARET_ONU + r"(\d+)(?!\]|[.,]\d)")
_R_IKI_NOKTALI = re.compile(r"(?<=[^\W\d_]):\s+(\d{1,3})\s*$")


def _ardisik_mi(rakamlar: str, no: int) -> bool:
    """Rakam dizisi `no` ya da ona bitişik sonraki işaretlerden mi oluşuyor ("1011" = 10, 11)?"""
    while rakamlar.startswith(str(no)):
        rakamlar = rakamlar[len(str(no)):]
        if not rakamlar:
            return True
        no += 1
    return False


def _isaret_yeri(satir: str, no: int) -> int | None:
    """`no` dipnot işaretinin satırdaki başlangıcı; yoksa None."""
    for m in _R_YAPISIK.finditer(satir):
        if _ardisik_mi(m.group(1), no):
            return m.start(1)
    m = _R_IKI_NOKTALI.search(satir)
    return m.start(1) if m and int(m.group(1)) == no else None


def _kuyruk(govde: list[str]) -> list[int]:
    """Gövdenin son dolu satırlarının konumları, alttan yukarı."""
    konumlar: list[int] = []
    for i in range(len(govde) - 1, -1, -1):
        if govde[i].strip():
            konumlar.append(i)
            if len(konumlar) == _ONCEKI_SAYFA_KUYRUGU:
                break
    return konumlar


def _blok_basi(sayfa: list[str], beklenen: int, onceki: list[str]) -> int | None:
    """Sayfadaki dipnot bloğunun ilk satırı; koşulların tümünü sağlayan satır yoksa None."""
    son_madde = max((i for i, s in enumerate(sayfa) if madde_basi(s.strip())), default=-1)
    for i in range(son_madde + 1, len(sayfa)):
        m = _R_SAYILI_SATIR.match(sayfa[i].strip())
        if not m or not _R_DIPNOT_ACILISI.match(m.group(2)):
            continue
        no = int(m.group(1))
        if beklenen <= no <= beklenen + _EN_COK_ATLAMA and any(
                _isaret_yeri(s, no) is not None for s in (*sayfa[:i], *onceki)):
            return i
    return None


def _blok_oku(satirlar: list[str]) -> dict[int, str]:
    """Dipnot bloğu -> {numara: metin}. Sıradaki numarayla başlayan satır yeni dipnottur ("2 nci maddesi" değil)."""
    parcalar: dict[int, list[str]] = {}
    no = None
    for ham in satirlar:
        satir = " ".join(ham.split())
        if not satir:
            continue
        m = _R_SAYILI_SATIR.match(satir)
        if m and (no is None or (int(m.group(1)) == no + 1 and not _R_SIRA_EKI.match(m.group(2)))):
            no = int(m.group(1))
            parcalar[no] = [m.group(2)]
        else:
            parcalar[no].append(satir)
    return {n: " ".join(p) for n, p in parcalar.items()}


def dipnot_ayir(metin: str) -> tuple[list[str], dict[int, str]]:
    """Sayfa altı dipnotlarını gövdeden ayırır: (bütün sayfaların gövde satırları, {numara: dipnot metni}).
    Ayrılan dipnotun gövdedeki işareti "[N]" olur. Koşulları sağlamayan sayfa olduğu gibi kalır."""
    govde: list[str] = []
    dipnotlar: dict[int, str] = {}
    beklenen = 1
    for ham in metin.replace("\r\n", "\n").replace("\r", "\n").split(SAYFA_AYRACI):
        sayfa = ham.split("\n")
        kuyruk = _kuyruk(govde)
        bas = _blok_basi(sayfa, beklenen, [govde[i] for i in kuyruk])
        if bas is None:
            govde.extend(sayfa)
            continue
        yeni = _blok_oku(sayfa[bas:])
        ust = sayfa[:bas]
        while ust and not ust[-1].strip():
            ust.pop()
        sayfa_basi = len(govde)
        govde.extend(ust)
        aranacak = [*range(len(govde) - 1, sayfa_basi - 1, -1), *kuyruk]
        for no in yeni:
            for i in aranacak:
                yer = _isaret_yeri(govde[i], no)
                if yer is not None:
                    son = yer + len(str(no))
                    govde[i] = f"{govde[i][:yer]}[{no}]{govde[i][son:]}"
                    break
        dipnotlar.update(yeni)
        beklenen = max(yeni) + 1
    return govde, dipnotlar


# ------------------------------------------------------------------ gövde sonrası bölümler
_BOLUNMUS_BASLIK = 3            # bölüm başlığı en çok bu kadar ardışık satıra bölünür
_BAGLAC = {"ve", "veya", "ya", "da", "de", "ile"}


def _baslik_harfli(satir: str) -> bool:
    """Bağlaçlar dışında bütün sözcükleri büyük harfle yazılmış satır ("1/2/2099 TARİHLİ ve 9999 SAYILI KANUNA")."""
    sozcukler = [s for s in satir.split() if any(h.isalpha() for h in s) and s not in _BAGLAC]
    return bool(sozcukler) and all(s == tr_buyuk(s) for s in sozcukler)


def _bolumler(satirlar: list[str], ilk_madde: int) -> dict[str, tuple[int, int]]:
    """Gövdeyi bitiren başlıklar: {"islenemeyen" | "tablo": (başlığın ilk satırı, başlıktan sonraki satır)}."""
    bulunan: dict[str, tuple[int, int]] = {}
    i = ilk_madde + 1
    while i < len(satirlar):
        tur, son = None, i
        while tur is None and son < min(i + _BOLUNMUS_BASLIK, len(satirlar)):
            if not satirlar[son] or madde_basi(satirlar[son]):
                break
            son += 1
            tur = _govde_sonu_mu(" ".join(satirlar[i:son]))
        if tur is None:
            i += 1
            continue
        # Pencere gövde satırından başlamış olabilir: önce ifadeyi taşıyan en kısa parçaya in, sonra başlığın üst
        # satırlarını (büyük harfli) geri al.
        bas = i
        while bas + 1 < son and _govde_sonu_mu(" ".join(satirlar[bas + 1:son])) == tur:
            bas += 1
        while (bas - 1 > ilk_madde and son - bas < _BOLUNMUS_BASLIK and _baslik_harfli(satirlar[bas - 1])
               and not madde_basi(satirlar[bas - 1])):
            bas -= 1
        bulunan.setdefault(tur, (bas, son))
        i = son
    return bulunan


# ------------------------------------------------------------------ kenar başlığı
_EN_COK_BLOK = 4                # boş satırla ayrılmış başlık bloğunun satır sayısı
_EN_COK_BITISIK_BLOK = 6        # boş satırsız düzende KISIM/BÖLÜM ile başlayan blok
_EN_COK_BASLIK_SATIRI = 3

_R_IM = re.compile(r"\s*\[(\d{1,3})\]")
_R_SONDA_RAKAM = re.compile(r"(?:(?<=[^\W\d_])|(?<=:)\s+)(\d{1,3})$")
_R_FIKRA_BASI = re.compile(r"\((\d{1,3})\)(?!\s*(?:numaralı|nolu|sayılı)\b)")
_R_BENT = re.compile(rf"(?:[{_KUCUK}]{{1,2}}\)|\d{{1,3}}[.)])\s")
_R_BOLUM_SOZCUGU = re.compile(r"\b(?:KİTAP|KISIM|BÖLÜM|AYIRIM|AYRIM)\b")


def _imsiz(satir: str) -> str:
    return _R_IM.sub("", satir).strip()


def _buyuk_mu(satir: str) -> bool:
    return any(h.isalpha() for h in satir) and satir == tr_buyuk(satir)


def _baslik_gibi(satir: str, son_satir: bool, uzunluk: int = 200) -> bool:
    s = _imsiz(satir)
    if not s or len(s) > uzunluk or madde_basi(s) or _R_FIKRA_BASI.match(s) or _R_BENT.match(s):
        return False
    if s.endswith(":"):
        return son_satir and not s.endswith("::")
    return s[-1] not in ".;,"


def _cumle_bitti(satir: str) -> bool:
    return _imsiz(satir).endswith((".", ":"))


def _blok_ustu(satirlar: list[str], alt: int, son: int, en_cok: int) -> int | None:
    """`son`da biten dolu satır bloğunun ilk satırı; blok boş satırla ya da belge başıyla ayrılmıyorsa None."""
    bas = son
    while bas - 1 >= alt and satirlar[bas - 1]:
        bas -= 1
        if son - bas >= en_cok:
            return None
    return bas if bas == 0 or not satirlar[bas - 1] else None


def _hepsi_baslik(satirlar: list[str], bas: int, son: int) -> bool:
    return all(_baslik_gibi(satirlar[i], i == son) for i in range(bas, son + 1))


def _baslik_satirlari(blok: list[str]) -> list[str] | None:
    """Başlık bloğundan kenar başlığı satırları (yalnız bölüm başlığıysa boş liste); blok başlık değilse None."""
    buyukler = [i for i, s in enumerate(blok) if _buyuk_mu(_imsiz(s))]
    kalan = blok
    if buyukler:
        k = buyukler[-1]
        kalan = blok[k + (2 if _R_BOLUM_SOZCUGU.search(blok[k]) else 1):]     # bölüm sözcüğünü bölümün adı izler
    while kalan and kalan[0].startswith("("):
        kalan = kalan[1:]
    if 1 <= len(kalan) <= _EN_COK_BASLIK_SATIRI and kalan[0][0].isupper():
        return kalan
    return [] if buyukler else None


def _bosluklu_duzen(satirlar: list[str], alt: int, son: int, arada_bos: bool) -> tuple[int, list[str]] | None:
    bas = _blok_ustu(satirlar, alt, son, _EN_COK_BLOK)
    if bas is None or not _hepsi_baslik(satirlar, bas, son):
        return None
    if arada_bos and not _buyuk_mu(_imsiz(satirlar[bas])):
        # Başlık ile madde arası boşsa blok, önceki maddenin noktasız kalmış son paragrafı da olabilir.
        ust = next((s for s in reversed(satirlar[max(alt - 1, 0):bas]) if s), None)
        if ust is not None and not _cumle_bitti(ust):
            return None
    secilen = _baslik_satirlari(satirlar[bas:son + 1])
    return None if secilen is None else (bas, secilen)


def _bitisik_duzen(satirlar: list[str], alt: int, son: int) -> tuple[int, list[str]] | None:
    """Boş satırsız düzen: önceki cümleyi izleyen tek satır ya da büyük harfli satırla başlayan bölüm bloğu."""
    bas = son
    while bas >= alt and son - bas < _EN_COK_BITISIK_BLOK and _baslik_gibi(satirlar[bas], bas == son):
        if bas - 1 >= 0 and _cumle_bitti(satirlar[bas - 1]):
            if _buyuk_mu(_imsiz(satirlar[bas])):
                secilen = _baslik_satirlari(satirlar[bas:son + 1])
                return None if secilen is None else (bas, secilen)
            if bas == son and satirlar[bas][0].isupper() and _baslik_gibi(satirlar[bas], True, 120):
                return bas, [satirlar[bas]]
            return None
        bas -= 1
    return None


def _baslik_bolgesi(satirlar: list[str], alt: int, madde: int) -> tuple[int, str]:
    """`madde` konumundaki madde başının başlık bölgesi: (bölgenin ilk satırı, ham kenar başlığı). `alt`: önceki madde
    başından sonraki satır; bölge onu aşmaz."""
    son = madde - 1
    arada_bos = son - 1 >= alt and not satirlar[son]
    if arada_bos:                                   # başlık ile madde başı arasında tek boş satır hoş görülür
        son -= 1
    if son < alt or not satirlar[son]:
        return madde, ""
    bulunan = _bosluklu_duzen(satirlar, alt, son, arada_bos) or _bitisik_duzen(satirlar, alt, son)
    if bulunan is None:
        return madde, ""
    bas, secilen = bulunan
    while True:                                     # üstteki ayrı KISIM/BÖLÜM blokları da sonraki maddenindir
        ust = bas - 1
        while ust >= alt and not satirlar[ust]:
            ust -= 1
        if ust < alt or ust == bas - 1:
            break
        ust_bas = _blok_ustu(satirlar, alt, ust, _EN_COK_BLOK)
        if ust_bas is None or not _buyuk_mu(_imsiz(satirlar[ust_bas])) or not _hepsi_baslik(satirlar, ust_bas, ust):
            break
        bas = ust_bas
    return bas, " ".join(secilen)


def _baslik_temizle(ham: str, dipnotlar: dict[int, str]) -> tuple[str, list[int]]:
    """(dipnot işaretsiz başlık, başlıktaki dipnot numaraları)."""
    nolar = [int(n) for n in _R_IM.findall(ham)]
    baslik = _imsiz(ham)
    m = _R_SONDA_RAKAM.search(baslik)
    if m and (baslik[:m.start(1)][-1:].isalpha() or int(m.group(1)) in dipnotlar):
        nolar.append(int(m.group(1)))
        baslik = baslik[:m.start()].rstrip()
    return baslik, nolar


# ------------------------------------------------------------------ madde metni
_R_ILK_FIKRA = re.compile(r"\s*(?:\((?:Değişik|Ek|Mülga|İptal|Yeniden)\b[^()]*\)\s*)*\((\d{1,3})\)")


def _fikralar(satirlar: list[str], etiket_sonu: int) -> tuple[Fikra, ...]:
    """Madde satırları -> fıkralar. İlk satır madde başıdır; `etiket_sonu` "MADDE N-" etiketinin bittiği yerdir."""
    ilk = _R_ILK_FIKRA.match(satirlar[0], etiket_sonu)
    fikralar: list[tuple[int | None, list[str]]] = [(int(ilk.group(1)) if ilk else None, [satirlar[0]])]
    for satir in satirlar[1:]:
        if not satir:
            continue
        m = _R_FIKRA_BASI.match(satir)
        if m:
            fikralar.append((int(m.group(1)), [satir]))
        else:
            yeni_satir = _R_BENT.match(satir) or _R_SAYILI_SATIR.match(satir)
            fikralar[-1][1].append(("\n" if yeni_satir else " ") + satir)
    return tuple(Fikra(no, "".join(parcalar)) for no, parcalar in fikralar)


def _madde_kur(anahtar: MaddeAnahtari, ham_baslik: str, satirlar: list[str], etiket_sonu: int,
               dipnotlar: dict[int, str], belirsiz: bool) -> Madde:
    baslik, nolar = _baslik_temizle(ham_baslik, dipnotlar)
    fikralar = _fikralar(satirlar, etiket_sonu)
    for f in fikralar:
        nolar += [int(n) for n in _R_IM.findall(f.metin)]
    return Madde(anahtar, baslik, fikralar, tuple(dict.fromkeys(n for n in nolar if n in dipnotlar)), belirsiz)


# ------------------------------------------------------------------ künye
_TARIH = r"(\d{1,2}[./]\d{1,2}[./]\d{4})"
_R_NUMARA = re.compile(r"Kanun\s+Numarası\s*:\s*(\d{1,6})?")
_R_KABUL = re.compile(r"Kabul\s+Tarihi\s*:\s*" + _TARIH)
_R_RG = re.compile(r"Resm[îi]\s+Gazete\s*:?\s*Tarih\s*:\s*" + _TARIH
                   + r"(?:.{0,20}?Sayı\s*:\s*(\d[\d.]*(?:\s*\(?[Mm]ükerrer\)?)?))?")
_R_DUSTUR = re.compile(r"Düstur\s*:?\s*Tertip\s*:\s*(\d+)(?:.{0,20}?Cilt\s*:\s*(\d+))?")


def _kunye(satirlar: list[str]) -> BelgeKunyesi:
    tek = " ".join(s for s in satirlar if s)
    numara, kabul = _R_NUMARA.search(tek), _R_KABUL.search(tek)
    rg, dustur = _R_RG.search(tek), _R_DUSTUR.search(tek)
    return BelgeKunyesi(
        ad=(tek[:numara.start()].strip()[:300] or None) if numara else None,
        numara=numara.group(1) if numara else None,
        kabul_tarihi=kabul.group(1) if kabul else None,
        rg_tarihi=rg.group(1) if rg else None,
        rg_sayisi=rg.group(2) if rg else None,
        dustur_tertip=dustur.group(1) if dustur else None,
        dustur_cilt=dustur.group(2) if dustur else None)


# ------------------------------------------------------------------ belge
def pdf_ayristir(metin: str) -> Belge:
    """PDF metnini `Belge`ye çevirir. Madde bulunamazsa `maddeler` boş döner (hata yükseltmez)."""
    ham, dipnotlar = dipnot_ayir(metin)
    satirlar = [" ".join(s.split()) for s in ham]
    baslar = [(i, *mb) for i, s in enumerate(satirlar) if (mb := madde_basi(s))]
    bolumler = _bolumler(satirlar, baslar[0][0]) if baslar else {}
    govde_sonu = min((b for b, _ in bolumler.values()), default=None)
    if govde_sonu is not None:
        baslar = [b for b in baslar if b[0] < govde_sonu]

    bolgeler, alt = [], 0
    for i, _, _ in baslar:
        bolgeler.append(_baslik_bolgesi(satirlar, alt, i))
        alt = i + 1
    maddeler: dict[MaddeAnahtari, Madde] = {}
    for sira, (i, anahtar, etiket_sonu) in enumerate(baslar):
        if anahtar in maddeler:
            continue
        sonuncu = sira + 1 == len(baslar)
        son = (len(satirlar) if govde_sonu is None else govde_sonu) if sonuncu else bolgeler[sira + 1][0]
        maddeler[anahtar] = _madde_kur(anahtar, bolgeler[sira][1], satirlar[i:son], etiket_sonu, dipnotlar,
                                       sonuncu and govde_sonu is None)

    islenemeyen: tuple[str, ...] = ()
    if "islenemeyen" in bolumler:
        bas = bolumler["islenemeyen"][1]
        tablo_basi = bolumler.get("tablo", (len(satirlar),))[0]
        islenemeyen = tuple(s for s in satirlar[bas:tablo_basi if tablo_basi >= bas else None] if s)
    uyarilar = [PDF_NOTU, _BASLIK_UYARISI]
    if dipnotlar:
        uyarilar.append(_AYRILAN_DIPNOT.format(len(dipnotlar)))
    return Belge(kunye=_kunye(satirlar[:baslar[0][0]] if baslar else satirlar[:40]), maddeler=tuple(maddeler.values()),
                 dipnotlar=dipnotlar, tablo=(), tablo_var="tablo" in bolumler, islenemeyen=islenemeyen, yol=YOL_PDF,
                 uyarilar=tuple(uyarilar))


_R_BOLUNMUS_KELIME = re.compile(rf"[{_KUCUK}]-\s+[{_KUCUK}]")


def madde_uyarilari(madde: Madde | None) -> tuple[str, ...]:
    """PDF yolundan gelen maddenin okurken dikkat edilecek yerleri."""
    if madde is None:
        return ()
    uyarilar = []
    if madde.bitis_belirsiz:
        uyarilar.append(BITIS_UYARISI)
    if any(_R_SAYILI_SATIR.match(s) for s in madde.metin.split("\n")[1:]):
        uyarilar.append(DIPNOT_UYARISI)
    if _R_BOLUNMUS_KELIME.search(madde.metin):
        uyarilar.append(TIRE_UYARISI)
    return tuple(uyarilar)
