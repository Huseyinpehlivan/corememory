# CoreMemory · Hermes Operasyon, Pilot Takibi ve Otomatik Askıya Alma Rehberi

[**Türkçe**](#tr) · [**English**](#en) · [Bağlantı Rehberi](BAGLANTI.md) · [COREMEMORY.md](../COREMEMORY.md)

<a id="tr"></a>

## Türkçe

Bu rehber, **Hermes Agent** (`45.143.11.19` / `/home/hermes/agent-work/corememory`) için gönüllü pilot doğrulama, ödeme sonrası aktivasyon, metrik takibi ve süresi dolan hesapların cron / systemd ile otomatik askıya alınması kurallarını tanımlar.

### 1. Gönüllü Pilot / Müşteri Kapsam ve Açık Anahtar Doğrulama

1. Yeni pilot veya müşteri talebinde önce **kapsamı** (plan: `pilot`, `starter`, `professional`, `business`, proje/düğüm kotası ve süre `--days`) Hüseyin ile netleştir.
2. [BAGLANTI.md](BAGLANTI.md) akışına göre her iki alıcıdan (`writer` ve `reader`) yalnızca `public.pem` dosyasını ve **ayrı güvenilir bir kanaldan** SHA-256 parmak izini doğrula. Özel anahtar (`private.pem`) ve parola asla sunucuya veya sohbete alınmaz.
3. Doğrulama tamamlanınca tek komutta şifreli teslim ile izole alanı aç:

```bash
cd /home/hermes/agent-work/corememory
python3 tools/tenant_admin.py --data-dir data create <alan-adi> \
  --name "<Müşteri/Ekip>" \
  --contact "<doğrulanmış-iletişim>" \
  --plan starter \
  --billing-status pilot \
  --days 14 \
  --max-projects 5 \
  --max-nodes 25000 \
  --delivery ../delivery/<alan-adi> \
  ../keys/<alan-adi>-writer.pem <WRITER_SHA256> \
  ../keys/<alan-adi>-reader.pem <READER_SHA256>
```

4. Yalnızca eşleşen `.writer.sealed` ve `.reader.sealed` dosyasını ilgili alıcıya ilet. Açık metin token basan `--delivery` olmadan `create` veya `rotate` komutlarını kayıt tutulan sohbetlerde kullanma.

### 2. Ödeme Sonrası Aktivasyon, Süre Uzatma ve Cron ile Otomatik Askıya Alma

1. **Ödeme doğrulaması:** Ödeme onaylanmadan ücretli uzatma yapma. Ödeme bağımsız kanaldan doğrulandığında hesabı uzat (askıya alınmışsa otomatik yeniden açılır):

```bash
python3 tools/tenant_admin.py --data-dir data renew <alan-adi> --days 30 --billing-status paid --plan starter
```

2. **Anında canlı etki:** `registry.json` dosyası değiştiğinde çalışan Hub sunucusu (`127.0.0.1:3015`) yeniden başlatmaya gerek kalmadan `mtime` ile değişikliği algılar; askıya alınan alan bir sonraki istekte `403 tenant_suspended` alır.
3. **Otomatik askıya alma (systemd timer — önerilen):**

```bash
sudo cp deploy/systemd/corememory-tenant-expiry.service /etc/systemd/system/
sudo cp deploy/systemd/corememory-tenant-expiry.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now corememory-tenant-expiry.timer
systemctl status corememory-tenant-expiry.timer
```

4. **Alternatif klasik cron (`crontab -e`, her saat başı):**

```cron
0 * * * * cd /home/hermes/agent-work/corememory && PYTHONPATH=src /usr/bin/python3 tools/tenant_admin.py --data-dir data check-expiry --apply --warn-hours 72 >> data/backups/tenant-expiry.log 2>&1
```

5. **El ile önizleme / kontrol:**

```bash
python3 tools/tenant_admin.py --data-dir data check-expiry --warn-hours 72
```

- `suspended_now`: Süresi dolduğu için askıya alınan (veya `--apply` ile alınacak) hesaplar.
- `expiring_soon`: Önümüzdeki 72 saat içinde süresi dolacak aktif hesaplar (Hüseyin'e hatırlat).

### 3. Pilot Metriklerinin Takibi ve Raporlanması

Hermes, pilottaki hesapların ilk başarılı devre kadar geçen süresini, tekrar kullanımını ve aktivitesini şu komutla okur:

```bash
python3 tools/tenant_admin.py --data-dir data pilot-metrics
```

- `time_to_first_handoff_seconds`: Alan açılışından ilk `HANDOFF` kaydına kadar geçen süre (sn).
- `handoff_count` ve `total_events`: Tekrar kullanım göstergesi.
- `expires_at`, `billing_status`, `status`: Ödeme ve süre takibi.
- Destek süresi ve ödeme isteği notlarını kişisel veri veya ham konuşma eklemeden kısa özet olarak Hüseyin'e raporla.

### 4. Üçlü Bellek Eşitlemesi (GitHub ↔ VPS Hub ↔ Tüm Ajanlar)

Antigravity, Claude Code, Codex, ChatGPT ve Hermes arasında geçiş yapıldığında hiçbir bilginin eksik kalmaması için iki yönlü otomatik eşitleme uygulanır:

1. **GitHub → VPS otomatik çekme (`corememory-git-sync.timer`, 5 dk):**

```bash
sudo cp deploy/systemd/corememory-git-sync.service /etc/systemd/system/
sudo cp deploy/systemd/corememory-git-sync.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now corememory-git-sync.timer
```

Bu zamanlayıcı `tools/vps_git_sync.py` ile yalnızca çalışma ağacı temizken `git merge --ff-only origin/main` yapar; yerel değişiklik varsa güvenle atlar.

2. **Hermes → CoreMemory Hub kaydı:** Hermes VPS'te kalıcı bir işlem yaptığında (timer kurulumu, skill güncellemesi, kiracı açma/yenileme/askıya alma), sır/token içermeyen kısa bir `handoff` olayını `https://memory.pehlivancore.com/api/v1/record/<project_id>` üzerine yazar (`agent_id` token kimliğinden, ör. `hermes-worker` olarak otomatik atanır); böylece Antigravity, Claude Code, Codex ve ChatGPT bir sonraki oturumda `brain_brief` / `GET /api/v1/brief/<project_id>?branch=main` içinde Hermes'in son işlemini doğrudan görür.

---

<a id="en"></a>

## English

Operational runbook for **Hermes Agent** covering:
1. **Pilot/customer scope & public key verification:** Verify scope and each recipient's `public.pem` SHA-256 fingerprint over an independent channel before running `tenant_admin.py create ... --days 14 --billing-status pilot --delivery ...`.
2. **Post-payment activation & automated cron suspension:** After confirming payment independently, run `tenant_admin.py renew <tenant_id> --days 30 --billing-status paid`. Enable `deploy/systemd/corememory-tenant-expiry.timer` (hourly `check-expiry --apply --warn-hours 72`) or the equivalent `crontab` entry so expired accounts are suspended automatically (`403 tenant_suspended` via Hub `mtime` hot-reload).
3. **Pilot metrics tracking:** Run `tenant_admin.py --data-dir data pilot-metrics` to inspect `time_to_first_handoff_seconds`, `handoff_count`, and `total_events`, and report `expiring_soon` / suspended accounts to Hüseyin.
