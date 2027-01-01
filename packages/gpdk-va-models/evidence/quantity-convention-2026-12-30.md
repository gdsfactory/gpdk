# GPDK quantity-convention producer evidence (2026-12-30)

> Superseded in part: the 0.0.3 legacy profile and its verifier described below
> were later removed. The results are kept as recorded. Removing them changes the
> builder source, so a rebuilt pack has a new manifest hash.
>
> Descriptor schema 2 later removed the list of terminals, and the imported standard
> electrical descriptor gained nominal values, transient tolerances and its terminal
> role. Both descriptor hashes below are therefore out of date, as is the statement that
> changes are uncommitted. The compiled artifacts did not change.

This is source and local Linux producer evidence for GPDK #66. It does not
publish a release or change a downstream pin. The source checkout starts from
remote `main` commit `679fa805c7c5b8f877548ba9d1d2f7e62c09e82f` and has
uncommitted issue changes.

## Exact identities

| Item | SHA-256 or identity |
| --- | --- |
| GPDK owner | `https://github.com/gdsfactory/gpdk` |
| GPDK convention | `https://github.com/gdsfactory/gpdk/quantity-conventions/optical/1`, version `1.0.0` |
| Source VA and Python descriptor bytes | `028f13e78beec3661cd249266d8db6f0bb8a6d3c5d3755a46cbaa478fa1ce695` |
| Imported standard electrical descriptor bytes | `201b95e42688d584062f6d9614f313cf798f99566bb4e581999f5a5ff8a2f731` |
| Pinned OpenVAF-r executable | `b1d7a0ef91eeffd1feda88636fa6e30ab7fa23bcf50863341995642eec8cdeab` |
| Pinned compiler source | `https://github.com/cdaunt/OpenVAF.git` commit `00c2906f951f02785044b4b6ff5409a6f6623030`; Linux bundle SHA-256 `28bbff24abdb83c789dd0d30197f08d8bf1597dad4cf1cbf865202bc213c215a` |
| Fresh native pack manifest | `bcfa6036f4abba7cc9f363b7f636f2ccdfa9a077d938409193bbf7da5375e894` |
| Passing qualification receipt | `f77431141a67b6993a45ebbc586e4949df74713fb25775db016a0654e51e4ed5` |
| Audited candidate Linux archive | `95467e558f8bf9ad68c72b554c6dd384c129e17d7caecd3d62ac7e425950a94f` |
| Installed VA wheel | `22a37193a420514b6542788ed6049d4b9ddb1af8f76a1c57db42c80dbaee3579` |
| Installed Python wheel | `a20ea4f128a11f29d8972352d2cf2b42c32aebde620fdc4173b0b4bde8e58173` |

The compiler was selected with `prepare_compiler.py` from the checked
`compiler.json` bundle. Its `--version` output is `OpenVAF-Reloaded unknown`;
the executable hash, pin file and manifest source/compiler fields carry the
reproducible identity. The manifest records 68 VA/include source hashes and 54
artifact hashes. This evidence uses x86_64 Linux and generic CPU output only.

## Reproduction and checks

```sh
python packages/gpdk-va-models/generate_quantity_convention.py
GPDK_LEGACY_ARCHIVE=build/legacy-0.0.3/gpdk-va-models-0.2.0-x86_64-linux.tar.gz \
  uv run --locked --project tools/model-verification --with 'setuptools>=77' \
  --with 'wheel>=0.45' python -m unittest discover -s packages/gpdk-va-models/tests -v
python packages/gpdk-va-models/build.py --openvaf build/compiler/bin/openvaf-r \
  --output build/quantity-convention-pack-electrical \
  --compiler-provenance 'gpdk prepare_compiler.py pinned OpenVAF-r release'
uv run --locked --project tools/model-verification python \
  packages/gpdk-va-models/qualify.py \
  --pack build/quantity-convention-pack-electrical/manifest.json \
  --evidence build/quantity-convention-pack-electrical/qualification.json --circulax
python packages/gpdk-va-models/distribute.py \
  --manifest build/quantity-convention-pack-electrical/manifest.json \
  --qualification build/quantity-convention-pack-electrical/qualification.json \
  --release-tag gpdk-candidate-66 --output build/quantity-convention-audited-electrical
```

