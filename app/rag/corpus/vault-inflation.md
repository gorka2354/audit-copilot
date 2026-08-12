---
class: vault
license: MIT
origin: authored
---

# ERC-4626 vault share inflation

## What it is
The first-depositor attack on an ERC-4626 vault: the attacker mints 1 wei of shares,
donates tokens straight into the vault to inflate the share price, and later depositors
receive 0 shares because of rounding down — their deposit accrues to the attacker.

## How it happens
- An empty vault: `shares = assets * totalSupply / totalAssets` while `totalSupply = 0`.
- A direct token transfer into the vault inflates `totalAssets` without touching `totalSupply`.
- Rounding down in the share maths zeroes the victim's shares.

## Signs in code
- ERC-4626 without dead shares or a seeded initial deposit;
- share accounting sensitive to a direct donation into the vault;
- no virtual offset shares (OpenZeppelin ERC4626 decimals offset).

## How to fix
- Virtual shares and assets (decimals offset) — the OpenZeppelin ERC4626 default.
- Mint dead shares on the first deposit (seed the vault).
- Do not treat `balanceOf(vault)` as `totalAssets`.

## Example
```solidity
// first depositor: totalSupply=0 → a 1 wei share, then a donation inflates its price
uint256 shares = totalSupply == 0 ? assets : assets * totalSupply / totalAssets;
```
