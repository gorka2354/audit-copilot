---
class: oracle
license: MIT
origin: authored
---

# Price oracle manipulation

## What it is
The protocol reads a price from a manipulable source — the spot price of an AMM pool or
a stale feed — and an attacker distorts it (typically with a flash-loan swap) in order to
borrow, liquidate, or withdraw more than they should.

## How it happens
- The spot price from a single pool's `getReserves()`/`slot0` is used as the source of truth.
- A Chainlink feed is read without a staleness check (`updatedAt`, `answeredInRound`).
- There is no TWAP and no sanity bound on the price.

## Signs in code
- a price feed taken from an AMM spot reserve without a TWAP;
- `latestAnswer`/`latestRoundData` consumed without checking freshness;
- no rejection of an anomalous deviation from Chainlink/Pyth.

## How to fix
- Use a TWAP, or several independent oracles and take the median.
- Check `updatedAt` against an acceptable interval (staleness guard).
- Bound how far the price may move between updates.

## Example
```solidity
// spot price of a single pool — manipulated by a flash-loan swap
uint256 price = reserve1 * 1e18 / reserve0; // no TWAP, no staleness check
```
