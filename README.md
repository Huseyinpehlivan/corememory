# CoreMemory — Hibrit Yazılım Beyni | Hybrid Software Brain

![CoreMemory Architecture](assets/corememory-architecture.svg)

**CoreMemory**, çoklu yapay zekâ kodlama ajanları (**Claude Code, OpenAI Codex, Antigravity, Cursor, Hermes ve ChatGPT**) arasında sıfır token maliyetli yapısal kod grafı (`Graphify` yaklaşımı), zamansal oturum ve karar hafızası (`claude-mem` yaklaşımı) ile commit bazlı **Güvenlik ve Kod Tarama Hafızasını** tek bir öz-barındırılan (self-hosted) çekirdekte birleştiren MIT lisanslı hibrit yazılım beynidir.

> **Canlı Durum ve Ortak Devir Kaydı:** Tüm ajanlar için tek resmi ilerleme ve devir kaydı yalnızca [COREMEMORY.md](COREMEMORY.md), bağlantı rehberi [docs/BAGLANTI.md](docs/BAGLANTI.md) ve çalışma kuralları [AGENTS.md](AGENTS.md) içinde tutulur.

---

## TR · Mimari Sütunlar ve Özellikler

1. **Sıfır Token Maliyetli Yapısal Kod Grafı (`Tree-sitter` + Hafif Yedek Ayrıştırıcı):** Dosyaları, fonksiyon/sınıf imzalarını, tam satır aralıklarını (`dosya:L_baş-L_son`), API uç noktalarını ve SQL tablolarını hiçbir LLM çağrısı yapmadan milisaniyeler içinde indeksler; etki analizi (`blast radius`) sunar.
2. **Firma ve Bulut Bağımsız Zamansal Hafıza:** İş devirlerini (`handoff`), mimari kararları (`decision`) ve hata çözümlerini (`error`) `commit` ve `supersedes_id` geçerlilik zinciriyle yerel SQLite ve kendi VPS Hub sunucunuzda tutar.
3. **Güvenlik ve Kod Tarama Hafızası:** Güvenlik tarama bulgularını ve koruma kurallarını (`SECURITY_GUARD`) doğrudan kod sembollerine bağlar; yalnızca değişen fonksiyonları tekrar taratan **Delta Güvenlik Taraması** ve çıkış kapısında gizli veri arındırıcı (`scrubber.py` — `K01` sınırı) içerir.
4. **Sıfır Harici Bağımlılıklı VPS Hub & Çoklu Ajan Köprüsü (`~12,8 MB` RAM):** Standart Python kütüphanesiyle çalışan HTTPS/HTTP Hub (`127.0.0.1:3015`), ajan bazlı okuma/yazma Bearer RBAC yetkisi, GitHub HMAC `push` webhook desteği ve ChatGPT Custom GPT Actions için hazır `/openapi.json` (`OpenAPI 3.1.0`) sunar.
5. **Etkileşimli Web Beyin Haritası (`/brain/`) & Çevrimiçi Felaket Kurtarma:** Sıfır CDN bağımlılıklı tek dosya HTML5 Canvas graf üreticisi (`tools/brain_web.py`), HTTP Basic Auth parola aracı (`tools/brain_password.sh`) ve geçici izole portta kendini doğrulayan sıcak SQLite yedekleme aracı (`tools/backup_restore.py`) içerir.
6. **Doğrulanmış Token Tasarrufu (`tiktoken` A/B Ölçümü):** Oturum devri, hata/güvenlik dilimi bulma ve bağımlılık etki analizi görevlerinde `$0` ücretli özetleme API maliyeti ve `%100` doğrulukla **`%91,7 – %96,8` net token tasarrufu** sağlar (`tools/token_benchmark.py`).

---

## EN · Overview & Key Capabilities

**CoreMemory** is a vendor-independent, self-hosted **Hybrid Software Brain** (MIT License) that eliminates cold-start token waste and cross-agent context amnesia across **Claude Code, Codex, Antigravity, Cursor, Hermes, and ChatGPT**:

- **Pillar 1 — Deterministic Code Skeleton Graph:** Incremental `Tree-sitter` (plus zero-dependency fallback) parsing for Python, JavaScript, TypeScript/TSX, PHP, Go, Rust, SQL, and Markdown with exact `file:Lstart-Lend` pointers and blast-radius traversal.
- **Pillar 2 — Bi-Temporal Agent Handoff & Decision Memory:** Commit-verified handoffs, stale-tree detection (`is_stale`), concurrent `work_leases`, and non-destructive decision superseding.
- **Pillar 3 — Security & Audit Memory:** Symbol-bound security guardrails, hash-based incremental delta re-scans, and strict secret/exploit scrubbing (`K01` boundary) before outbound sync.
- **Ultra-Light Self-Hosted VPS Hub (`~12.8 MB` RAM, Zero External Deps):** Pure stdlib Hub server with per-agent read/write Bearer RBAC, GitHub HMAC push webhooks, OpenAPI 3.1.0 (`/openapi.json`) for ChatGPT Actions, static `/brain/` Canvas graph site generator, and online SQLite hot-backup + isolated restore verification (`Docker Compose`, `systemd`, and `Nginx` templates included in [`deploy/`](deploy)).
- **Measured Token Savings (`91.7%–96.8%`):** Reproducible `tiktoken` A/B benchmark ([`tools/token_benchmark.py`](tools/token_benchmark.py)) cutting 3-task repository context from `126,506` tokens down to `6,542` tokens (`94.83%` overall net reduction) with `$0.00` paid LLM summarization cost.

---

