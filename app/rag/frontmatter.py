"""Разбор front-matter документов корпуса: провенанс отдельно, текст отдельно.

Документ корпуса может начинаться с блока метаданных между `---`:

    ---
    class: reentrancy
    source_id: SWC-107
    source_url: https://swcregistry.io/docs/SWC-107
    license: MIT
    ---

Зачем это нужно, помимо аккуратности:

1. **Провенанс.** Корпус смешивает наши собственные заметки и вендоренный сторонний
   материал. Лицензия и ссылка на источник обязаны ехать вместе с документом, а не
   лежать в отдельном файле, который разъедется с содержимым.
2. **Класс объявляется, а не угадывается.** До этого класс чанка ставил классификатор
   по тексту. Для вендоренных документов класс известен точно, и угадывать его — значит
   вносить шум в класс-фильтр там, где его можно не вносить.
3. **Метаданные не должны попадать в эмбеддинг.** Не срежь мы этот блок — строки
   `license: MIT` и `source_url: ...` оказались бы в тексте первого чанка каждого
   документа и в его векторе. Тридцать семь документов с одинаковой шапкой сдвинули бы
   их все друг к другу.

Формат намеренно узкий (`ключ: значение`, без вложенности и списков): своего парсера
хватает, а тянуть в зависимости pyyaml ради шапки из пяти строк — плохая сделка.
"""

from __future__ import annotations

from dataclasses import dataclass

_FENCE = "---"


@dataclass(frozen=True, slots=True)
class Document:
    """Документ корпуса: метаданные и текст без служебной шапки."""

    text: str
    """Содержимое БЕЗ front-matter — именно оно режется на чанки и эмбеддится."""

    meta: dict[str, str]
    """Метаданные шапки; пусто, если её не было."""

    @property
    def vuln_class(self) -> str | None:
        """Объявленный класс уязвимости, если документ его указал."""
        return self.meta.get("class")


def parse(raw: str) -> Document:
    """Отделить front-matter от текста. Документ без шапки возвращается как есть."""
    lines = raw.lstrip("﻿").splitlines()
    if not lines or lines[0].strip() != _FENCE:
        return Document(text=raw, meta={})

    meta: dict[str, str] = {}
    for i, line in enumerate(lines[1:], start=1):
        if line.strip() == _FENCE:
            # Всё после закрывающего маркера — тело документа.
            return Document(text="\n".join(lines[i + 1 :]).lstrip("\n"), meta=meta)
        key, sep, value = line.partition(":")
        if sep and key.strip():
            meta[key.strip()] = value.strip()
    # Незакрытая шапка — это опечатка в документе, а не метаданные. Считаем весь файл
    # текстом: молча съесть половину документа было бы хуже, чем не разобрать шапку.
    return Document(text=raw, meta={})


def render(meta: dict[str, str], text: str) -> str:
    """Собрать документ с front-matter — обратная операция к `parse`."""
    if not meta:
        return text
    head = "\n".join(f"{k}: {v}" for k, v in meta.items())
    return f"{_FENCE}\n{head}\n{_FENCE}\n\n{text.lstrip()}"
