---
class: access
license: MIT
origin: authored
---

# Access control

## What it is
A missing or incorrect permission check: a privileged function (transferring ownership,
withdrawing funds, upgrading, pausing) can be called by anyone because there is no
`onlyOwner`, no role, and no other authorization check.

## How it happens
- The modifier was forgotten on a setter (`setOwner`, `setFeeTo`, `initialize`).
- `public`/`external` used where `internal` was meant on a sensitive function.
- Owner left uninitialized after deployment, so `initialize` can be front-run.

## Signs in code
- a privileged setter without `onlyOwner`/`onlyRole`;
- an ungated `initialize` with no protection against a second call;
- no authorization guard on a function that changes critical state.

## How to fix
- `onlyOwner` or `AccessControl` roles (OpenZeppelin) on every privileged path.
- An `initializer` modifier against repeated initialization.
- Least privilege, and two-step ownership transfer.

## Example
```solidity
address public owner;
function setOwner(address o) external { // no onlyOwner — anyone seizes ownership
    owner = o;
}
```
