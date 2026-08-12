---
class: precision
license: MIT
origin: authored
---

# Precision loss

## What it is
Solidity integer arithmetic rounds down. The wrong order of operations (divide before
multiply), an unsafe downcast, or lost decimals produce a systematic error: zero shares,
understated payouts, accounting drift.

## How it happens
- Dividing before multiplying: `(a / b) * c` loses the remainder that `a * c / b` keeps.
- Downcasting `uint256 → uint128/uint64` without a range check.
- Rounding in favour of the protocol or the user without deciding the direction explicitly.

## Signs in code
- divide-before-multiply in a share or reward computation;
- an unsafe downcast (`uintN(x)`) with no bound check;
- rounding or decimal maths that ignores the remainder.

## How to fix
- Multiply before dividing; choose the rounding direction deliberately.
- Use `SafeCast` (OpenZeppelin) for narrowing conversions.
- Scale fractional arithmetic (WAD/RAY).

## Example
```solidity
uint256 reward = (amount / totalSupply) * pool; // divide before multiply → rounds to 0
uint128 packed = uint128(bigValue);             // unsafe downcast, silent truncation
```
