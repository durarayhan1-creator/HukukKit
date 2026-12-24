"""karar_ara çıktısının üst sınırı (MCP içerik metni ve CLI metni). Ağ erişimi yoktur.

Tek yanıt en çok CIKTI_SINIRI (30.000) karakterdir. Aşılırsa önce kartlar kısalır (künye + link + alaka sınıfı); yine
aşılırsa kartlar sonuç sayfalarına bölünür, istenen sayfa verilir ve yanıtta "devamı: sayfa=N" bildirilir. Sayfalama
açgözlüdür ve belirlenimcidir: aynı kart listesi aynı sayfalara bölünür (arama önbellekten yinelenince devam tutarlıdır).
"""
from __future__ import annotations

from typing import Callable

CIKTI_SINIRI = 30_000


def sayfalara_bol(n: int, olc: Callable[[int, int], int], sinir: int = CIKTI_SINIRI) -> list[tuple[int, int]]:
    """[0, n) aralığını ardışık (baş, son) dilimlerine böler; her dilimin olc(baş, son) değeri sınırı aşmaz (tek kartlık
    dilim sınırı aşsa bile tek başına bir sayfa olur). n == 0 ise tek boş sayfa."""
    if n <= 0:
        return [(0, 0)]
    dilimler: list[tuple[int, int]] = []
    bas = 0
    while bas < n:
        son = bas + 1
        while son < n and olc(bas, son + 1) <= sinir:
            son += 1
        dilimler.append((bas, son))
        bas = son
    return dilimler


def devam_notu(sayfa: int, toplam: int, onek: str = "sayfa=") -> str | None:
    return f"devamı: {onek}{sayfa + 1}" if sayfa < toplam else None


KUNYE_ALAN_SINIRI = 500     # kısa kartta künye alanı başına en çok karakter (bozuk/aşırı uzun kaynak alanına karşı)
KISALTILDI = "… (kısaltıldı)"


def kunye_kisalt(kart, sinir: int = KUNYE_ALAN_SINIRI):
    """Kısa kart gösterimi için kartın kopyası: `sinir`i aşan künye alanları kısaltılır (tek kart tek başına çıktı
    sınırını aşmasın). Asıl kart değişmez; oturum kaydına asıl kart girer."""
    import dataclasses
    kunye = kart.kunye
    uzun = {ad: deger[:sinir] + KISALTILDI for ad, deger in dataclasses.asdict(kunye).items()
            if isinstance(deger, str) and len(deger) > sinir}
    return dataclasses.replace(kart, kunye=dataclasses.replace(kunye, **uzun)) if uzun else kart


def sayfa_denetle(sayfa: int, toplam: int, kart_sayisi: int, ad: str = "'sayfa'") -> str | None:
    """İstenen sonuç sayfası geçersizse anlaşılır hata iletisi, geçerliyse None."""
    if kart_sayisi == 0 and sayfa > 1:
        return f"bu aramada sonuç yok; {ad} yalnız 1 olabilir"
    if sayfa > toplam:
        return f"{ad} en çok {toplam} olabilir (bu aramada {toplam} sonuç sayfası var)"
    return None
