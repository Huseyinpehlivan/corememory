from pathlib import Path
root = Path(__file__).resolve().parents[1]
files = ['README.md','COREMEMORY.md','AGENTS.md','CLAUDE.md','GEMINI.md','ANTIGRAVITY.md','HERMES.md','.agents/rules/corememory.md','docs/PLAN.md','docs/DENEME.md']
errors = []
for name in files:
    path = root / name
    if not path.is_file() or not path.read_text(encoding="utf-8-sig").strip():
        errors.append(name)
if 'COREMEMORY.md' not in errors:
    body = (root / 'COREMEMORY.md').read_text(encoding='utf-8-sig')
    for key in ['Güncel devir özeti','Açık iş','Eşitleme','Oturum geçmişi','K01']:
        if key not in body:
            errors.append(key)
if errors:
    raise SystemExit('Eksik dosya veya bölüm: ' + ', '.join(errors))
print('Belge kontrolü geçti. İçerik güncelliği ve uygulama davranışı ayrıca doğrulanmalı.')
