---
class: reward
license: MIT
origin: authored
---

# Reward accounting

## What it is
Errors in staking or farming reward accounting: the checkpoint is updated in the wrong
order, the `rewardPerToken` accumulator drifts, or a reward can be claimed twice — a user
takes more than was accrued, at everyone else's expense.

## How it happens
- The stake changes before the accrued reward is checkpointed (checkpoint drift).
- The `rewardPerTokenStored` accumulator is not updated on every entry point.
- `rewards[user]` is never zeroed after payout, allowing a double claim.

## Signs in code
- reward accounting without an `updateReward` modifier on every entry point;
- the checkpoint updated after the balance changes rather than before;
- a claim that does not reset what was accrued.

## How to fix
- An `updateReward(account)` modifier on stake/withdraw/claim — before the stake changes.
- A single `rewardPerToken` accumulator, updated on every entry point.
- Zero the accrued amount at the moment of payout.

## Example
```solidity
function stake(uint256 amt) external { // updateReward missing BEFORE the stake changes
    balances[msg.sender] += amt;        // checkpoint drift → wrong reward
    totalStaked += amt;
}
```
