---
class: access
source_id: SWC-100
source_url: https://swcregistry.io/docs/SWC-100
license: MIT
retrieved: 2026-08-12
---

# Function Default Visibility

## Description
Functions that do not have a function visibility type specified are `public` by default. This can lead to a vulnerability if a developer forgot to set the visibility and a malicious user is able to make unauthorized or unintended state changes.

## Remediation
Functions can be specified as being `external`, `public`, `internal` or `private`. It is recommended to make a conscious decision on which visibility type is appropriate for a function. This can dramatically reduce the attack surface of a contract system.