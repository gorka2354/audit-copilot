---
class: reentrancy
license: MIT
origin: authored
---

# Reentrancy

## What it is
Reentrancy happens when a contract makes an external call before it updates its own
state. The callee can re-enter the original function and observe stale state — for
example, withdrawing a balance several times before it is ever decremented.

## How it happens
A violation of checks-effects-interactions (CEI): funds move first, the state write
comes second. The classic shape is a `withdraw` that sends ether through
`msg.sender.call{value: ...}` and only afterwards zeroes the balance. Read-only
reentrancy hits view functions that read state which is consistent only half-way
through the transaction.

## Signs in code
- an external call (`call`, `transfer`, `send`, low-level `call{value:}`) before a
  storage write;
- no `nonReentrant` modifier;
- funds transferred before `balances[...]` is updated.

## How to fix
- Follow CEI: effects (state writes) first, interactions (external calls) after.
- Add a reentrancy guard (`nonReentrant`, OpenZeppelin `ReentrancyGuard`).
- Prefer pull-over-push for withdrawals.

## Example
```solidity
function withdraw(uint256 amount) external {
    require(balances[msg.sender] >= amount);
    (bool ok, ) = msg.sender.call{value: amount}(""); // external call BEFORE the write
    require(ok);
    balances[msg.sender] -= amount;                   // state updated LATER — reentrancy
}
```