All 36 producer tests passed. The native builder compiled all 54 catalog models
and checked each descriptor's terminal names, resolved unknown and row natures,
units, optical continuous domain, optical base accessors and tolerances, and
ordered real reference-array slots. The descriptor also declares typed
optical port orientation, complex-envelope carrier requirements, reference
plane, per-port positive real reference source and versioned power-wave mapping.
GPDK explicitly publishes a typed electrical terminal role on every electrical
coordinate: real Voltage potential relative to the circuit node reference,
Current positive into the model, continuous shared-potential/summed-flow
connection, and exact imported standard roots. The pinned compiler exports
`DOMAIN_NOT_GIVEN` for its built-in electrical discipline; the exact companion
asserts continuous domain for this source and ABI cohort. The qualification loaded all 54 exact
artifacts. Circulax 0.2.7 with BOSDI 0.1.12.dev2+g1167de0ee and JAX 0.7.2
passed resistor-divider DC, diode DC, RC AC and RC transient cases; maximum
reported errors were `0`, `0`, `2.48e-16` and `3.07e-8`, respectively. The
archive passed the Linux system-library and glibc 2.34 audit. The independent
simplify review consolidated the OSDI ctypes layout, derived optical nature
checks from the PDK role, removed duplicate validation, and added a duplicate
manifest-model rejection. The reviewed builder produced byte-identical
descriptors and all 54 compiled artifacts; the manifest and package digests
changed because the manifest pins the builder source. A clean Python
3.12 environment installed both wheels without dependencies and
`check_installed_convention.py` verified the exact descriptor, import, profile,
manifest and all 54 binary hashes. The CircuitSim #475 importer also accepted
this descriptor and pack carrier through its opt-in focused checks.

## Old pack boundary and remaining gates

The published 0.0.3 Linux archive is
`gpdk-va-models-0.2.0-x86_64-linux.tar.gz`, SHA-256
`e3e781e53b354d8299684bc740dfdbab5b64b50202def12191d890d2eb36ecb9`;
its manifest SHA-256 is
`0d152fe08eeaf9764acb9ce37ecfdb2e83070d81e2533449dc2a444ab175e3b7`.
The GPDK-owned `legacy/0.0.3-x86_64-linux.json` profile pins all 35 old
artifacts and limits old optical connections to that exact pack. The tests
verified the original archive and rejected altered archives, changed hashes
and unknown artifacts. It contains no old/new identity migration.

The local CircuitSim #478 candidate qualified cross-provider numerical
connections, old-pack standalone SP, and explicit old/new mixed rejection
against an earlier descriptor cohort. Its checks must rerun against the final
electrical-role manifest and wheels above before claiming this cohort is
qualified. The separate dated #478 record contains its public-facade results. Browser, macOS and Windows packs remain
unqualified, and the new 0.0.5 wheels are unreleased. Publishing artifacts,
changing consumer pins, and authorizing any commit remain separate decisions.

## Windows checkout follow-up

Draft PR #67's Windows preflight used a CRLF checkout for the Python descriptor,
while the VA descriptor and catalog had Git-enforced LF. The SAX generator also
used platform text writes, producing CRLF output against the LF catalog/source
fixtures. The Python descriptor now has an explicit `eol=lf` Git attribute, and
the SAX generator writes encoded bytes. Regression checks require LF output.
All 36 producer tests pass locally after this change; Windows CI must rerun.
The source descriptors, final manifest, archived pack and wheel hashes above
remain unchanged.

## Installed-wheel CI follow-up

Draft PR #67's Linux job installed both model wheels with `pip install
--no-deps`. This skipped the Python model wheel's declared `xarray>=2025.1`
requirement, which the later `pip check` then rejected. The workflow now installs
both wheels with their declared dependencies. In a fresh Python 3.12 virtual
environment, installing the existing final wheels, running `pip check`, and
running `check_installed_convention.py` passed with all 54 artifacts verified.
No package dependency pins or published artifact bytes changed; Linux CI must
rerun.

The next draft-PR run passed dependency resolution but exposed a mismatched
installed-layout check on every compiled-model host: the workflow installs the
standalone Python source wheel without JAX, so importing `gpdk` correctly warns
that `PDK.models` is empty. The workflow now invokes its existing `--sources`
layout mode together with `--va`, which expects and verifies that lightweight
source-wheel state while still checking the VA pack. The platform jobs must
rerun after this workflow correction.
