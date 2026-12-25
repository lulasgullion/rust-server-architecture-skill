# property-based-testing

Offline selection adapted from https://github.com/trailofbits/skills/tree/c8b882174a4a67ef0ff56ea9eb1f02fd62e764e5/plugins/property-based-testing/skills/property-based-testing/references/reviewing.md by Trail of Bits. CC BY-SA 4.0 (see bundled LICENSE). Examples and links abridged for protocol-neutral, offline use.

## Tautological

```python
@given(st.integers())
def test_useless(x):
    result = compute(x)
    assert result == result
```

Nothing about `compute` can make this fail.

**But `f(x) == f(x)` is not automatically tautological.** It is a real determinism
property whenever `f` is not obviously pure — serializers over dicts or sets, anything
touching iteration order, hashing, or time. `pickle.dumps(obj) == pickle.dumps(obj)`
genuinely fails for objects with a nondeterministic `__reduce__`. Ask whether a broken
implementation could falsify it. If yes, it is a property; if no, it is noise.

## Vacuous

```python
@given(st.integers())
def test_vacuous(x):
    assume(x > 100)
    assume(x < 50)
    assert compute(x) > 0
```

Hypothesis reports this as passing before it eventually errors on exhausted filters —
and in CI nobody reads the warning. `assume(x == 42)` is the subtler version: it runs,
it passes, and it is an example test wearing a `@given` decorator.
