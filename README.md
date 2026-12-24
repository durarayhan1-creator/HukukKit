# HukukKit

HukukKit, Claude'a, ChatGPT'ye ve Gemini'ye Türk hukukunun resmî kaynaklarını açar. Yapay zekâya bir hukuk sorusu sorduğunuzda karar numarasını ya da madde metnini hafızasından uydurmaz; Yargıtay, Danıştay, Anayasa Mahkemesi ve mevzuat.gov.tr'ye bakar, okuduğu kararın bağlantısını da önünüze koyar.

**Neler yapar?**

- Konuya, daireye, tarihe ya da esas/karar numarasına göre **karar arar**, kararın tam metnini getirir.
- Kanun maddesinin **resmî metnini** getirir; maddeyi hangi kanunun değiştirdiğini Resmî Gazete bağlantısıyla gösterir.
- Bir dilekçedeki karar ve madde **atıflarını tek tek denetler**: künye tutuyor mu, karar gerçekten var mı?

Ücretsizdir; üyelik ya da anahtar istemez. Bilgisayarınızda çalışır.

## Hangi uygulamada nasıl çalışır?

| Uygulama | Nasıl bağlanır | Hangi hesapla |
|---|---|---|
| **Claude Desktop** (Mac, Windows) | Doğrudan bilgisayarınızda · [kurulum](#claude-desktop-indir-çift-tıkla) | Ücretsiz hesap yeter |
| **Claude Code** | Doğrudan bilgisayarınızda · [kurulum](#chatgpt-masaüstü-codex-antigravity-claude-code-yapay-zekâya-kurdurun) | Ücretli plan ister |
| **ChatGPT masaüstü uygulaması, Codex** | Doğrudan bilgisayarınızda · [kurulum](#chatgpt-masaüstü-codex-antigravity-claude-code-yapay-zekâya-kurdurun) | Bütün planlarda açılıyor; ücretsiz planda MCP'nin açık olduğu belgelerde kesin yazmıyor |
| **Antigravity** (Google, Gemini modelleriyle) | Doğrudan bilgisayarınızda · [kurulum](#chatgpt-masaüstü-codex-antigravity-claude-code-yapay-zekâya-kurdurun) | Ücretsiz plan yeter |
| **Gemini CLI** | Doğrudan bilgisayarınızda · [kurulum](#gemini) | Kurumsal lisans ya da ücretli API anahtarı |
| **claude.ai** (web, telefon) | İnternet adresi ister · [uzaktan kullanım](#web-ve-telefondan-kullanım) | Ücretsiz hesapta bir özel bağlayıcı |
| **ChatGPT web** | İnternet adresi ister · [uzaktan kullanım](#web-ve-telefondan-kullanım) | Business, Enterprise ve Edu; kişisel planlarda açık olup olmadığı belgelerde net değil |
| **Gemini web ve telefon** | Türkiye'den bağlanamıyor | Özel uygulama ekleme şimdilik yalnız ABD'de |

Kaynaklar (24.12.2026'da bakıldı): [Claude bağlayıcıları](https://claude.com/docs/connectors/custom/remote-mcp), [Claude masaüstü eklentileri](https://claude.com/docs/connectors/custom/desktop-extensions), [Claude Code](https://code.claude.com/docs/en/mcp), [ChatGPT ve Codex](https://learn.chatgpt.com/docs/extend/mcp), [ChatGPT web](https://help.openai.com/en/articles/12584461-developer-mode-and-mcp-apps-in-chatgpt), [Antigravity](https://antigravity.google/docs/mcp/), [Gemini CLI'nin yeni durumu](https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/), [Gemini web](https://support.google.com/gemini/answer/17209137). Bu uygulamalar sık değişiyor; menü adı tutmazsa ilgili sayfaya bakın.

## Kurulum

Uygulamanızı seçin. İlk iki yolda terminal açmanız gerekmez.

### Claude Desktop: indir, çift tıkla

1. [Son sürüm sayfasından](https://github.com/durarayhan1-creator/hukukkit/releases/latest) `hukukkit.mcpb` dosyasını indirin.
2. Dosyaya çift tıklayın, açılan pencerede **Yükle** (İngilizce arayüzde **Install**) deyin.

Claude bu sırada "uzantıya bilgisayarınızdaki her şeye erişim izni verilir" diye uyarır. Uyarıyı HukukKit değil, Claude gösterir: uzantılar da bilgisayardaki öbür programlar gibi sizin yetkinizle çalışır ve gösterilen geliştirici bilgisini Anthropic doğrulamamıştır. HukukKit bu yetkiyi belgelerinizi taramak için kullanmaz; resmî sitelere bağlanır, okuduklarını kendi önbellek klasöründe tutar. Kaynak kodu bu depoda, inceleyebilirsiniz. Dosyayı yalnız buradan indirin.

### ChatGPT masaüstü, Codex, Antigravity, Claude Code: yapay zekâya kurdurun

Şu metni kopyalayıp uygulamaya yapıştırın:

```text
https://github.com/durarayhan1-creator/hukukkit adresindeki HukukKit'i bilgisayarıma kur ve bu uygulamaya bağla.
Yalnız depodaki docs/YAPAY-ZEKA-ILE-KURULUM.md dosyasının adımlarını izle.
Başlamadan önce yapacaklarını Türkçe, kısaca açıkla ve tek bir onay iste; sonra kurulumu bitir.
```

Yapay zekâ önce ne yapacağını özetler, bir kez onayınızı alır ve kurar. Uygulamanın kendi güvenlik penceresi ayrıca çıkarsa onu da onaylayın. Bitince uygulamayı tamamen kapatıp yeniden açın.

Bu yol, uygulama bilgisayarınızda komut çalıştırabiliyorsa işler. claude.ai, ChatGPT ve Gemini'nin web sayfaları ile telefon uygulamaları bilgisayarınıza program kuramaz. Uygulamanız komut çalıştıramadığını söylerse [terminalden kurun](#terminalden-kurulum).

Gemini modellerini kullanmak için Google'ın masaüstü uygulaması [Antigravity](https://antigravity.google/) gerekir.

### Bilgisayarımda ne değişecek?

- **Kurulan:** HukukKit ve onu çalıştıran ücretsiz [uv](https://docs.astral.sh/uv/) aracı. Yönetici parolası istemez.
- **Değişen:** Yalnız seçtiğiniz uygulamanın bağlantı ayarı. HukukKit öbür ayarlara dokunmaz, dosyanın önceki hâlini yanına yedekler.
- **Yapabildiği:** Resmî sitelerde arama yapar, karar ve mevzuat okur. Belgelerinizi değiştirmez. İstediğiniz an [kaldırabilirsiniz](#güncelleme-ve-kaldırma).

### Deneyin

Uygulamada yeni bir sohbet açıp sorun:

> HukukKit ile TBK 344'ün metnini getir.

Uygulama ilk kullanımda izin isteyebilir.

**Antigravity her aramada izin soruyorsa:** İzin penceresindeki satırı `mcp(hukukkit/*)` yapıp her zaman izin verin. Bu kural yalnız HukukKit'in araçlarını kapsar. `mcp(*)` yazmayın; o, bütün MCP sunucularına izin verir. Ayrıntı: [Antigravity izinleri](https://antigravity.google/docs/permissions/).

## Ne sorabilirsiniz?

- *İşe iadede işverenin fesih sebebini açık ve kesin bildirmemesi konusunda 2024 sonrası Yargıtay kararlarını bul, üçünü oku, bağlantılarıyla özetle.*
- *Kira tespit davasında hak ve nesafet indirimi oranı için Yargıtay ne diyor? Aleyhe karar varsa onu da göster.*
- *HMK 107 hâlâ yürürlükte mi? Değiştiren kanunu Resmî Gazete bağlantısıyla göster.*
- *Şu dilekçedeki bütün karar ve madde atıflarını HukukKit ile denetle, tutmayanları listele.* (Metni yapıştırın.)
- *Ortak velayet hakkında Anayasa Mahkemesi'nin bireysel başvuru kararı var mı?*

İyi sonuç almanın üç yolu var. Olayı birkaç anahtar sözcükle anlatın. Önemli gördüğünüz kararın **tam metnini okutun**; özete güvenmeyin. Dilekçe bittiğinde atıfları bir de denetletin.

### Sonuçlardaki etiketler

| Etiket | Anlamı |
|---|---|
| **OKUNDU** | Tam metin resmî kaynaktan alındı. |
| **YALNIZ_KÜNYE** | Karar bulundu ama metni okunamadı ya da künyesi metinle karşılaştırılamadı. Bağlantıdan kendiniz açın. |
| **ERİŞİLEMEDİ** | Kaynak o an yanıt vermedi. "Karar yok" demek değildir. |
| **EŞLEŞTİ** / **KISMİ** / **EŞLEŞMEDİ** | Atıf denetiminin sonucu: künye tutuyor / bir kısmı tutuyor / tutmuyor. |

## Güncelleme ve kaldırma

Uygulamanızda "HukukKit'i güncelle" ya da "HukukKit'i kaldır" diyerek de yaptırabilirsiniz. `.mcpb` ile kurduysanız güncellemek için yeni dosyayı indirip çift tıklayın, kaldırmak için Claude'un eklenti ayarlarını kullanın.

Komutla yapmak isterseniz:

Yeni sürüme geçmek için:

```bash
uv tool install --reinstall https://github.com/durarayhan1-creator/hukukkit/archive/refs/heads/main.zip
```

Uygulamayı kapatıp açmanız yeter; yeniden bağlamanıza gerek kalmaz. Yenilikler [değişiklik günlüğünde](CHANGELOG.md).

Kaldırmak için önce bağlantıyı, sonra programı silin (`claude` yerine kendi uygulamanızı yazın):

```bash
hukukkit kur claude --kaldir
```

```bash
uv tool uninstall hukukkit
```

## Terminalden kurulum

Komut yazmayı tercih edenler için aynı kurulum iki adımdır.

### 1. HukukKit'i kurun

**Mac:** Terminal'i açın (⌘ + boşluk tuşlarına basıp *Terminal* yazın). Aşağıdaki satırı yapıştırıp Enter'a basın. Bu, HukukKit'i kuran ve güncelleyen ücretsiz [uv](https://docs.astral.sh/uv/) aracını yükler:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

**Windows:** Başlat menüsünden *PowerShell*'i açın ve şunu yapıştırın:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Pencereyi **kapatıp yeniden açın**. Mac'te de Windows'ta da şu komutla HukukKit'i kurun:

```bash
uv tool install https://github.com/durarayhan1-creator/hukukkit/archive/refs/heads/main.zip
```

Kurulduğunu görmek için:

```bash
hukukkit --version
```

Bir sürüm numarası çıkıyorsa ilk adım tamam. "Komut bulunamadı" diyorsa `uv tool update-shell` yazıp pencereyi bir kez daha kapatıp açın.

### 2. Uygulamanıza bağlayın

#### Claude

**Claude Desktop.** Terminalde şunu çalıştırın, sonra Claude'u tamamen kapatıp (Mac'te ⌘Q) yeniden açın:

```bash
hukukkit kur claude
```

**Claude Code.** Terminalde:

```bash
claude mcp add --scope user hukukkit -- hukukkit mcp
```

#### ChatGPT

**ChatGPT masaüstü uygulaması ve Codex** aynı ayarı kullanır; bir kez bağlamak ikisine de yeter. Terminalde şunu çalıştırın, sonra uygulamayı kapatıp yeniden açın:

```bash
hukukkit kur chatgpt
```

Elle eklemek isterseniz uygulamada **Settings → MCP servers → Add server** yolunu izleyin; komut olarak `hukukkit`, argüman olarak `mcp` yazın.

#### Gemini

Google, Gemini CLI'yi 18 Haziran 2026'da kişisel hesaplara kapattı; yerine **Antigravity** geçti. [Antigravity'yi kurup](https://antigravity.google/) Google hesabınızla girin, sonra terminalde:

```bash
hukukkit kur antigravity
```

Kurumsal lisansla ya da ücretli API anahtarıyla Gemini CLI kullanıyorsanız `hukukkit kur gemini-cli` yazın.

> `hukukkit kur`, uygulamanın ayar dosyasına yalnız HukukKit satırlarını ekler, öbür ayarlarınıza dokunmaz ve dosyanın önceki hâlini yanına yedekler. Ne yapacağını önceden görmek için sonuna `--goster`, geri almak için `--kaldir` ekleyin.

## Web ve telefondan kullanım

Web siteleri ve telefon uygulamaları bilgisayarınızdaki programı göremez, bir internet adresi ister. HukukKit bunun için erişim anahtarıyla korunan bir kipte çalışır; bir "tünel" de ona geçici ya da kalıcı bir adres verir. Bilgisayarınız açık kaldığı sürece çalışır. Masaüstü uygulaması kullanıyorsanız bu bölüme ihtiyacınız yok.

| Ücretsiz tünel | Hesap | Adres |
|---|---|---|
| [Cloudflare hızlı tünel](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/) | Gerekmez | Her açılışta değişir; deneme için uygun |
| [ngrok](https://ngrok.com/docs/pricing-limits/free-plan-limits/) | Ücretsiz hesap | Sabit; ayda 1 GB sınırı var |
| [Tailscale Funnel](https://tailscale.com/kb/1223/funnel) | Ücretsiz hesap | Sabit; ücretsiz planı [ticari olmayan kullanım](https://tailscale.com/pricing) içindir |

Aşağıdaki örnek Cloudflare hızlı tünelle yapılır.

1. [cloudflared'ı kurun](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/) (Mac'te `brew install cloudflared`), sonra tüneli açın. Ekrana `https://….trycloudflare.com` biçiminde bir adres yazar; bu pencereyi açık bırakın:

   ```bash
   cloudflared tunnel --url http://127.0.0.1:8765
   ```

2. İkinci bir terminal penceresinde kendinize bir anahtar üretin ve bir yere not edin:

   ```bash
   hukukkit mcp anahtar
   ```

3. Aynı pencerede sunucuyu başlatın. `ANAHTAR` yerine ürettiğiniz anahtarı, `ALAN` yerine tünel adresini `https://` olmadan yazın.

   Mac ve Linux:

   ```bash
   HUKUKKIT_MCP_ANAHTAR='ANAHTAR' hukukkit mcp --http 8765 --http-host ALAN
   ```

   Windows PowerShell:

   ```powershell
   $env:HUKUKKIT_MCP_ANAHTAR='ANAHTAR'; hukukkit mcp --http 8765 --http-host ALAN
   ```

4. Uygulamaya vereceğiniz adres `https://ALAN/mcp/ANAHTAR` olur.
   - **claude.ai:** [Connectors sayfasında](https://claude.ai/customize/connectors) **Add → Add custom connector**. Adresi yapıştırın, giriş yöntemi olarak girişsiz (*No sign-in*) seçeneğini kullanın. Eklediğiniz bağlayıcı telefonda da görünür.
   - **ChatGPT web:** **Plugins → + → Add custom MCP server**. Adresi yapıştırın, kimlik doğrulama olarak *No authentication* seçin.

**Bu adresi parola gibi koruyun:** bilen herkes HukukKit'i sizin bilgisayarınız üzerinden kullanabilir. Paylaştıysanız ya da kuşkulandıysanız yeni anahtar üretip sunucuyu yeniden başlatın. Sunucu yalnız arama yapar, bilgisayarınızdaki dosyaları açmaz; anahtarsız dışarı açılmayı da kabul etmez. İşiniz bitince iki pencerede de Ctrl+C'ye basın.

## Sorun giderme

| Belirti | Çözüm |
|---|---|
| `uv` ya da `hukukkit` bulunamadı | Terminali kapatıp açın. Sürerse `uv tool update-shell` yazıp yeniden açın. |
| Uygulama HukukKit'i görmüyor | Uygulamayı tamamen kapatıp açın (pencereyi kapatmak yetmez). Sonra `hukukkit kur claude` komutunu yeniden çalıştırın; "zaten ekli" diyorsa ayar yerindedir. |
| "ayar dosyası geçerli JSON/TOML değil" | Dosya daha önce elle bozulmuş. HukukKit böyle bir dosyaya dokunmaz; iletide yazan dosyayı düzeltin ya da adını değiştirip komutu yineleyin. |
| Yapay zekâya kurdururken `Could not resolve host` | Codex ve ChatGPT masaüstü, komutları [varsayılan olarak internete kapalı](https://learn.chatgpt.com/docs/agent-approvals-security) çalıştırır. "Bu komut için ağ izni iste" yazın, çıkan pencereyi onaylayın. |
| ERİŞİLEMEDİ, "çok fazla istek" | Resmî site kısa süreliğine sınır koymuştur. Birkaç dakika bekleyin; arka arkaya denemek süreyi uzatır. |
| "doğrulama gerekiyor (CAPTCHA)" | Site insan doğrulaması istiyor. HukukKit bunu aşmaz. Sayfayı tarayıcıda kendiniz açın ya da daha sonra deneyin. |
| Yapay zekâ HukukKit'i kullanmadan cevap veriyor | Soruya "HukukKit ile" diye başlayın ve kararın bağlantısını isteyin. Bağlantısı olmayan karara güvenmeyin. |
| Tünelde 403 ya da 404 | 403: `--http-host` tünel adresiyle aynı değil. 404: adresteki anahtar yanlış. |

Sorun sürerse [sorun bildirin](https://github.com/durarayhan1-creator/hukukkit/issues). Bildirimde uygulamanın adını, `hukukkit --version` çıktısını ve hata iletisini yazın; müvekkil bilgisi yazmayın.

## Sınırlar ve gizlilik

- **Her karar yayımlanmıyor.** HukukKit yalnız resmî sitelerin herkese açtığı kararları görür. "Bulunamadı" sonucu, öyle bir karar olmadığı anlamına gelmez.
- **Yorum size ait.** HukukKit kaynağı getirir; kararın olayınıza uyup uymadığını, güncel olup olmadığını siz değerlendirirsiniz. Süre hesabı yapmaz, hukuki görüş vermez.
- **Atıfı son kez kendiniz açın.** Dilekçeye girecek her kararın bağlantısına bir kez bakın. Denetim alışılmış künye yazımlarını tanır; çok farklı yazılmış bir atıfı kaçırabilir. Sonuç listesindeki atıf sayısını dilekçenizdekiyle karşılaştırın.
- **Arama sözcükleriniz resmî siteye gider**, sorunuzun kendisi de kullandığınız yapay zekâ şirketine. Aramalara müvekkil adı ya da T.C. kimlik numarası yazmayın.
- HukukKit kullanım verisi toplamaz. Okuduğu kararları aynı isteği yinelememek için bilgisayarınızdaki bir önbellekte tutar.
- Resmî siteler zaman zaman yavaşlar, değişir ya da kapanır. Proje bu kurumların hiçbiriyle bağlantılı değildir.

## Lisans

© 2026 Ayhan Durar. Bütün hakları saklıdır.

HukukKit'i kişisel ve mesleki işlerinizde ücretsiz kullanabilirsiniz. Kopyalayıp dağıtmak, değiştirmek, satmak ya da ücretli hizmet olarak sunmak yazılı izne bağlıdır. Yazılım garanti verilmeden, olduğu gibi sunulur. Tam metin: [LICENSE](LICENSE). Bir meslektaşınıza önermek isterseniz bu sayfanın bağlantısını gönderin.
