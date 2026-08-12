"""Ablation качества retrieval: все конфигурации × обе схемы префиксов, вхолодную.

Считает метрики на записанных эмбеддингах — без Ollama, без БД, без ключей — и печатает
таблицу, по которой видно, что даёт КАЖДЫЙ слой архитектуры. Отрицательная строка здесь
такой же результат, как положительная: слой, который ничего не даёт, честнее показать,
чем оставить в README как заявление.

    uv run python scripts/eval_retrieval.py                          # таблица в stdout
    uv run python scripts/eval_retrieval.py --out assets/eval/reports/ablation.md
    uv run python scripts/eval_retrieval.py --write-baseline         # обновить гейт-базлайн
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.adapters.embedder.replay_embed import ReplayEmbedder
from app.eval.retrieval_harness import VariantScores, evaluate

SCHEMES = ("none", "task")

_ROOT = Path(__file__).resolve().parents[1]
BASELINE_PATH = _ROOT / "assets" / "eval" / "baseline-retrieval.json"


def run_all() -> dict[str, list[VariantScores]]:
    """Прогнать обе схемы префиксов по всем конфигурациям."""
    out: dict[str, list[VariantScores]] = {}
    for scheme in SCHEMES:
        embedder = ReplayEmbedder(ReplayEmbedder.fixture_path(scheme), expect_scheme=scheme)
        out[scheme] = evaluate(embedder)
    return out


def render_markdown(results: dict[str, list[VariantScores]]) -> str:
    lines = [
        "# Ablation retrieval",
        "",
        "Считается вхолодную на записанных эмбеддингах: "
        "`uv run python scripts/eval_retrieval.py`.",
        "",
        "`human` — 10 пар, размеченных человеком; `assisted` — 20 пар, написанных "
        "ИИ-ассистентом (см. `app/eval/retrieval_gold.py`). Наборы разделены намеренно: "
        "их числа расходятся, и среднее по объединению скрывало бы это.",
        "",
        "| схема | конфигурация | nDCG@5 | MRR | recall@5 | nDCG human | nDCG assisted |",
        "|---|---|---|---|---|---|---|",
    ]
    for scheme in SCHEMES:
        for v in results[scheme]:
            lines.append(
                f"| {scheme} | {v.variant} | {v.overall.ndcg:.3f} | {v.overall.mrr:.3f} | "
                f"{v.overall.recall:.3f} | {v.human.ndcg:.3f} | {v.assisted.ndcg:.3f} |"
            )
    dense = {s: next(v for v in results[s] if v.variant == "dense") for s in SCHEMES}
    lines += [
        "",
        "## Что показали числа",
        "",
        f"**Task-префиксы: эффекта не видно.** dense nDCG@5 {dense['none'].overall.ndcg:.3f} → "
        f"{dense['task'].overall.ndcg:.3f} по объединению. Но разбивка объясняет знак: на "
        f"человеческом наборе {dense['none'].human.ndcg:.3f} → {dense['task'].human.ndcg:.3f} "
        "(без изменений, набор упёрся в потолок), вся разница приходится на assisted-запросы "
        f"({dense['none'].assisted.ndcg:.3f} → {dense['task'].assisted.ndcg:.3f}), где автор "
        "запроса и автор метки — один читатель. На таком корпусе прибор эффект не разрешает; "
        "утверждать улучшение от префиксов было бы нечестно, отменять их по этим числам — тоже.",
        "",
        "**Гибрид проигрывает чистому dense.** На корпусе из ~10 чанков recall@5 насыщен "
        f"({dense['task'].overall.recall:.3f}), поэтому слабая sparse-ветвь только переставляет "
        "верхушку выдачи вниз. Это не повод выкидывать гибрид: RRF окупается на индексе, где "
        "top-k не вытягивает почти всё. Но пока корпус такой, число честнее показать.",
        "",
        "**Класс-фильтр тоже отнимает.** Он сужает выдачу до класса + general, а при "
        "насыщенном recall сужать нечего — отсекаются в том числе релевантные чанки соседних "
        "классов.",
        "",
        "Общий вывод один и тот же: главный ограничитель — размер корпуса, а не выбор слоя. "
        "Пока индекс меньше двух top-k, архитектурные решения по этим числам не принимаются.",
        "",
    ]
    return "\n".join(lines)


def baseline_payload(results: dict[str, list[VariantScores]]) -> dict[str, object]:
    """Базлайн гейта: только то, что гейт реально проверяет."""
    return {
        "note": (
            "Базлайн офлайн-гейта retrieval. Гейтится dense-ветвь: её математика (косинус) "
            "совпадает с продом, в отличие от sparse, который офлайн считается другой "
            "функцией ранжирования. Обновлять осознанно: uv run python "
            "scripts/eval_retrieval.py --write-baseline"
        ),
        "schemes": {
            scheme: {
                v.variant: {
                    "overall": v.overall.as_dict(),
                    "human": v.human.as_dict(),
                    "assisted": v.assisted.as_dict(),
                }
                for v in results[scheme]
                if v.variant in ("dense", "hybrid")
            }
            for scheme in SCHEMES
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Ablation retrieval (офлайн)")
    parser.add_argument("--out", type=Path, default=None, help="куда записать markdown-таблицу")
    parser.add_argument(
        "--write-baseline", action="store_true", help="обновить базлайн офлайн-гейта"
    )
    args = parser.parse_args()

    results = run_all()
    markdown = render_markdown(results)
    print(markdown)

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(markdown, encoding="utf-8")
        print(f"\nтаблица сохранена: {args.out}")
    if args.write_baseline:
        BASELINE_PATH.parent.mkdir(parents=True, exist_ok=True)
        BASELINE_PATH.write_text(
            json.dumps(baseline_payload(results), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(f"базлайн обновлён: {BASELINE_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
