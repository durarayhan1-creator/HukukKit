# Komut satırından kullanım

HukukKit'i yapay zekâ uygulaması olmadan, Terminal'den ya da PowerShell'den de kullanabilirsiniz. Önce programı kurmanız gerekir. Kurulum ve bağlama için [README](../README.md).

| Komut | Ne yapar | İnternet |
|---|---|---|
| `karar` | Yargı kararı arar ve getirir | Kullanır |
| `mevzuat` | Kanun maddesinin resmî metnini getirir | Kullanır |
| `dogrula` | Metindeki karar ve madde atıflarını denetler | Kullanır |

Her komutun bütün seçeneklerini `--help` gösterir, örneğin `hukukkit karar ara --help`. Aşağıda BÜYÜK harfli sözcüklerin yerine kendi değerinizi yazın. Köşeli ayraç içindekiler isteğe bağlıdır. Örneklerdeki karar numaraları uydurmadır.

## Karar

```bash
hukukkit karar ara "kira tespit davası" --oku 2
hukukkit karar ara "fesih bildirimi" --mahkeme yargitay --tarih-bas 01.01.2024
hukukkit karar getir KARAR_KİMLİĞİ --metin    # kimliği arama sonucundan kopyalayın
```

| Seçenek (`karar ara`) | Ne işe yarar |
|---|---|
| `--mahkeme TÜR,...` | `yargitay`, `danistay`, `istinaf`, `yerel`, `kyb`, `uyap_emsal`, `danistay_ka`, `yargitay_site`, `aym_bb`, `aym_norm` |
| `--kol KOL` | `hukuk`, `ceza`, `idare`, `vergi` ya da `otomatik` (varsayılan) |
| `--yerel` | İlk derece mahkemesi kararlarını da arar |
| `--tarih-bas`, `--tarih-bit` | Karar tarihi aralığı, `GG.AA.YYYY` |
| `--daire`, `--esas`, `--karar` | Daire adı, esas ya da karar numarasıyla süzer (`--esas 2099/1`) |
| `--sorgu EK_SORGU`, `--zenginlestir` | Ek bir ifadeyi ya da eş anlamlı terimleri de arar |
| `--karsi-gorus` | Ters yöndeki kararları ayrı bir blokta arar |
| `--sirala` | `alaka_tarih` (varsayılan), `alaka` ya da `tarih` |
| `--alaka-denetimi` | `alaka` ve `tarih` sıralamasında da metin okuyup uygunluğu ölçer |
| `--oku N` | İlk N kararın tam metnini de alır (en çok 5) |
| `--adet N` | Kaynak başına sonuç sayısı (1-100, varsayılan 50) |
| `--sayfa N`, `--kaynak-baslangic N` | Uzun çıktının ya da kaynağın sonraki sayfası |
| `--sure-butcesi SN`, `--devam` | Aramayı süreyle sınırlar, sonra kaldığı yerden sürdürür |
| `--alaka-metin-sayisi`, `--aym-metin-sayisi`, `--metin-kotasi`, `--istek-butcesi` | Kaç kararın metninin okunacağını sınırlar (bkz. [Ayarlar](#ayarlar)) |

`karar getir` ayrıca `--esas`, `--karar`, `--tarih` ve `--mahkeme-adi` alır. Verdiğiniz künyeyi karar metniyle karşılaştırır.

Tarayıcıdan kaydettiğiniz `karararama.yargitay.gov.tr` sayfasını (`.html`, `.mhtml`, `.webarchive`) internete çıkmadan okutabilirsiniz:

```bash
hukukkit karar ara --dosya sonuc-listesi.html
hukukkit karar getir --dosya karar.html --metin

# kaynak listesi çıkarmak ve saklanan sonuçları silmek
hukukkit karar ara "kira tespit davası" --json > kartlar.json
hukukkit karar atif-listesi kartlar.json      # kaynak linkleri ve okunamayanlar listesi
hukukkit karar onbellek temizle               # saklanan sonuçları siler (--suresi-dolan: yalnız eskileri)
```

## Mevzuat

```bash
hukukkit mevzuat ara "tebligat" --tur yonetmelik
hukukkit mevzuat madde HMK 107
hukukkit mevzuat kart TBK 344 "geçici 1"
```

Kanunu kısaltmasıyla, numarasıyla, tam adıyla ya da sitedeki kimliğiyle (`tür.tertip.numara`) yazabilirsiniz. Madde `136`, `183/A`, `"geçici 3"`, `"ek 2"` ya da `"mükerrer 80"` biçiminde verilir. `madde` metni ve bağlantıları yazar. `kart` birden çok madde alır ve her biri için durumlu bir kart üretir.

| Seçenek | Ne işe yarar |
|---|---|
| `--tur TÜR` | `kanun`, `yonetmelik`, `teblig`, `cb_karari` ya da sayı kodu |
| `--adet N` | `ara` sonuç sayısı (varsayılan 10, en çok 50) |
| `--rg-denetle` | `kart`: Resmî Gazete bağlantısının açıldığını da denetler |
| `--rg-yok` | `kart`: Resmî Gazete bağlantısı yerine ana sayfayı yazar |
| `--dosya SAYFA.html` | `madde` ve `kart`: tarayıcıdan kaydettiğiniz mevzuat sayfasını internetsiz okur |

`mevzuat.gov.tr` yanıt vermezse maddenin sayfasını tarayıcıda açıp kaydedin, sonra `--dosya` ile okutun.

## Atıf denetimi (dogrula)

```bash
hukukkit dogrula dilekce.md
```

Girdi UTF-8 düz metin ya da Markdown olmalıdır; `-` yazarsanız metni standart girdiden okur. Her atıf `EŞLEŞTİ`, `KISMİ`, `BELİRSİZ`, `EŞLEŞMEDİ` ya da `DOĞRULANAMADI` sonucunu alır.

| Seçenek | Ne işe yarar |
|---|---|
| `--oku-yok` | Karar metinlerini okumaz, yalnız künyeyi karşılaştırır |
| `--yargitay-site` | Yargıtay atıflarını Karar Arama sitesinde de arar |
| `--yargitay-kayit KLASÖR` | Kaydettiğiniz Yargıtay sayfalarında da arar |

`karar`, `mevzuat` ve `dogrula` komutları ortak olarak `--bekleme SN` (istekler arası süre, en az 1 sn), `--onbellek KLASÖR` ve `--onbellek-yok` alır. `--json` ise çıktıyı programların okuyacağı biçimde verir.

## Ayarlar

Ayar komuttaki seçenekle, `HUKUKKIT_…` ortam değişkeniyle ya da ayar dosyasıyla verilir; öncelik bu sıradadır. Ayar dosyası `~/.config/hukukkit/ayar.toml` yolundadır (başka yer için `HUKUKKIT_AYAR`); satırlar `mevzuat_dizin = "/yol/klasor"` biçimindedir.

| Ayar dosyasındaki ad | Ortam değişkeni (`HUKUKKIT_` ile) | Açıklama |
|---|---|---|
| `onbellek` | `ONBELLEK` | Önbellek klasörü; boşsa kullanıcının önbellek klasörü |
| `mevzuat_dizin` | `MEVZUAT_DIZIN` | Uygulamaya bağlıyken kayıtlı mevzuat sayfalarının okunacağı klasör; boşsa kapalı, Windows'ta kullanılamaz |
| `karar_dizin` | `KARAR_DIZIN` | Aynısı, kayıtlı Yargıtay sayfaları için |
| `alaka_metin_sayisi` | `ALAKA_METIN_SAYISI` | Bir seferde okunan yeni karar metni (varsayılan 10, 0 kapatır) |
| `aym_metin_sayisi`, `metin_kotasi` | `AYM_METIN_SAYISI`, `METIN_KOTASI` | Toplam sınır: Anayasa Mahkemesi (30); Yargıtay ve istinaf (25) |
| `istek_butcesi` | `ISTEK_BUTCESI` | Bu istek sayısından sonra metin okunmaz (80) |
| `sure_butcesi` | `SURE_BUTCESI` | Arama süresi, sn (komut satırında sınırsız, uygulamada 45) |
| `yenilik_gecisi` | `YENILIK_GECISI` | "En yeni" bloğu (1 açık, 0 kapalı) |
| yok | `ALAKA_ARALIK` | Aranan sözcükler arasında en çok kaç sözcük olabilir (4) |
| yok | `KARAR_BEKLEME`, `MEVZUAT_BEKLEME` | İstekler arası bekleme, sn (1) |

## HTTP kipi

Uygulamalar HukukKit'i genellikle kendisi çalıştırır. İnternet adresi isteyen web ve telefon kullanımı için HTTP kipi vardır; adım adım anlatımı [README](../README.md)'dedir.

```bash
hukukkit mcp anahtar            # rastgele erişim anahtarı üretir
hukukkit mcp --http 8765        # yalnız bu bilgisayardan erişilir
```

| Seçenek | Ne işe yarar |
|---|---|
| `--http PORT` | HTTP kipini açar |
| `--http-adres IPV4` | Bağlanılacak adres (varsayılan `127.0.0.1`) |
| `--http-host ALAN` | Tünelin alan adı; yinelenebilir |
| `--http-origin ORIGIN` | Tarayıcıdan bağlanan istemcinin adresi; yinelenebilir |
| `--http-dakikada N` | Dakikadaki en çok istek (varsayılan 120) |
| `--grup karar\|mevzuat\|dogrula`, `--onbellek KLASÖR` | Yalnız bir araç grubunu açar; önbellek klasörü |

`127.0.0.1` dışındaki adres, alan adı ya da Origin kullanacaksanız anahtarı `HUKUKKIT_MCP_ANAHTAR` ortam değişkeniyle vermeniz zorunludur. HTTP kipinde `mevzuat_dizin` ve `karar_dizin` ayarları uygulanmaz; bilgisayarınızdaki dosyalar bu yoldan okunamaz. İstemci `/mcp/ANAHTAR` adresine ya da `Authorization: Bearer ANAHTAR` başlığıyla `/mcp` adresine bağlanır.
