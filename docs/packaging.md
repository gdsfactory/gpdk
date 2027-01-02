# Installation and release boundaries

The gdsfactory 10 port tests a commit newer than the published `10.0.0rc3`.
Publishing GPDK requires switching the lockfile to a compatible PyPI build of
gdsfactory and passing the layout and model checks with that build.

CI tests cell export with the core dependencies and runs the layout and model
suite with KLayout. The GDSFactory+ test jobs and hosted DRC require a
GDSFactory+ release that supports gdsfactory 10.

The root project builds `gpdk-core`; `packages/gpdk` builds the backward
compatible full aggregate. Both carry version 0.0.5, aligned exactly with
`gpdk-py-models` and optional `gpdk-va-models`. No Python implementation file is
shared between distributions. Development installs use `uv sync --locked`;
the dev dependency group includes the full local aggregate.

The selected dependency graph was audited from `uv.lock` and independently
resolved wheel installations. Core requires gdsfactory 9.51, pdk-schema 0.3
and pytz. gdsfactory's base closure does not require JAX. gplugins 2.1.5 has
no base JAX dependency but is an optional solver integration. doroutes 1.6.1
requires kfactory, kwasm, NumPy and Shapely; it is loaded only on routing
requests. playdough 0.6.6 in the development lock requires JAX and belongs only to optional routing or
the full aggregate. No dependency suppression flags or resolver overrides
are part of the supported installation.

## Python sources without JAX

`gpdk-py-models` base dependencies are NumPy, xarray and SciPy. JAX, SAX and
jaxtyping belong to its `[jax]` extra; `[active]` includes that execution stack
and Circulax. The full `gpdk` aggregate and `gpdk-core[models]` explicitly select
`gpdk-py-models[jax]`, preserving ordinary model execution and registration.

For source capture alongside layout and compiled models, install:

```sh
python -m pip install gpdk-core==0.0.5 gpdk-va-models==0.0.5 gpdk-py-models==0.0.5
python -m pip check
python -I tools/packaging/check_install.py --sources --va
```

The core PDK stays usable with an empty Python model registry when source models
are present without JAX, SAX or jaxtyping. A warning points to
`gpdk-py-models[jax]` when execution dependencies are missing. Frosdi consumers
locate sources through distribution
metadata without importing `gpdk_py_models`; see the
[model package guide](../packages/gpdk-py-models/README.md). GPDK does not depend
on Frosdi or install a JAX shim. Capture support is qualified separately against
the consuming adapter; installation alone makes no capture or simulation claim.

## Build and verify

```sh
make build
uv build packages/gpdk-py-models --out-dir dist
GPDK_VA_MODELS_PACK=/absolute/qualified-pack uv build packages/gpdk-va-models --wheel --out-dir dist
python -m venv /tmp/gpdk-light
/tmp/gpdk-light/bin/pip install --find-links dist gpdk-core==0.0.5 gpdk-va-models==0.0.5
/tmp/gpdk-light/bin/pip check
/tmp/gpdk-light/bin/python -I tools/packaging/check_install.py --va
python -m venv /tmp/gpdk-full
/tmp/gpdk-full/bin/pip install --find-links dist 'gpdk[active,verilog-a]==0.0.5'
/tmp/gpdk-full/bin/pip check
/tmp/gpdk-full/bin/python -I tools/packaging/check_install.py --full --va
/tmp/gpdk-full/bin/python -I -m unittest discover -s packages/gpdk-py-models/tests -v
```

The VA build requires an existing audited qualification receipt for exact
manifest bytes. Moving wheel ownership does not change model sources,
compiler pins, canonical `osdi-0.5`, or array-valued `port_references`.
The artifact pack's own version and hashes remain independent of distribution
version. Never edit a qualification receipt to relabel an artifact.

## Release order and gates

Build and check all companion wheels first, including each supported native
platform, then publish Python models and VA companions, core, and finally the
full aggregate. The aggregate's extras pin matching companions. A complete
release must make every exact companion dependency available before users
select the aggregate. BOSDI separately releases `bosdi-runtime` before its
matching full adapter; core has no BOSDI dependency.

Release CI checks installed wheels in isolation. Record wheel SHA-256 values,
VA manifest and artifact hashes, checked native library hash, compiler pin,
provider selection and native in-process transport for public-facade DC and
unequal-reference optical SP acceptance. Test the monolithic-to-split upgrade,
co-installation and removing either aggregate while retaining its core/runtime.
Independent simplify review and rerunning affected checks are release gates.
Building a Linux candidate does not qualify macOS, Windows or browser execution.
Package publication and merging require separate authorization.

## One-time migration from the monolithic distribution

Versions through `gpdk==0.0.3` owned the `gpdk/` implementation files.
Pip's dependency installation order installs new core before uninstalling the
old monolith, deleting files that have just changed owner. A direct
`pip install --upgrade gpdk` across this boundary is unsupported.
Before installing the split cohort, remove only the old `gpdk` distribution:

```sh
python -m pip uninstall gpdk
python -m pip install gpdk==0.0.5
python -m pip check
```

This is a one-time ownership migration. It neither removes JAX dependencies
nor creates the lightweight contract by modifying a full environment. Use a
fresh environment for a JAX-free installation. Once on the split cohort,
normal aggregate/core co-installation, upgrades and removal preserve ownership.
If a direct upgrade already damaged core, reinstall `gpdk-core==0.0.5` with
`python -m pip install --force-reinstall gpdk-core==0.0.5`, then run `pip check`.
The analogous BOSDI ownership transfer requires removing old `bosdi` before
installing `bosdi==0.1.13`; its numerical JAX bounds are unchanged.
