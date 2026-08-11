# audit-copilot

![CI](https://github.com/gorka2354/audit-copilot/actions/workflows/ci.yml/badge.svg)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.12-blue.svg)

**AI-копилот аудита смарт-контрактов.** Автономный слой поверх статического движка
детекторов: прогоняет контракт через детекторы, обогащает каждый сигнал контекстом
из базы знаний по безопасности (RAG) и синтезирует обоснованный отчёт с цитатами —
с **измеримым качеством** вместо «доверься модели».

## Идея

Классический статический анализ отвечает на вопрос «**где** может быть риск», но не
«**настоящий** ли это баг, **насколько** серьёзный и **почему**». Последний шаг обычно
делает человек-аудитор. `audit-copilot` автоматизирует именно его: агент оркеструет
детекторы и базу знаний, а каждое утверждение обязано опираться на источник — иначе
находка отбрасывается (контроль галлюцинаций).

Ключевой инвариант: **находки = детекторы 1:1**. LLM не выдумывает уязвимости и не
теряет их — он только оценивает severity, объясняет риск, предлагает фикс и цитирует
источник. Поэтому провенанс каждого пункта отчёта прослеживается до детектора.

## Архитектура

Гексагональная: домен ничего не знает об инфраструктуре, всё внешнее спрятано за портами
(`typing.Protocol`) и взаимозаменяемо.

```
app/
├── domain/        модели и порты (чистый Python, без зависимостей)
├── adapters/
│   ├── analyzer/     статический движок за портом StaticAnalyzer (security-lab)
│   ├── llm/          LLM-провайдеры за единым портом (Ollama + Anthropic) + роутер с бюджетом
│   ├── vectorstore/  pgvector И Qdrant за портом VectorStore (переключаются конфигом)
│   └── embedder/     эмбеддинги за портом Embedder
├── rag/           чанкинг → эмбеддинги → гибридный поиск (dense + полнотекст, RRF) → class-фильтр → реранк
├── agent/         агент-аудитор: recon → RAG(class) → LLM-синтез, провенанс цитат
├── eval/          измеримое качество: recall детекторов, faithfulness, cross-model judge, стоимость
├── api/           FastAPI (/audit, /search, /health)
└── observability/ учёт токенов и стоимости (BudgetTracker)
```

Статический движок — **отдельный проект** за портом:
[`security-lab`](https://github.com/gorka2354/security-lab) (MIT) — white-hat лаборатория с
эвристическими детекторами, Slither-обвязкой и Foundry-PoC. Адаптер `SecurityLabAnalyzer`
импортирует его детекторы по пути из `SECURITY_LAB_PATH` для live-аудита нового контракта. Но репо
**запускается вхолодную без него**: eval и RAG работают на vendored-ассетах — публичный корпус
DeFiVulnLabs + записанный вывод движка через `ReplayAnalyzer`, база знаний в `app/rag/corpus/`.

## Быстрый старт

Вхолодную, без приватного движка и без ключей — воспроизводимый eval на публичном корпусе:

```bash
uv sync                              # окружение (Python 3.12)
make eval                            # detector-recall на vendored DeFiVulnLabs (offline, бесплатно)
```

Live-аудит нового контракта (нужен движок за портом + LLM-ключ):

```bash
cp .env.example .env                 # SECURITY_LAB_PATH (или свой анализатор) + ANTHROPIC_API_KEY
docker compose up -d postgres         # pgvector
make audit SOL=examples/VulnerableVault.sol   # отчёт с severity, обоснованием, фиксом, цитатами
```

Аудит `VulnerableVault.sol` даёт отчёт с цитатами на реальные источники базы знаний
(~$0.07 на контракт через Claude).

### API

```bash
make serve                           # uvicorn на :8000 (нужен .env + postgres)
curl localhost:8000/health
curl -X POST localhost:8000/audit -H 'content-type: application/json' \
  -d '{"code": "contract V { function setOwner(address o) public { owner = o; } }"}'
```

| Метод | Роут | Назначение |
|---|---|---|
| `GET` | `/health` | живость процесса + конфигурация LLM (без сетевых вызовов) |
| `POST` | `/audit` | аудит контракта: recon → RAG(class) → LLM-обогащение → отчёт с цитатами |
| `POST` | `/search` | гибридный поиск по базе знаний (class-фильтр + опц. LLM-реранк) |
| `GET` | `/docs` | Swagger UI / OpenAPI-схема |

`/audit` и `/search` открыты локально; задай `API_KEY` в `.env` — и оба потребуют
заголовок `X-API-Key` (защита от чужих трат LLM на публичном деплое). Доменные ошибки
маппятся в HTTP: исчерпан бюджет → `429`, сбой провайдера → `502`.

### Весь стек в Docker

```bash
make up      # postgres + api на :8000 одной командой (Ollama/Anthropic — внешние)
make down    # остановить
```

## Измеримое качество (eval)

Отличие от «ещё одной RAG-обёртки»: система **измеряет собственное качество** честно —
на публичном корпусе, вхолодную (`ReplayAnalyzer`), с доверительными интервалами.

```bash
make eval                    # detector-recall + FP-rate (offline, вхолодную, бесплатно)
make eval SAMPLE=5 EVAL_ARGS=--judge   # + агент на подвыборке + cross-model judge
```

Метрики не просто печатаются — они **гейтят сборку**: регресс recall или рост FP-rate ниже
базлайна валит CI. Проверяется это вхолодную, без движка, LLM и сети — вот эти два файла:
[`.github/workflows/ci.yml`](.github/workflows/ci.yml) (шаг «Eval gate») и
[`tests/unit/test_recall_gate.py`](tests/unit/test_recall_gate.py).

На публичном DeFiVulnLabs (53 MIT-репро, класс в имени файла), Wilson 95% CI:

**Recall — три честных знаменателя**, а не самый льстивый:
- `covered` **71%** [54, 83] (24/34) — по классам, что движок умеет ловить;
- `+blind-spots` **62%** [46, 75] (24/39) — включая классы, которые он не детектит вовсе;
- `весь корпус` **45%** [33, 59] (24/53) — по всем репро; для пользователя честнее нижние.

Это recall обёрнутого движка на публичном корпусе — не train=test автора детекторов.

**Precision — FP-rate на заведомо чистых контрактах**: **4/6 (67%)** [30%, 90%] чистых
контрактов получают ≥1 ложный флаг, в среднем 1.0 на контракт. Интервал здесь шире, чем у
recall, и это ровно тот случай, когда его нельзя не показать: на шести контрактах точечные
67% выглядят доказательнее, чем есть. Меру шума на минимальных репро не получить («лишний
флаг там ≠ FP»), поэтому меряем отдельным корпусом корректного кода.

**Провенанс цитат — инвариант, не метрика**: источник каждой цитаты конструктивно есть в
переданном контексте (структурная faithfulness = 1.0 by design). Это гарантия, а не
достижение — в заголовок как «100% качества» не выносим.

**Grounding — cross-model judge ~48%**: независимый судья (Ollama) проверяет, подтверждают ли
цитаты находку генератора (Anthropic) семантически. В отличие от detector-метрик выше это
**ориентировочный live-прогон** — нужны оба провайдера, он стохастичен, вхолодную не
воспроизводится и в CI не гейтится. Faithfulness (структура: источник в контексте) и grounding
(семантика: цитата подтверждает вывод) меряют **разное** и намеренно стоят рядом; ~48% —
честный таргет улучшения, а не самопохвала.

Т.к. агент 1:1 anti-hallucination, `agent recall ≡ detector recall` — фальшивую метрику
«агент улучшил recall» намеренно не строим.

## Расширяемость за портами

Всё внешнее спрятано за портами (`typing.Protocol`), поэтому расширяется **адаптером,
без правок ядра** — агент, RAG и API зависят от абстракций, а не от конкретных движков.

**Другой движок детекторов** (Slither, Mythril, свой) — один адаптер под порт `StaticAnalyzer`:

```python
from app.domain.models import Finding, SoliditySource

class SlitherAnalyzer:                       # реализует порт StaticAnalyzer
    name = "slither"

    def analyze(self, source: SoliditySource) -> list[Finding]:
        raw = run_slither(source.code)        # запустить любой движок
        return [_to_finding(r) for r in raw]  # нормализовать в доменный Finding
```

[`security-lab`](https://github.com/gorka2354/security-lab) — просто первый адаптер
(`SecurityLabAnalyzer`); подключение второго движка не трогает ни агента, ни RAG, ни API.
`ReplayAnalyzer` — тот же порт поверх записанного вывода движка: eval воспроизводится
вхолодную, даже если security-lab не склонирован на диск.

**Другой vectorstore** — так уже сделано: `pgvector` и `Qdrant` за портом `VectorStore`,
переключаются одной переменной:

```bash
docker compose --profile qdrant up -d qdrant
VECTOR_STORE=qdrant make serve            # весь стек переезжает на Qdrant
```

**Другой LLM-провайдер** — за портом `LLMProvider` (роутер с fallback и бюджетом); Ollama и
Anthropic уже там, добавить OpenAI = один адаптер.

**Другой домен** (не смарт-контракты): инфра-слои — LLM-роутер, RAG, eval-харнесс, API —
переносятся как есть; домен-специфику (классы в `classify.py`, промпты синтеза, корпус
знаний, eval-датасет) переписываешь под задачу. Ядро проекта — переносимый паттерн
«сигналы детекторов → RAG → агент с измеримым качеством», а не только аудит контрактов.

## Дорожная карта

| # | Инкремент | Статус |
|---|---|---|
| 0 | Скелет + порт StaticAnalyzer (мост к движку детекторов) | ✅ |
| 1 | LLM за единым портом: Ollama + Anthropic + учёт бюджета | ✅ |
| 2 | RAG: ingest корпуса знаний → pgvector, гибридный поиск | ✅ |
| 3 | Агент-аудитор: детекторы + RAG → отчёт с цитатами | ✅ |
| 4 | FastAPI + docker-compose | ✅ |
| 5 | Eval-харнесс: recall + faithfulness + cross-model judge + стоимость | ✅ |
| 6 | CI + второй vectorstore (Qdrant) за портом | ✅ |
| 7 | Classifier за портом: zero-shot эмбеддинг-классификатор + keyword-адаптер | ✅ |
| 8 | Воспроизводимый eval: replay-фикстуры с sha256-пиннингом, три знаменателя recall, Wilson CI, гейт в CI ([#1](https://github.com/gorka2354/audit-copilot/pull/1)) | ✅ |
| 9 | Runtime hardening: bounded executor, thread-safe бюджет, таймауты провайдеров, fan-out guard ([#2](https://github.com/gorka2354/audit-copilot/pull/2)) | ✅ |

Каждый инкремент прошёл инженерное ревью плана и независимое ревью кода перед мержем.

## Качество

Тесты (unit + живая интеграция pgvector/qdrant/LLM), `mypy --strict`, `ruff`, CI на
каждый push. Атомарные коммиты (Conventional Commits).

## Стек

Python 3.12 · FastAPI · pydantic · PostgreSQL/pgvector · Qdrant · Docker · Ollama ·
Anthropic · uv · ruff · mypy strict · pytest.
