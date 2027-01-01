# CoreMemory — Hibrit Yazılım Beyni | Hybrid Software Brain

![CoreMemory Architecture](assets/corememory-architecture.svg)

**CoreMemory**, çoklu yapay zekâ kodlama ajanları (**Claude Code, Codex, Antigravity, Hermes**) arasında sıfır token maliyetli yapısal kod grafı (`Graphify` yaklaşımı), zamansal oturum ve karar hafızası (`claude-mem` yaklaşımı) ile commit bazlı **Güvenlik ve Kod Tarama Hafızasını** tek bir öz-barındırılan (self-hosted) çekirdekte birleştiren hibrit bir yazılım beynidir.

> **Canlı Durum ve Ortak Devir Kaydı:** Tüm ajanlar için tek resmi ilerleme ve devir kaydı yalnızca [COREMEMORY.md](COREMEMORY.md) ve kurallar [AGENTS.md](AGENTS.md) içinde tutulur.

---

## TR · Mimari Sütunlar ve Özellikler

1. **Sıfır Token Maliyetli Yapısal Kod Grafı (`Tree-sitter`):** Dosyaları, fonksiyon/sınıf imzalarını, tam satır aralıklarını (`dosya:L_baş-L_son`), API uç noktalarını ve SQL tablolarını hiçbir LLM çağrısı yapmadan milisaniyeler içinde indeksler; etki analizi (`blast radius`) sunar.
2. **Firma ve Bulut Bağımsız Zamansal Hafıza:** İş devirlerini (`handoff`), mimari kararları (`decision`) ve hata çözümlerini (`error`) `commit` ve `supersedes_id` geçerlilik zinciriyle kendi yerel SQLite (ve ikinci aşamada kendi VPS PostgreSQL) veritabanınızda tutar.
3. **Güvenlik ve Kod Tarama Hafızası:** Güvenlik tarama bulgularını ve koruma kurallarını (`SECURITY_GUARD`) doğrudan kod sembollerine bağlar; yalnızca değişen fonksiyonları tekrar taratan **Delta Güvenlik Taraması** ve çıkış kapısında gizli veri arındırıcı (`scrubber.py`) içerir.
4. **Küresel ve Eşzamanlı Geliştirme Kalkanı (`Work Lease`):** Birden fazla cihaz veya ajan aynı anda çalışırken dal/dosya bazlı aktif çalışma bildirimleriyle çakışmaları önler.
5. **Çevrimdışı Etkileşimli Beyin Haritası:** Sıfır harici CDN bağımlılığıyla tek dosyada çalışan HTML5 Canvas graf görselleştiricisi üretir.

---

## EN · Overview

**CoreMemory** is a vendor-independent, self-hosted **Hybrid Software Brain** designed to cut cold-start token waste and eliminate context amnesia across coding agents:

- **Pillar 1 — Deterministic Code Skeleton Graph:** Incremental `Tree-sitter` parsing for Python, JavaScript, TypeScript/TSX, SQL, and Markdown with exact line-slice pointers and blast-radius traversal.
- **Pillar 2 — Bi-Temporal Agent Handoff & Decision Memory:** Commit-verified handoffs, stale-tree detection, and non-destructive decision superseding.
- **Pillar 3 — Security & Audit Memory:** Symbol-bound security guardrails, incremental hash-based delta re-scans, and strict secret/path scrubbing (`K01` boundary) before queueing hybrid VPS sync payloads.

---

## Hızlı Kullanım | Quickstart (Local CLI & MCP)

```bash
# Belge ve paket bütünlük kontrolü | Validate repository structure
python tools/kontrol.py

# Çevrimdışı doğrulama testleri | Run offline pytest suite
PYTHONPATH=src pytest

# Bir projeyi 0-token Tree-sitter ile indeksle | Index a project skeleton
PYTHONPATH=src python -m corememory index my-app ./src

# Oturum başı kısa devir ve güvenlik özeti | Compact session brief
PYTHONPATH=src python -m corememory brief my-app --branch main

# Sembol etki alanı ve satır aralığı | Blast radius & exact line slice
PYTHONPATH=src python -m corememory graph my-app parse_query

# Delta güvenlik tarama hedefleri | Incremental security audit targets
PYTHONPATH=src python -m corememory security-delta my-app

# Etkileşimli HTML5 Beyin Haritası | Offline HTML5 Brain Map
PYTHONPATH=src python -m corememory visualize my-app --out data/brain-map.html

# MCP Sunucusunu başlat (Claude Code / Codex / Antigravity / Hermes)
PYTHONPATH=src python -m corememory mcp
```

---

## Lisans ve Geliştirici | License & Author

- **Yazar / Author:** Hüseyin Pehlivan — **Pehlivan Core**
- **Web:** [pehlivancore.com](https://pehlivancore.com) · [huseyinpehlivan.com](https://huseyinpehlivan.com)
- **GitHub:** [github.com/Huseyinpehlivan](https://github.com/Huseyinpehlivan)
- **Lisans / License:** [MIT License](LICENSE)