## Kurulum ve Hızlı Kullanım | Installation & Quickstart

```bash
# 1. Klonla ve yapı/test doğrulamasını çalıştır | Clone & run verification suite
git clone https://github.com/Huseyinpehlivan/corememory.git
cd corememory
python tools/kontrol.py
PYTHONPATH=src python -m pytest -q

# 2. (İsteğe bağlı) Tam AST için MCP + Tree-sitter paketlerini kur | Optional local extras
pip install -e ".[local,dev]"

# 3. Bir projeyi 0-token ile indeksle | Index a project skeleton
PYTHONPATH=src python -m corememory index my-app /path/to/my-app

# 4. Oturum başı devir özeti ve sembol etki analizi | Session brief & blast radius
PYTHONPATH=src python -m corememory brief my-app --branch main
PYTHONPATH=src python -m corememory graph my-app target_function

# 5. Yerel MCP Sunucusunu başlat | Start stdio MCP server
PYTHONPATH=src python -m corememory mcp
```

### Kendi VPS Sunucunuzda Çalıştırma | Self-Hosting the VPS Hub

```bash
# Sıfır harici Python paketiyle kendi kendine test ve Hub başlatma (~13 MB RAM)
cp .env.example .env   # Yazıcı ve salt-okunur ajan Bearer anahtarlarını tanımlayın
PYTHONPATH=src python -m corememory selftest
PYTHONPATH=src python -m corememory --db data/corememory.db hub --host 127.0.0.1 --port 3015

# Geliştirme bilgisayarını VPS Hub ile eşleştir ve senkronize et | Pair & sync
python tools/pair_vps.py --url https://memory.example.com
PYTHONPATH=src python -m corememory sync-push

# Statik /brain/ görsel graf üretimi, sıcak yedek tatbikatı ve A/B token ölçümü
python tools/brain_web.py --db data/corememory.db --out data/brain/index.html
python tools/backup_restore.py drill --db data/corememory.db --backup-dir data/backups
PYTHONPATH=src python tools/token_benchmark.py --db data/corememory.db
```

Hazır `Docker Compose`, `systemd` servis/timer birimleri ve `Nginx` ters vekil şablonları için [`deploy/`](deploy) klasörüne; **Claude Code, Codex, Antigravity, Cursor, Hermes ve ChatGPT Actions** bağlantı ayarları için [`docs/BAGLANTI.md`](docs/BAGLANTI.md) rehberine bakın.

---

## İki Kullanım Modeli: Açık Kaynak Kurulum veya Yönetilen VPS Alanı | Open-Source Self-Host or Managed VPS Space

CoreMemory hem tamamen özgür açık kaynak kurulum hem de sunucu yönetimiyle uğraşmak istemeyenler için hazır izole VPS alanı modeliyle çalışır:

### 1. Kendi Sisteminizde Ücretsiz Kullanın (MIT Self-Hosted)
- Depodaki tüm çekirdek motor, MCP sunucusu, VPS Hub, görsel `/brain/` haritası ve yedekleme araçları **MIT Lisansı** altında tamamen açıktır.
- Klonlayıp kendi bilgisayarınızda çevrimdışı (SQLite) veya kendi VPS sunucunuzda hiçbir kısıtlama olmadan ücretsiz çalıştırabilirsiniz.

### 2. Bizden Hazır İzole VPS Alanı Alın (Managed Hub Space — Pehlivan Core)
- VPS kurulumu, SSL/Nginx yapılandırması, güvenlik sıkılaştırması ve günlük yedeklemeyle uğraşmak istemiyorsanız bizimle iletişime geçerek **Pehlivan Core** altyapısı üzerinde kendinize veya ekibinize özel **fiziksel olarak ayrı veritabanına (`<alan>.db`) sahip izole CoreMemory VPS alanı** talep edebilirsiniz:
  - Fiziksel dosya düzeyinde izole SQLite yazılım beyni (ham kaynak kodunuz sunucuya çıkmaz, yalnızca kod gövdesiz iskelet graf ve sterilize devir/karar hafızası eşitlenir),
  - Yazıcı (`Claude Code`, `Codex`, `Antigravity`, `Cursor`) ve salt okunur (`ChatGPT Actions /openapi.json`) ayrı Bearer erişim anahtarları,
  - Tek komutla yerel ajan bağlantısı:
    ```bash
    git clone https://github.com/Huseyinpehlivan/corememory.git
    cd corememory
    python tools/connect_agents.py --url https://memory.pehlivancore.com --auto-wire
    ```
- **İletişim / Managed Space Inquiries:** [pehlivancore.com](https://pehlivancore.com) · [huseyinpehlivan.com](https://huseyinpehlivan.com) · `huseyin@huseyinpehlivan.com`

> **EN — Managed Isolated VPS Space:** Prefer zero server maintenance? Anyone can self-host CoreMemory for free under the MIT License, or contact **Pehlivan Core** ([pehlivancore.com](https://pehlivancore.com) · `huseyin@huseyinpehlivan.com`) to get a physically isolated tenant database space + writer/observer tokens on our managed VPS Hub and connect all local coding agents with a single command (`python tools/connect_agents.py --auto-wire`).

---

## Lisans ve Geliştirici | License & Author

- **Yazar / Author:** Hüseyin Pehlivan — **Pehlivan Core**
- **Web:** [pehlivancore.com](https://pehlivancore.com) · [huseyinpehlivan.com](https://huseyinpehlivan.com)
- **GitHub:** [github.com/Huseyinpehlivan](https://github.com/Huseyinpehlivan)
- **Lisans / License:** [MIT License](LICENSE)
