---
class: precision
source_id: SWC-129
source_url: https://swcregistry.io/docs/SWC-129
license: MIT
retrieved: 2026-08-12
---

# Typographical Error

## Description
A typographical error can occur for example when the intent of a defined operation is to sum a number to a variable (+=) but it has accidentally been defined in a wrong way (=+), introducing a typo which happens to be a valid operator. Instead of calculating the sum it initializes the variable again.

The unary + operator is deprecated in new solidity compiler versions.

## Remediation
The weakness can be avoided by performing pre-condition checks on any math operation or using a vetted library for arithmetic calculations such as SafeMath developed by OpenZeppelin.