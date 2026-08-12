---
class: access
source_id: SWC-106
source_url: https://swcregistry.io/docs/SWC-106
license: MIT
retrieved: 2026-08-12
---

# Unprotected SELFDESTRUCT Instruction

## Description
Due to missing or insufficient access controls, malicious parties can self-destruct the contract.

## Remediation
Consider removing the self-destruct functionality unless it is absolutely required. If there is a valid use-case, it is recommended to implement a multisig scheme so that multiple parties must approve the self-destruct action.