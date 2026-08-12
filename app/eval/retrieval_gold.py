"""Независимый gold-set для оценки retrieval: запрос → релевантные документы корпуса.

Релевантность проставлена ПО СМЫСЛУ (какой паттерн реально отвечает на запрос), а не
выведена из `metadata.class` — иначе метрика мерила бы самосогласованность классификатора,
а не качество поиска.

## Два набора с РАЗНЫМ происхождением разметки

`GOLD_HUMAN` (10 пар) — размечено человеком, автором проекта.

`GOLD_ASSISTED` (20 пар) — написано и размечено ИИ-ассистентом, читавшим корпус. Это
слабее человеческой разметки по одной конкретной причине: автор запроса и автор метки —
один и тот же читатель того же текста, поэтому запрос невольно наследует лексику
документа. Такая пара проверяет, что поиск не развалился, но плохо проверяет, что он
понимает перефразировку.

Разделение сохранено НЕ для украшения: гейт считает метрики отдельно по обоим наборам
(`app/eval/retrieval_harness.py`). Если числа на `GOLD_ASSISTED` заметно выше, чем на
`GOLD_HUMAN`, это и есть подпись лексического наследования — сигнал, что расширенный
набор оптимистичен, а не что поиск стал лучше.

## Зачем расширение

На 10 запросах шаг одной пары — 0.1 при рабочем диапазоне метрики примерно 0.53-1.0
(recall@5 случайного ранжировщика ≈ 0.53 при таком корпусе). То есть эффект меньше
10 процентных пунктов неотличим от перестановки одного запроса, а дельта task-префиксов
заведомо меньше. Расширение gold-set — единственный способ поднять разрешение прибора,
который НЕ трогает индекс: корпус, чанкер и эмбеддинги остаются прежними, поэтому
конфаунда «эффект объёма против эффекта префиксов» здесь не возникает по построению.

Корпус по-прежнему мал (9 документов, ~10 чанков), поэтому recall@k насыщается: почти
всё вытягивается в top-k. Абсолютные числа остаются демонстративными; ценность в
относительных дельтах между конфигурациями на одном и том же наборе.
"""

from __future__ import annotations

GoldSet = tuple[tuple[str, frozenset[str]], ...]

# (запрос своими словами, множество релевантных источников корпуса)
GOLD_HUMAN: GoldSet = (
    (
        "the contract sends ether to the caller before it writes the new balance",
        frozenset({"corpus/reentrancy.md"}),
    ),
    (
        "any address can invoke the ownership setter and seize control of the contract",
        frozenset({"corpus/access-control.md"}),
    ),
    (
        "a flash loan skews the pool reserves that feed the lending price",
        frozenset({"corpus/price-oracle.md"}),
    ),
    (
        "dividing before multiplying rounds the user payout down to zero",
        frozenset({"corpus/precision-loss.md"}),
    ),
    (
        "the same signed message is accepted twice because nothing tracks a nonce",
        frozenset({"corpus/signature-replay.md"}),
    ),
    (
        "the first depositor mints one wei of shares then donates tokens to steal deposits",
        frozenset({"corpus/vault-inflation.md"}),
    ),
    (
        "tokens can be issued without limit because issuance has no owner restriction",
        frozenset({"corpus/supply-integrity.md", "corpus/access-control.md"}),
    ),
    (
        "staking rewards are collected twice because the accrual snapshot is stale",
        frozenset({"corpus/reward-accounting.md"}),
    ),
    (
        "a message handler trusts an unverified remote sender from another chain",
        frozenset({"corpus/bridge-messaging.md"}),
    ),
    (
        "narrowing a large integer into a smaller type silently truncates the value",
        frozenset({"corpus/precision-loss.md"}),
    ),
)

# Написано и размечено ИИ-ассистентом — см. оговорку о лексическом наследовании выше.
GOLD_ASSISTED: GoldSet = (
    (
        "an initialize function can be called a second time by anyone after deployment",
        frozenset({"corpus/access-control.md"}),
    ),
    (
        "the emergency pause switch is external and carries no role check",
        frozenset({"corpus/access-control.md"}),
    ),
    (
        "the cross chain handler credits tokens without verifying the trusted remote",
        frozenset({"corpus/bridge-messaging.md"}),
    ),
    (
        "an unset route reads back as the zero address and is treated as valid",
        frozenset({"corpus/bridge-messaging.md"}),
    ),
    (
        "the same inbound message can be delivered twice because deliveries are not recorded",
        frozenset({"corpus/bridge-messaging.md"}),
    ),
    (
        "integer division makes the share come out as zero for small deposits",
        frozenset({"corpus/precision-loss.md"}),
    ),
    (
        "converting a wide unsigned value into a narrow one without a bounds check",
        frozenset({"corpus/precision-loss.md"}),
    ),
    (
        "the oracle answer is consumed without checking how long ago it was updated",
        frozenset({"corpus/price-oracle.md"}),
    ),
    (
        "collateral value comes from the spot reserves of one automated market maker",
        frozenset({"corpus/price-oracle.md"}),
    ),
    (
        "the stored balance is reduced only after the outgoing transfer has completed",
        frozenset({"corpus/reentrancy.md"}),
    ),
    (
        "a read only helper observes half updated state during an external call",
        frozenset({"corpus/reentrancy.md"}),
    ),
    (
        "the staked amount changes before the accrual checkpoint is refreshed",
        frozenset({"corpus/reward-accounting.md"}),
    ),
    (
        "the payout does not reset what was accrued so it can be taken again",
        frozenset({"corpus/reward-accounting.md"}),
    ),
    (
        "the signed payload leaves out the chain identifier so it works on another network",
        frozenset({"corpus/signature-replay.md"}),
    ),
    (
        "the recovered signer is never compared against the zero address",
        frozenset({"corpus/signature-replay.md"}),
    ),
    (
        "issuance is callable by anyone so an arbitrary amount can be created",
        frozenset({"corpus/supply-integrity.md", "corpus/access-control.md"}),
    ),
    (
        "a token that takes a cut on transfer breaks the recorded amount",
        frozenset({"corpus/supply-integrity.md"}),
    ),
    (
        "sending assets straight to the pool raises the price of a share for later entrants",
        frozenset({"corpus/vault-inflation.md"}),
    ),
    (
        "no dead shares are seeded when the pool is still empty",
        frozenset({"corpus/vault-inflation.md"}),
    ),
    (
        "rounding down in the share formula lets the attacker keep the remainder",
        frozenset({"corpus/vault-inflation.md", "corpus/precision-loss.md"}),
    ),
)

# Совместимость: прежний импорт `GOLD` продолжает работать и означает полный набор.
GOLD: GoldSet = GOLD_HUMAN + GOLD_ASSISTED
