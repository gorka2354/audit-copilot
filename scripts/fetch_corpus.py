"""Собрать вендоренную часть корпуса знаний из внешних источников — воспроизводимо.

Единственный источник на сегодня — **SWC Registry** (MIT). Что НЕ взято и почему:

- `crytic/building-secure-contracts` (Trail of Bits) — **AGPL-3.0**. Копилефт несовместим
  с вендорингом в MIT-репозиторий, поэтому материал не берётся ни строкой. Ссылку в
  README дать можно, текст — нет.
- `ComposableSecurity/SCSVS` — файла лицензии в репозитории нет. Отсутствие лицензии
  означает «все права защищены», а не «делай что хочешь».
- rekt.news и разборы аудиторских контор — авторские статьи, не для перераспространения.

Честная оговорка про сам SWC: реестр не обновлялся с 2020 года и сам об этом
предупреждает. Он остаётся полезной канонической таксономией базовых слабостей Solidity,
но выдавать его за современное состояние знаний нельзя — это записано и в SOURCE.md.

    uv run python scripts/fetch_corpus.py --dry-run
    uv run python scripts/fetch_corpus.py
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx

from app.rag.frontmatter import render

_CORPUS_DIR = Path(__file__).resolve().parents[1] / "app" / "rag" / "corpus"
_SWC_DIR = _CORPUS_DIR / "swc"
_RAW = "https://raw.githubusercontent.com/SmartContractSecurity/SWC-registry/master/entries/docs"
_DOC_URL = "https://swcregistry.io/docs"
_IDS = [f"SWC-{n}" for n in range(100, 137)]

# Курируемое соответствие SWC → классы этого проекта. Проставлено вручную по смыслу
# записи, а не классификатором: класс вендоренного документа известен точно, и угадывать
# его значило бы вносить шум туда, где его можно не вносить.
#
# `general` здесь честный ответ, а не заглушка: наши девять классов заточены под
# DeFi-специфику, а SWC во многом описывает общие дефекты Solidity (устаревший компилятор,
# плавающая прагма, неиспользуемые переменные), которым в этой таксономии места нет.
_CLASS: dict[str, str] = {
    "SWC-100": "access",  # Function Default Visibility
    "SWC-101": "precision",  # Integer Overflow and Underflow
    "SWC-105": "access",  # Unprotected Ether Withdrawal
    "SWC-106": "access",  # Unprotected SELFDESTRUCT
    "SWC-107": "reentrancy",  # Reentrancy
    "SWC-108": "access",  # State Variable Default Visibility
    "SWC-112": "access",  # Delegatecall to Untrusted Callee
    "SWC-114": "oracle",  # Transaction Order Dependence (front-running)
    "SWC-115": "access",  # Authorization through tx.origin
    "SWC-116": "oracle",  # Block values as a proxy for time
    "SWC-117": "signature",  # Signature Malleability
    "SWC-118": "access",  # Incorrect Constructor Name
    "SWC-120": "oracle",  # Weak Sources of Randomness
    "SWC-121": "signature",  # Missing Protection against Signature Replay
    "SWC-122": "signature",  # Lack of Proper Signature Verification
    "SWC-124": "access",  # Write to Arbitrary Storage Location
    "SWC-129": "precision",  # Typographical Error
    "SWC-132": "supply",  # Unexpected Ether balance
    "SWC-133": "signature",  # Hash Collisions With Multiple Variable Length Arguments
}

_KEEP_SECTIONS = ("Description", "Remediation")


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60]


def _sections(body: str) -> dict[str, str]:
    """Разложить тело записи на секции `## Название` → текст."""
    out: dict[str, str] = {}
    current: str | None = None
    buf: list[str] = []
    for line in body.splitlines():
        if line.startswith("## "):
            if current is not None:
                out[current] = "\n".join(buf).strip()
            current, buf = line[3:].strip(), []
        elif current is not None:
            buf.append(line)
    if current is not None:
        out[current] = "\n".join(buf).strip()
    return out


def convert(swc_id: str, raw: str) -> tuple[str, str] | None:
    """SWC-запись → (имя файла, содержимое с front-matter). `None`, если разобрать нечем."""
    # Реестр предваряет каждую запись баннером «больше не поддерживается». Он одинаков во
    # всех 37 файлах: не срежь его — и каждый документ начинался бы с одного и того же
    # абзаца, стягивая все их векторы друг к другу.
    marker = raw.find("# Title")
    if marker == -1:
        return None
    body = raw[marker + len("# Title") :]
    lines = [ln for ln in body.splitlines() if ln.strip()]
    if not lines:
        return None
    title = lines[0].strip()

    sections = _sections(body)
    kept = [(name, sections[name]) for name in _KEEP_SECTIONS if sections.get(name)]
    if not kept:
        return None

    # Секции `Samples` (полные листинги контрактов) и `References` (голые ссылки)
    # отброшены: первые раздувают документ кодом без объяснения, вторые не несут текста,
    # по которому можно искать.
    text = f"# {title}\n\n" + "\n\n".join(f"## {name}\n{content}" for name, content in kept)
    meta = {
        "class": _CLASS.get(swc_id, "general"),
        "source_id": swc_id,
        "source_url": f"{_DOC_URL}/{swc_id}",
        "license": "MIT",
        "retrieved": datetime.now(UTC).date().isoformat(),
    }
    return f"{swc_id.lower()}-{_slug(title)}.md", render(meta, text)


def _source_note(count: int) -> str:
    return f"""# Провенанс вендоренного корпуса

