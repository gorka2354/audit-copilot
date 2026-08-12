"""Юнит-тесты front-matter корпуса: метаданные отдельно, текст отдельно."""

from __future__ import annotations

from app.rag import frontmatter
from app.rag.classify import KeywordClassifier
from app.rag.ingest import chunks_for, collect_vendored_corpus


def test_parses_meta_and_strips_it_from_text() -> None:
    doc = frontmatter.parse("---\nclass: reentrancy\nlicense: MIT\n---\n\n# Title\n\nbody")
    assert doc.meta == {"class": "reentrancy", "license": "MIT"}
    assert doc.vuln_class == "reentrancy"
    assert doc.text == "# Title\n\nbody"
    assert "license" not in doc.text  # шапка не должна попасть в эмбеддинг


def test_document_without_frontmatter_passes_through() -> None:
    raw = "# Title\n\nbody"
    doc = frontmatter.parse(raw)
    assert doc.text == raw
    assert doc.meta == {}
    assert doc.vuln_class is None


def test_unclosed_frontmatter_is_treated_as_text() -> None:
    """Незакрытая шапка — опечатка. Съесть полдокумента молча было бы хуже."""
    raw = "---\nclass: x\n\n# Title\n\nbody"
    doc = frontmatter.parse(raw)
    assert doc.text == raw
    assert doc.meta == {}


def test_render_is_inverse_of_parse() -> None:
    meta = {"class": "oracle", "license": "MIT"}
    text = "# T\n\nbody"
    assert frontmatter.parse(frontmatter.render(meta, text)) == frontmatter.Document(text, meta)


def test_render_without_meta_returns_text_unchanged() -> None:
    assert frontmatter.render({}, "# T\n\nbody") == "# T\n\nbody"


def test_declared_class_wins_over_classifier() -> None:
    """Для вендоренного документа класс известен точно — угадывать его незачем."""
    raw = "---\nclass: bridge\n---\n\nreentrancy external call before the state write"
    chunks = chunks_for("corpus/x.md", raw, KeywordClassifier())
    # Текст кричит «reentrancy», но документ объявил себя bridge — объявление сильнее.
    assert {c.metadata["class"] for c in chunks} == {"bridge"}


def test_classifier_used_when_class_not_declared() -> None:
    raw = "reentrancy external call before the state write, no nonReentrant guard"
    chunks = chunks_for("corpus/x.md", raw, KeywordClassifier())
    assert {c.metadata["class"] for c in chunks} == {"reentrancy"}


def test_every_vendored_document_declares_provenance() -> None:
    """Корпус смешивает своё и стороннее — лицензия обязана ехать с документом."""
    missing: list[str] = []
    for source, raw in collect_vendored_corpus():
        meta = frontmatter.parse(raw).meta
        if not meta.get("license") or not meta.get("class"):
            missing.append(source)
    assert not missing, f"документы без class/license: {missing}"


def test_source_notes_are_not_indexed() -> None:
    """SOURCE.md — документация о происхождении, а не знание."""
    assert not [s for s, _ in collect_vendored_corpus() if s.endswith("SOURCE.md")]
