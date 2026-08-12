---
class: general
source_id: SWC-130
source_url: https://swcregistry.io/docs/SWC-130
license: MIT
retrieved: 2026-08-12
---

# Right-To-Left-Override control character (U+202E)

## Description
Malicious actors can use the Right-To-Left-Override unicode character to force RTL text rendering and confuse users as to the real intent of a contract.

## Remediation
There are very few legitimate uses of the U+202E character. It should not appear in the source code of a smart contract.