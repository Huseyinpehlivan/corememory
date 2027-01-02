# Ajan bağlantıları · Agent connections

[CoreMemory](../README.md) · [Bağlantı / Connections](BAGLANTI.md) · [Veri sınırları / Data boundaries](PLAN.md) · [Deneme / Exercise](DENEME.md)

| İhtiyacınız | Your goal | Yol / Route |
| --- | --- | --- |
| Tek bilgisayar | One computer | 01 · MCP |
| Ekip veya ikinci cihaz | Team or second device | 02 · Hub |
| Barındırma hizmeti | Managed hosting | 03 · Pehlivan Core |
| Tarayıcıdan erişim | Browser access | 04 · HTTPS |

## 01 · Yerel bağlantı / Local connection

**TR** [Hızlı kurulumu](../README.md#quickstart) tamamlayın. İstemcinizin MCP ayarlarına aşağıdaki tanımı ekleyin. Python yolunu CoreMemory kurulu ortama, veritabanı yolunu ortak yerel dosyanıza göre değiştirin. Windows örneği için C:/work/corememory/data/corememory.db kullanabilirsiniz.

**EN** Complete the [quickstart](../README.md#quickstart). Add this server to your client's MCP configuration. Replace both paths with the Python interpreter where CoreMemory is installed and your shared local database. A Windows path can look like C:/work/corememory/data/corememory.db.

**Claude Desktop · Claude Code · Cursor · Windsurf · Antigravity**

~~~json
{
  "mcpServers": {
    "corememory": {
      "command": "/path/to/venv/bin/python",
      "args": ["-m", "corememory", "--db", "/path/to/data/corememory.db", "mcp"]
    }
  }
}
~~~

**Codex · config.toml**

~~~toml
[mcp_servers.corememory]
command = "/path/to/venv/bin/python"
args = ["-m", "corememory", "--db", "/path/to/data/corememory.db", "mcp"]
~~~

**TR** Mevcut sunucularınızı koruyun. İstemciyi yeniden açın ve örnek proje için son devri isteyin. Boş sonuç alırsanız veritabanı yolunu ve proje kimliğini karşılaştırın. Var olan bir projeyi tek komutta indekslemek ve `CLAUDE.md` / `AGENTS.md` talimatını eklemek için:

~~~bash
python -m corememory attach /path/to/project
~~~

**EN** Preserve existing server entries. Reopen the client and request the last handoff for your sample project. If nothing appears, compare the database path and project ID. To index an existing repository and append the CoreMemory instruction block to `CLAUDE.md` / `AGENTS.md` in one step:

~~~bash
python -m corememory attach /path/to/project
~~~

## 02 · Kendi sunucunuz / Self-hosted Hub

**TR** Depo kökünde .env.example dosyasından özel bir .env oluşturun. Okuma ve yazma için farklı anahtarlar tanımlayın. Hub'ı yerel ağ arayüzünde başlatın ve uzak bağlantıyı yalnızca doğrulanmış HTTPS üzerinden açın.

**EN** Create a private .env from .env.example in the repository root. Configure separate reader and writer tokens. Bind the Hub to loopback and expose remote access only through verified HTTPS.

~~~bash
python -m corememory --db data/corememory.db hub --host 127.0.0.1 --port 3015
~~~

[Docker · systemd · Nginx](../deploy/) · [Veri denetimi / Data review](PLAN.md)

**TR** İstemcide önce hedef adresi ve rolü doğrulayın. Aşağıdaki örnek alan adını değiştirin. Bağlantı aracı .env dosyasını yeniden yazabilir. Önce özel bir yedek alın. İsteğe bağlı `--auto-wire` yerel ajan yapılandırmalarını değiştirir.

**EN** Verify the destination and role on the client. Replace the example domain below. Back up your existing .env privately because the connection tool can overwrite it. The optional `--auto-wire` flag modifies local agent settings.

~~~bash
python tools/connect_agents.py --url https://memory.example.com
python -m corememory remote-brief demo
~~~

## 03 · Yönetilen alan / Managed workspace

**TR** [Planları karşılaştırın](../README.md#pricing). Hizmet için proje sayınızı ve yaklaşık düğüm ihtiyacınızı iletin. Her rol için ayrı bir anahtar çifti oluşturun. Aşağıdaki komutları kendi cihazınızda, iki farklı yeni klasörle kullanın.

**EN** [Compare plans](../README.md#pricing). Send the number of projects and estimated graph nodes. Create a separate key pair for each role. Run these commands on the recipient device using two new directories.

~~~bash
python -m pip install "cryptography>=46"
python tools/handoff.py keygen ../reader-keys
python tools/handoff.py keygen ../writer-keys
~~~

**TR** Yalnızca public.pem dosyalarını ilgili rolü belirterek iletin. SHA-256 parmak izlerini ikinci bir güvenilir kanaldan doğrulayın. Özel anahtarı ve parolayı paylaşmayın. Örnekteki example alan adını değiştirin. Hedef klasör özel, çıktı dosyası yeni olmalıdır.

**EN** Send only the public.pem files with their roles. Confirm SHA-256 fingerprints through a second trusted channel. Keep the private keys and passphrases on the recipient device. Replace example with the assigned tenant ID. Use a private parent directory and a new output file.

~~~bash
python tools/handoff.py receive ../reader-keys/private.pem ../example.reader.sealed example reader ../private/.env
~~~

**TR** Çıktı açık metin anahtar içerir. Dosyayı Git'e eklemeyin. Doğrulanmış COREMEMORY_HUB_URL değerini ekleyin, uygulamanın özel ortamına yükleyin ve /api/v1/whoami yanıtında alan ile rolü kontrol edin. Yazıcı için ayrı ortam kullanın.

**EN** The output contains a plaintext token. Never commit it. Add the verified COREMEMORY_HUB_URL, load the file into the application's private environment and check the tenant and role via /api/v1/whoami. Keep the writer in a separate environment.

## 04 · ChatGPT Actions, Hermes & HTML

**TR** Actions için kendi Hub adresinizdeki /openapi.json şemasını içe aktarın. Bearer anahtarını kimlik doğrulama ayarına girin. ChatGPT ve Hermes durum sorguları için okuyucu rolü yeterlidir. Yazma yetkisini yalnızca kaydetmesi gereken ajanlara verin.

**EN** Import /openapi.json from your own Hub for Actions. Set the Bearer token in authentication settings. The reader role is sufficient for ChatGPT and Hermes status requests. Give write access only to agents that need to save records.

~~~bash
python tools/brain_web.py --db data/corememory.db --out data/brain/index.html
~~~

**TR** HTML çıktısı proje verisi içerir. Erişimi sınırlandırın. /brain/ sayfasını kendi sunucunuzda yayımlarsanız kimlik doğrulaması kullanın.

**EN** The generated HTML contains project data. Restrict access and require authentication if you host /brain/ on your server.
