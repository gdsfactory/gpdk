# PEX rules (gfpex)

`gpdk/pex/rules.py` holds the default [gfpex](https://github.com/doplaydo/gf-pex) parasitic-extraction techfile
for gpdk: drawn layers, LVS computed layers, the process stack and the resistance / capacitance tables.
GDS pairs and heights come from `gpdk.layer_map.LAYER` and `gpdk.layer_stack.LAYER_STACK`, so the rules follow the PDK.

```python
from gpdk.pex.rules import DEFAULT_PEX_RULES_CONFIG  # a gfschema.Technology
```

gfpex and gfschema are dependencies of gpdk, installed from PyPI with it.

## Provenance tags

Every number in `rules.py` carries one of these tags:

| Tag | Meaning |
|-----|---------|
| `FOUNDRY` | stated by a foundry document (none: gpdk is generic) |
| `DERIVED` | computed from PDK values (parallel plate C = 8.854·k/t, Rs = ρ/t, ...) |
| `ASSUMED` | borrowed from the closest open PDK (gf-pex `gfpexconfg/gf180mcuD.py`) or literature |
| `PALACE-FIT` | fitted with gf-pex `benchmarks/palace_benchmark.py` |

Palace-fit values are pending (`TODO(palace)` in `rules.py`); fringe, sidewall and side-overlap values are
gf180mcuD template values or analytic estimates until then.

## Tests

```bash
uv run pytest tests/test_pex_gpdk.py -v
```

CI runs them with the rest of the test suite.
