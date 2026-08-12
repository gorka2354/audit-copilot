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
from app.eval.retrieval_harness import VARIANTS, VariantScores, evaluate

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
    pick = {
        (s, v): next(x for x in results[s] if x.variant == v)
        for s in SCHEMES
        for v in VARIANTS
    }
    dense_n, hybrid_n = pick[("none", "dense")], pick[("none", "hybrid")]
    dense_t = pick[("task", "dense")]
    lines += [
        "",
        "## Что показали числа",
        "",
        f"**Гибрид окупается.** hybrid nDCG@5 {hybrid_n.overall.ndcg:.3f} против "
        f"{dense_n.overall.ndcg:.3f} у чистого dense, recall@5 = "
        f"{hybrid_n.overall.recall:.3f}. Ровно то, ради чего RRF и существует: две ветви "
        "ошибаются по-разному, и слияние по рангам вытягивает то, что каждая по отдельности "
        "теряет.",
        "",
        "**Это стало правдой не само по себе.** На предыдущем замере гибрид ПРОИГРЫВАЛ dense, "
        "и объяснение казалось убедительным: «корпус мал, recall насыщен, слабый sparse только "
        "портит верхушку». Объяснение было неверным. Настоящей причиной был язык: корпус "
        "состоял из русской прозы, а запросы — и gold-set, и реальные (`REENTRANCY (external "
        "call then state write)` из детекторов) — английские. Полнотекстовый поиск на таком "
        "рассогласовании не работает почти по определению, а dense держался на "
        "кросс-язычности модели. После перевода собственных документов корпуса на английский "
        f"sparse поднялся с 0.133 до {pick[('none', 'sparse')].overall.ndcg:.3f}, и гибрид "
        "обогнал dense.",
        "",
        f"**Task-префиксы: эффект в пределах шума.** dense {dense_n.overall.ndcg:.3f} → "
        f"{dense_t.overall.ndcg:.3f}, на человеческом наборе {dense_n.human.ndcg:.3f} → "
        f"{dense_t.human.ndcg:.3f} (без изменений). Утверждать улучшение нельзя, отменять "
        "механизм по этим числам — тоже: разрешения прибора не хватает, и это честнее "
        "написать, чем округлить в удобную сторону.",
        "",
        f"**Класс-фильтр отнимает** ({pick[('none', 'hybrid+class')].overall.ndcg:.3f} против "
        f"{hybrid_n.overall.ndcg:.3f} у гибрида без него). Он сужает выдачу до класса + general, "
        "и вместе с шумом отсекает релевантные документы соседних классов — а при recall@5 "
        "около единицы сужать попросту нечего.",
        "",
        "**Оговорка о полноте разметки.** Метки gold-set проставлены на собственные документы "
        "корпуса и не отмечают релевантные записи SWC. Абсолютные числа из-за этого смещены "
        "вниз, а сравнивать их с прошлыми замерами на другом корпусе нельзя вовсе. Сравнение "
        "конфигураций между собой на одном и том же наборе остаётся корректным — именно оно "
        "здесь и делается.",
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