## SWC Registry — {count} документов

- Источник: https://github.com/SmartContractSecurity/SWC-registry (`entries/docs`)
- Лицензия: **MIT** (`Copyright (c) 2018-present Smart Contract Weakness Classification Registry`)
- Забрано: {datetime.now(UTC).date().isoformat()}
- Воспроизвести: `uv run python scripts/fetch_corpus.py`

Из каждой записи взяты секции `Description` и `Remediation`. Отброшены: баннер
«больше не поддерживается» (одинаков во всех записях и стянул бы их векторы друг к
другу), `Samples` (полные листинги контрактов) и `References` (голые ссылки).
Класс уязвимости проставлен вручную по смыслу записи — таблица `_CLASS` в скрипте;
`general` там, где запись описывает общий дефект Solidity, которому в нашей
DeFi-таксономии места нет.

### Оговорка о свежести

Реестр SWC **не обновлялся с 2020 года** и сам предупреждает об этом в шапке каждой
записи. Это по-прежнему полезная каноническая таксономия базовых слабостей Solidity,
но не современное состояние знаний. Классы после 2020 (ERC-4626 share inflation,
кросс-чейн мосты, манипуляция оракулом через flash loan) в нём отсутствуют — их
закрывают собственные документы корпуса в `app/rag/corpus/*.md`.

## Что сознательно НЕ взято

- **`crytic/building-secure-contracts`** (Trail of Bits) — лицензия **AGPL-3.0**.
  Копилефт несовместим с вендорингом в MIT-репозиторий: взять оттуда нельзя ни строки.
- **`ComposableSecurity/SCSVS`** — файла лицензии в репозитории нет. Отсутствие лицензии
  означает «все права защищены», а не «бери свободно».
- **rekt.news, публичные отчёты аудиторских контор** — авторские статьи, не
  предназначенные для перераспространения.

Ссылаться на эти материалы можно и нужно; копировать их текст в MIT-репозиторий — нет.
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Сборка вендоренного корпуса знаний")
    parser.add_argument("--dry-run", action="store_true", help="ничего не писать на диск")
    args = parser.parse_args()

    written: list[str] = []
    skipped: list[str] = []
    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        for swc_id in _IDS:
            response = client.get(f"{_RAW}/{swc_id}.md")
            if response.status_code != 200:
                skipped.append(f"{swc_id} (HTTP {response.status_code})")
                continue
            converted = convert(swc_id, response.text)
            if converted is None:
                skipped.append(f"{swc_id} (не разобрана структура)")
                continue
            name, content = converted
            written.append(name)
            if not args.dry_run:
                _SWC_DIR.mkdir(parents=True, exist_ok=True)
                (_SWC_DIR / name).write_text(content, encoding="utf-8")

    if not args.dry_run and written:
        (_SWC_DIR / "SOURCE.md").write_text(_source_note(len(written)), encoding="utf-8")

    print(f"{'[dry-run] ' if args.dry_run else ''}документов: {len(written)}")
    for name in written:
        print(f"  {name}")
    if skipped:
        print(f"пропущено: {len(skipped)}", file=sys.stderr)
        for item in skipped:
            print(f"  {item}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
