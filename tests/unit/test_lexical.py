"""Юнит-тесты лексической нормализации запроса (чистые функции, без БД)."""

from __future__ import annotations

from app.domain.lexical import or_tsquery, overlap_score, tokenize


def test_tokenize_lowercases_and_drops_punctuation() -> None:
    assert tokenize("Reentrancy: the CALL happens first!") == [
        "reentrancy",
        "the",
        "call",
        "happens",
        "first",
    ]


def test_tokenize_keeps_cyrillic() -> None:
    # Корпус двуязычный: русская проза + латинские термины. Выкинуть кириллицу здесь
    # значило бы обрубить половину индексируемого текста.
    assert tokenize("внешний call до записи") == ["внешний", "call", "до", "записи"]


def test_tokenize_drops_single_chars() -> None:
    assert tokenize("a b ok 1 42") == ["ok", "42"]


def test_or_tsquery_joins_with_or_not_and() -> None:
    # Это и есть починка: plainto_tsquery склеивал через `&` и требовал ВСЕ лексемы.
    assert or_tsquery("flash loan skews reserves") == "flash | loan | skews | reserves"


def test_or_tsquery_dedupes_preserving_order() -> None:
    assert or_tsquery("price price oracle price") == "price | oracle"


def test_or_tsquery_empty_when_nothing_meaningful() -> None:
    # Ключевой контракт: вызывающий обязан вернуть [] и НЕ идти в БД —
    # to_tsquery(cfg, '') бросает syntax error, и внутри SQL это не отловить.
    assert or_tsquery("") is None
    assert or_tsquery("   ") is None
    assert or_tsquery("!!! ??? ...") is None
    assert or_tsquery("a b c") is None  # всё короче двух символов


def test_or_tsquery_strips_tsquery_metacharacters() -> None:
    """Недоверенный вход не должен попадать в парсер to_tsquery как синтаксис.

    Текст приезжает из тела POST /audit через Finding.note (auditor.py::_finding_query),
    поэтому апостроф, двоеточие, скобки и операторы tsquery — это не гипотеза.
    """
    built = or_tsquery("owner's <-> balance & (call | drop) !x :: 'quoted'")
    assert built is not None
    # В результате остаются только слова и разделитель ' | ' — операторов нет.
    assert set(built.split(" | ")) == {"owner", "balance", "call", "drop", "quoted"}
    for meta in ("&", "!", "(", ")", "'", ":", "<->"):
        assert meta not in built


def test_overlap_score_is_fraction_of_query_tokens_present() -> None:
    tokens = tokenize("reentrancy external call")
    assert overlap_score(tokens, "reentrancy happens on an external call") == 1.0
    assert overlap_score(tokens, "reentrancy only") == 1 / 3
    assert overlap_score(tokens, "nothing relevant here") == 0.0


def test_overlap_score_empty_query_is_zero() -> None:
    assert overlap_score([], "any text") == 0.0
