---
class: supply
license: MIT
origin: authored
---

# Token supply integrity

## What it is
A broken issuance invariant: an unlimited or insufficiently protected `mint`, a mismatch
between `totalSupply` and the actual balances, double counting on burn. The result is
supply inflation and a devalued token.

## How it happens
- `mint` without an access restriction or a cap (unprotected mint).
- A balance updated without updating `totalSupply`, or the other way round.
- Fee-on-transfer or rebasing tokens breaking naive accounting of the amount received.

## Signs in code
- mint/burn with no access guard and no supply invariant;
- a balance changing without `totalSupply` following it;
- inflation through repeated or unbounded issuance.

## How to fix
- Gate `mint` behind a role and fix a maximum supply.
- Keep `totalSupply` and the sum of balances consistent within one operation.
- Measure the amount actually received (balance delta) for fee-on-transfer tokens.

## Example
```solidity
function mint(address to, uint256 amt) external { // no access control — arbitrary issuance
    balanceOf[to] += amt;
    totalSupply += amt;
}
```
