# property-based-testing

Offline selection adapted from https://github.com/trailofbits/skills/tree/c8b882174a4a67ef0ff56ea9eb1f02fd62e764e5/plugins/property-based-testing/skills/property-based-testing/references/interpreting-failures.md by Trail of Bits. CC BY-SA 4.0 (see bundled LICENSE). Examples and links abridged for protocol-neutral, offline use.

## Ground the property before you trust the failure

Shrunk input in hand, check what the code actually promises. In descending order of
authority:

| Source | What it settles |
|---|---|
| External spec (RFC, format definition) | The real contract, when one exists |
| Type annotations | Return type, nullability, domain |
| Docstrings | Explicit guarantees and preconditions |
| Existing tests | The contract maintainers believe they have |
| Function name | Weak, but `sort` really does imply ordering |

The name is the weakest signal and the one most likely to mislead you — plenty of
functions called `normalize` do something narrower than the word suggests.
