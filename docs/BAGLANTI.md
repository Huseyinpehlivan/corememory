# Çoklu Ajan Bağlantı Rehberi | Multi-Agent Connection Guide

Bu belge **Antigravity, Claude Code, Claude Desktop, ChatGPT (Web/Mobil Custom GPT), Codex/Cursor ve Hermes** ajanlarının tek merkez `CoreMemory` yazılım beynine nasıl bağlanacağını açıklar.

---

## 1. Antigravity (Gemini) — Yerel MCP
`~/.gemini/config/mcp_config.json` içinde tanımlıdır:

```json
{
  "mcpServers": {
    "corememory": {
      "command": "python",
      "args": ["-m", "corememory", "mcp"],
      "env": {
        "PYTHONPATH": "C:/KODLAMA-KÜTÜPHANE/COREMEMORY/src",
        "COREMEMORY_DB": "C:/KODLAMA-KÜTÜPHANE/COREMEMORY/data/corememory.db"
      }
    }
  }
}
```

## 2. Claude Code CLI & Claude Desktop — Yerel MCP
`~/.claude.json` (veya Claude Desktop `claude_desktop_config.json`) içindeki `mcpServers` alanına aynı `corememory` bloğu eklenir; yerel `.env` dosyası sayesinde `brain_sync` çağrıları otomatik olarak `https://memory.pehlivancore.com` ile eşitlenir.

Farklı bir bilgisayarda çalışırken:
1. `git clone https://github.com/Huseyinpehlivan/corememory.git`
2. `.env` dosyasına VPS üzerindeki `claude-code` yazıcı anahtarını (`COREMEMORY_HUB_TOKEN=...`) tanımla.
3. `python -m corememory remote-brief <project_id>` ile son devri çek veya MCP sunucusunu bağla.

## 3. ChatGPT (Web, Masaüstü ve Mobil Uygulama) — Custom GPT Actions
ChatGPT yerel diske erişemediği için doğrudan canlı HTTPS sunucusuna (`https://memory.pehlivancore.com`) bağlanır:

1. ChatGPT'de **My GPTs → Create a GPT → Configure → Actions → Create new action** ekranını aç.
2. **Import from URL** kutusuna şu adresi gir:
   `https://memory.pehlivancore.com/openapi.json`
3. **Authentication** bölümünde **API Key** → **Auth Type: Bearer** seç:
   - Yalnızca projeleri, kod grafını ve kararları okumasını istiyorsan `hermes-observer` (salt okunur) anahtarını gir.
   - ChatGPT ile aldığın kararları doğrudan beyne kaydetmesini (`recordProjectMemory`) istiyorsan ayrı bir yazıcı anahtarını gir.
4. Artık telefondan bile ChatGPT'ye *"CoreMemory'deki projelerimi listele ve ikas-seo'da nerede kaldığımızı göster"* diyebilirsin.

## 4. OpenAI Codex CLI / Cursor / Windsurf
- **Cursor / Windsurf (`mcp.json`):** Yukarıdaki `corememory` stdio MCP tanımını ekle.
- **Codex CLI (`~/.codex/config.toml`):**
  ```toml
  [mcp_servers.corememory]
  command = "python"
  args = ["-m", "corememory", "mcp"]
  env = { PYTHONPATH = "C:/KODLAMA-KÜTÜPHANE/COREMEMORY/src", COREMEMORY_DB = "C:/KODLAMA-KÜTÜPHANE/COREMEMORY/data/corememory.db" }
  ```

## 5. Hermes (VPS & Telegram)
- VPS üzerinde `/home/hermes/agent-work/corememory` altında doğrudan çalışır.
- Gözlem ve Telegram durum sorgularında salt okunur `hermes-observer` kimliğini, sunucu görev devirlerinde `hermes-worker` kimliğini kullanır.

## 6. Görsel Yazılım Beyni Grafı (`https://memory.pehlivancore.com/brain/`)
- `tools/brain_web.py` aracı Hub SQLite veritabanını salt okunur modda açarak sıfır harici bağımlılıklı, tek dosyalık interaktif 3 sütunlu HTML beyin haritası üretir (`corememory-brain-web.timer` ile 15 dakikada bir yenilenir).
- Sayfa Nginx HTTP Basic Auth (`auth_basic`, `Cache-Control: no-store`, `X-Robots-Tag: noindex, nofollow`) arkasında korunur.
- Parolayı komut satırı geçmişine sızdırmadan yenilemek için VPS üzerinde:
  ```bash
  cd /home/hermes/agent-work/corememory && bash tools/brain_password.sh
  ```
