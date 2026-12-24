# Yapay zekâ ile kurulum adımları

Bu sayfa, kullanıcının "HukukKit'i kur" dediği yapay zekâ uygulaması içindir (Codex, ChatGPT masaüstü, Antigravity, Claude Code). Kendiniz de okuyup uygulayabilirsiniz.

## Uyulacak kurallar

- **Tek onay al.** Başlamadan önce aşağıdaki açıklamayı kullanıcıya göster ve bir kez "Başlayayım mı?" diye sor. Onay gelince kurulumu ara vermeden bitir, adım adım yeniden sorma.
- Onay yalnız bu sayfadaki işlemleri kapsar. Bunların dışında bir şey gerekirse dur ve sor.
- Uygulamanın kendi izin penceresi çıkarsa kullanıcı onaylar. Bu pencereyi atlatmaya ya da izin ayarlarını gevşetmeye çalışma.
- `sudo` ya da yönetici yetkisi kullanma. Uygulamanın ayar dosyasını elle düzenleme; bunu `hukukkit kur` yapar ve önce yedek alır. Depoyu klonlama, gerekmez.
- Hata çıkarsa dur, iletiyi olduğu gibi göster. Başka kaynaktan ya da başka yolla kurmayı deneme.
- Bu bilgisayarda komut çalıştıramıyorsan bunu söyle ve kullanıcıyı [README](../README.md#kurulum)'deki yollara yönlendir.

## 1. Kullanıcıya göster ve bir kez sor

> HukukKit'i kurmak için şunları yapacağım:
>
> - **İnternetten indirme:** HukukKit'i GitHub'daki deposundan indireceğim. Bilgisayarınızda yoksa onu çalıştıran ücretsiz uv aracı (astral.sh) ve Python da inecek.
> - **Kurma:** Hepsi yalnız sizin kullanıcı klasörünüze kurulacak, uv terminalin komut yoluna eklenecek. Yönetici parolası gerekmez.
> - **Bağlama:** Bu uygulamanın ayar dosyasına HukukKit'i ekleyeceğim. Öbür ayarlarınız değişmez.
> - **Deneme:** TBK 344'ün metnini mevzuat.gov.tr'den getireceğim.
>
> İstediğiniz zaman kaldırabilirsiniz. Uygulama ayrıca bir izin penceresi açarsa onaylamanız gerekir. Başlayayım mı?

## 2. Kurulumu tek komutla yap

Aşağıdaki bloğu bölmeden, tek komut olarak çalıştır; böylece uygulama da olabildiğince az izin sorar. Komut internete çıkar ve çalışma klasörünün dışına yazar. Korumalı alanda (sandbox) çalışıyorsan bu izni baştan iste. `Could not resolve host` ya da `Operation not permitted` hatası çoğunlukla bu iznin eksik olduğunu gösterir: izin iste, bir kez yinele.

Bloktaki `chatgpt` sözcüğünü kullanıcının uygulamasına göre seç: ChatGPT masaüstü ve Codex için `chatgpt`, Antigravity için `antigravity`, Claude Desktop için `claude`.

**Mac ve Linux:**

```bash
export PATH="$HOME/.local/bin:$PATH"
{ command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh; } &&
uv tool install https://github.com/durarayhan1-creator/hukukkit/archive/refs/heads/main.zip &&
hukukkit kur chatgpt &&
hukukkit mevzuat madde TBK 344
```

**Windows (PowerShell):**

```powershell
$env:Path = "$HOME\.local\bin;$env:Path"
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex" }
uv tool install https://github.com/durarayhan1-creator/hukukkit/archive/refs/heads/main.zip
if ($LASTEXITCODE -eq 0) { hukukkit kur chatgpt }
if ($LASTEXITCODE -eq 0) { hukukkit mevzuat madde TBK 344 }
```

**Claude Code** kullanılıyorsa `hukukkit kur chatgpt` yerine şunu yaz:

- Mac ve Linux: `claude mcp add --scope user hukukkit -- "$HOME/.local/bin/hukukkit" mcp`
- Windows: `claude mcp add --scope user hukukkit -- "$HOME\.local\bin\hukukkit.exe" mcp`

## 3. Bitir

Neyin kurulduğunu ve hangi dosyanın değiştiğini kullanıcıya kısaca yaz. Uygulamayı tamamen kapatıp yeniden açmasını, sonra "HukukKit ile TBK 344'ün metnini getir" yazmasını söyle. Yeni bağlantı bu oturumda görünmeyebilir.

Antigravity kullanılıyorsa şunu da ilet; izin kuralını sen ekleme, kullanıcı kendisi verir:

> Antigravity, HukukKit'in her aracı için ayrı izin sorar. İlk izin penceresinde izin satırını `mcp(hukukkit/*)` yapıp her zaman izin verirseniz yalnız HukukKit'in araçlarına izin vermiş olursunuz, yeniden sorması gerekmez. `mcp(*)` yazmayın; o, bütün MCP sunucularına izin verir.

## Güncelleme

`uv tool install --reinstall https://github.com/durarayhan1-creator/hukukkit/archive/refs/heads/main.zip`; ardından uygulama kapatılıp açılır. Yeniden bağlamak gerekmez.

## Kaldırma

`hukukkit kur chatgpt --kaldir` (uygulamanın adını değiştirerek), ardından `uv tool uninstall hukukkit`. Claude Code'da bağlantı `claude mcp remove --scope user hukukkit` ile kaldırılır.
