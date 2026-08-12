---
class: bridge
license: MIT
origin: authored
---

# Cross-chain bridge messaging

## What it is
Bridge and cross-chain message flaws: accepting a message from an unverified sender, no
protection against repeated delivery, or trusting the default value of an uninitialized
route mapping.

## How it happens
- An `lzReceive`-style handler with no check of the source chain and trusted remote.
- No record of delivered messages, so a delivery can be replayed.
- Mapping defaults: an unset route reads back as 0 / `address(0)` and is treated as valid.

## Signs in code
- a cross-chain or LayerZero handler without a trusted-remote check;
- no nonce and no record of message delivery;
- trust in the zero value of an uninitialized route.

## How to fix
- Verify the source chain id and the trusted remote before processing.
- Make delivery idempotent by message nonce.
- Validate the route explicitly; never rely on a mapping default.

## Example
```solidity
function lzReceive(uint16 srcChain, bytes calldata src, ...) external {
    // no trustedRemote[srcChain] == src check — accepts from anyone
    _credit(abi.decode(payload, (address)), amount);
}
```
