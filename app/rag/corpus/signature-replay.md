---
class: signature
license: MIT
origin: authored
---

# Signature replay

## What it is
A signature meant as a one-time authorization is accepted again — in another transaction,
another contract, or another chain — because the signed data does not include a nonce, a
deadline, the contract address, or the chain id.

## How it happens
- No nonce, so one signature can be presented repeatedly.
- No EIP-712 domain separator, so the signature is valid in a different contract or network.
- `ecrecover` used without checking for the zero address and without handling malleability.

## Signs in code
- `ecrecover`/signature verification with no nonce and no expiry;
- a missing EIP-712 domain separator;
- no chain id in the signed payload; ERC-1271 contract signers not considered.

## How to fix
- EIP-712 with a domain separator (chain id + verifying contract) and a per-user nonce.
- A deadline inside the signed data.
- Check `signer != address(0)`; support ERC-1271 for smart-contract wallets.

## Example
```solidity
// no nonce, no domain separator — replayable on another chain or contract
address signer = ecrecover(keccak256(abi.encodePacked(to, amount)), v, r, s);
require(signer == owner);
```
