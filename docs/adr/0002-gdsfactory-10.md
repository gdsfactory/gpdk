# GPDK moves from gdsfactory 9.51 to gdsfactory 10

Status: proposed. This record is filled in as the port on branch `ali/gf10-port` advances: Step 6 wrote this version, later steps add what they settle. A line marked **waiting for Qn** needs an answer from the gdsfactory maintainers (the questions are listed at the end). The section numbers in "Decisions" are the probe item numbers.

gdsfactory 10 is a rewrite on a Rust core with a content-addressed store. It keeps the package tree and most names of gdsfactory 9, but kfactory and KLayout are gone and a `Pdk` is a value, not a global. GPDK ships a generated copy of gdsfactory's cells, a layer map, a layer stack, a `Pdk` subclass with material cards, routing strategies and schematic metadata for the cells that have a SAX model, so the move touches most of it. Before changing the dependency, `tools/gf10_port/probe_gf10.py` asked gdsfactory 10 the questions the plan marked unverified. This record keeps the answers and the decisions that follow from them.

## What was probed

| | |
|---|---|
| gdsfactory 10 | version string `10.0.0rc3`, built from commit `1e14e40dd0f0a7bb7c3ea1a12c158743fa5c8dc0` (read from the wheel's `direct_url.json`) |
| Python | 3.12.10, Windows 11 |
| gdsfactory 9 baseline | 9.51.0 (`build/gf10/baseline-9.51`: 350 cells and 16 containers built, 0 errors) |
| Probe | `python tools/gf10_port/probe_gf10.py`, with the interpreter of an environment that holds only gdsfactory 10 |

The probe writes a throwaway project (its own `pyproject.toml`, layer map and cells) into a temporary directory and runs there, because gdsfactory 10 resolves layers, cells and its store from the project that starts the build. It turns `GdsfDivergenceWarning` into an error inside the script (`warnings.simplefilter("error", gf.GdsfDivergenceWarning)`), which is the same filter as `-W error::gdsfactory.GdsfDivergenceWarning`; a check that wants to see a warning records it instead.

The `.venv-gf10` environment has gdsfactory 10 and its own dependencies only. `pydantic`, `pdk_schema`, `gpdk_py_models`, `kfactory`, `klayout`, `doroutes`, `playdough`, `gplugins`, `gsim`, `sax`, `gflvs`, `kfnetlist` and `pytest` are not installed there. GPDK imports `pydantic` and `pdk_schema` (`gpdk/__init__.py`); `pyproject.toml:25` lists `pdk-schema`, which I expect to bring `pydantic`, but I did not resolve that.

## Probe results

PASS means gdsfactory 10 supports what GPDK does today in the form the port needs. FAIL means the port needs a decision. Items 14 to 18 are extra evidence, not in the plan (18 was added in Step 9). Items 19 to 21 (Steps 10 to 12) are decisions only and have no row below.

| # | Item | Result | Decision |
|---|---|---|---|
| 1 | `LayerMap` declaration | FAIL on one point | Change `gpdk/layer_map.py` to `class LAYER(LayerMap)`. Iteration changes in `test_drift`. |
| 2 | `LogicalLayer` operators, stack | FAIL on one point | `gpdk/layer_stack.py` stays unchanged. `test_layer_stack.py` stops using `model_dump()`. |
| 3 | `gf.Pdk` | FAIL | Subclass the dataclass. No `containers=` or `models=`. **waiting for Q2** on the shape. |
| 4 | `gdsfactory.containers` | FAIL | Does not exist. Use `get_cells([gf.components])`. 18 names have no cell. **waiting for Q7, Q8** |
| 5 | `cell(check_instances=, tags=)` | PASS | Drop `CheckInstances`. Drop `schematic_function=`. |
| 6 | Generator inputs | PASS | Source and decorator AST are readable. Tags must come from elsewhere. |
| 7 | Bare-name lookup | PASS | `gf.get_component("straight")` finds the GPDK wrapper. Step 12's name change is not needed. |
| 8 | `from_yaml` with a strategy dict | FAIL | `support_nets` strategies fail silently. Replace with a positional adapter. |
| 9 | Wrapper cells | PASS | The generated-wrapper design works. |
| 10 | Scratch components | FAIL on one point | Keep polygons, not instances. |
| 11 | Port types | FAIL | Superseded: `port_type` is legacy, GPDK declares the domain (`optical` / `electrical`). See item 11. |
| 12 | `gf.kcl.metadata_for` | FAIL | Local registry (`CELL_METADATA`). **waiting for Q4** |
| 13 | Database unit | PASS | 1 nm, as the references. |
| 14 | `@gf.model` | INFO | Accepts any engine string. GPDK uses `engine="circuitsim"` (maintainer). |
| 15 | Packages | INFO | See above. |
| 16 | 9.51 names and port types | INFO | See item 4 and item 11. |
| 17 | Anonymous top component | INFO | Fails to write when it places a library cell. |
| 18 | `VIA3` and `M4` names | INFO (Step 9) | Declared in `gpdk/layer_map.py`, outside the layer stack. |

The full output, line by line, is `build/gf10/reports/probe.txt` (5 PASS and 8 FAIL for items 1 to 13).

## Decisions

### 1. Layer map

The class form works and gives the same table: `class LAYER(LayerMap)` with annotated `NAME: Layer = (a, b)` entries returns a gdsfactory 10 `LayerMap` value. Two names for one pair are kept (`M3` and `MTOP`, `PORT` and `WG_PIN`); a reverse lookup of the pair returns the first name (`M3`, `PORT`). A name only the project's map knows (`CUSTOM`) resolves inside a project cell. `LAYER.WG` equals `(1, 0)`, hashes like it, and a dict keyed by `LAYER.PORT` is found with the tuple.

The one difference: iterating a gdsfactory 10 map yields names (strings), not members with `.name`, `.layer` and `.datatype`. `tests/test_drift.py:46-47` must read `LAYER.items()` instead. `.items()` gives name to pair on gdsfactory 10; I did not check it on 9.51.

**Decision.** `gpdk/layer_map.py` becomes `class LAYER(gf.technology.LayerMap)` with the `layout = gf.constant(gf.kcl.layout)` line removed. The same file works on both versions:

- gdsfactory 9.51: 57 members (59 with the two aliases), same names, same `(layer, datatype)` and same integer index as the committed class; `pytest` over `tests/test_pdk.py`, `test_electrical_cells.py`, `test_tech.py`, `test_layer_stack.py`, `test_drift.py`, `test_smoke.py` and `test_schematics.py` gives 1712 passed, 3 skipped, with the new file substituted in memory; the `straight or mmi1x2` subset of `test_pdk.py` gives 103 passed.
- gdsfactory 10: it loads and `items()` equals the source table (59 names, no differences).

Core's own 49 layers are all in GPDK with identical pairs; GPDK adds 10 (`ACTIVE`, `CAP_MK`, `M1_RES`, `M2_RES`, `M3_RES`, `MIM`, `NWELL`, `POLY`, `RES_MK`, `SAB`). **Q1** is answered by this evidence for the declaration form and aliases; whether the form is the recommended one is unconfirmed.

### 2. Layer stack

`LogicalLayer` supports `-`, `&` and `|` (results are `DerivedLayer` with operation `not`, `and`, `or`), chained and nested. `LayerLevel(... sidewall_angle, width_to_z, derived_layer, info)` and `LayerStack(layers=...)` build. `Anneal`, `Etch`, `Grow`, `ImplantPhysical`, `Planarize` and `ProcessStep` import from `gdsfactory.technology.processes`.

I executed the real `gpdk/layer_stack.py` against the proposed layer map on gdsfactory 10: it runs unchanged, gives 28 levels (the test expects 28) with `core` Si, `box` SiO2 and `nitride` SiN, and `get_process()` gives 15 steps of which 5 have `.material` (the test expects 5).

`LayerStack` has no `model_dump()`. It has `to_dict()`, `to_json()` and `to_source()`. `to_dict()` is keyed by level name, with no `"layers"` wrapper.

**Decision.** `gpdk/layer_stack.py` is not edited. `tests/test_layer_stack.py:48` reads `get_layer_stack().to_dict()` and indexes the level name directly.

### 3. `Pdk`

`gf.Pdk` is a dataclass (fields: `name`, `version`, `prefix`, `layers`, `cross_sections`, `cells`, `layer_stack`, `layer_views`, `constants`, `materials_index`, `routing_strategies`, `port_cross_sections`, `layer_transitions`, `connectivity`, `dbu`). It is not a pydantic model: `model_copy` and `model_dump` do not exist.

- `cells=`, `constants=`, `layer_transitions=`, `connectivity=`, `routing_strategies=`, `materials_index=`, `port_cross_sections=` and `prefix=` are accepted with no warning.
- `containers=` and `models=` raise `TypeError: Pdk.__init__() got an unexpected keyword argument`.
- A subclass can add a field, both as a `@dataclass` subclass and as a plain subclass with its own `__init__` (the shape GPDK has today). `dataclasses.replace` keeps the added field. `dataclasses.asdict` fails (`cannot pickle 'builtins.LayerMap' object`).
- `Pdk(prefix="p").cells` is a view over the store: the declarations under `p`, read when asked. `cells["straight"]` resolves a bare name when it is unique under the prefix. With no prefix the view covers every declaration the process has loaded.
- `Pdk(constants={...}).get_constant("wavelength")` works with a plain dict.
- Files in gdsfactory 10 that mention `layer_transitions`: `_context.py`, `gpdk/_generic.py`, `routing/add_electrical_pads_top_dc.py`, `routing/add_fiber_array.py`, `routing/add_fiber_single.py`, `routing/add_pads.py`, `routing/auto_taper.py`, `routing/route_bundle.py` (first 8 listed by the probe). I did not check whether any of them reads the `Pdk` field. For `connectivity` the probe lists `_component.py`, `_context.py`, `_materializers.py`, `_routes.py`, `_show.py` among others, with the same caveat.

**Decision (default until Q2 and Q6 are answered).** `_MaterialCardPdk` stays a subclass of `gf.Pdk`, as a `@dataclass`, with `material_cards` and `containers` as extra fields. `cells=` is not passed; `prefix="gpdk"` is, and the split between cells and containers is made by a name filter in GPDK. `constants` becomes a plain dict with the five values of `GenericConstants`. `layer_transitions` and `connectivity` are passed as data. `models=` is dropped (see item 14). `tests/test_tech.py` replaces `model_copy`, `model_dump` and `ValidationError` with `dataclasses.replace`, a manual dump of the one field, and validation in `__post_init__` (pydantic validation of the cards stays, through `TypeAdapter`). **waiting for Q2, Q6**

### 4. `gdsfactory.containers`

`import gdsfactory.containers` raises `ModuleNotFoundError`. gdsfactory 10 has 359 cells under `get_cells([gf.components])`, including the cells in `gdsfactory.components.containers`.

Comparing the 366 names in the 9.51 GPDK registry (350 cells and 16 containers) with those 359:

- 341 names are present.
- 25 are not present: 7 are GPDK's own hand-written cells (`cmim`, `cmom`, `nch`, `pch`, `res_metal`, `res_poly`, `straight_pn_ribbed`); 8 are plain functions in `gf.routing` (`add_electrical_pads_shortest`, `add_electrical_pads_top`, `add_electrical_pads_top_dc`, `add_fiber_array`, `add_fiber_single`, `add_pads_bot`, `add_pads_top`, `fanout2x2`); 6 are in `gf.functions` (`extract`, `move_port_to_zero`, `rotate90`, `rotate180`, `rotate270`, `trim`; `rotate90` is a `functools.partial`, not a cell); 4 are in neither (`add_padding_to_size`, `add_padding_to_size_container`, `pack_doe`, `text_klayout`).
- gdsfactory 10 has 18 names the 9.51 registry lacks: `bend_s_mode_converter`, `bendu_double`, `coupler_bent_half`, `crossing_arm`, `free_propagation_region_input`, `free_propagation_region_output`, `grating_coupler_dual_pol_unit_cell`, `mzi1x2_2x2_heater`, `polarization_splitter_rotator_bend`, `resistance_meander_net`, `resistance_meander_row`, `straight_double`, `taper_meander_arc`, `taper_meander_section`, `taper_terminator`, `transformer_concentric_secondary`, `via_stack_heater_meander_doped`, `via_stack_heater_ring_pn`.

`pack_doe` and `text_klayout` are the review stubs listed in the name index; gdsfactory 10 has `pack_doe_grid` instead.

**Decision (default until Q7 and Q8 are answered).** The generator reads `get_cells([gf.components])` only. The 18 gdsfactory 9 names that gdsfactory 10 does not register as cells (8 routing functions, 6 functions, 4 others) are not emitted; the Step 7 count check explains the difference with this list. `tests/test_generator.py:40-57` and `tests/test_drift.py:91,182` lose their `gf.containers` half. `PDK.containers` stays the cells of GPDK's own `gpdk.cells.containers` module, as today. **waiting for Q7, Q8**

### 5. `@gf.cell` arguments

- `tags=` is accepted, readable as `cell.tags`, and `gf.factories_by_tag("probe")` finds the cell.
- `check_instances="ignore"` and `check_instances=True` are accepted with no warning. The gdsfactory docstring says the argument is accepted and ignored. `kfactory` is not importable, so the generated `from kfactory.conf import CheckInstances` cannot stay.
- `schematic_function=` raises `GdsfDivergenceWarning` ("gdsfactory10's schematic is a circuit file (`schematic=`), not a function").
- `symbol=` and `schematic=` are accepted.

**Decision.** The generator stops emitting `schematic_function=` and the `CheckInstances` import. It emits `check_instances=` nowhere (the value is ignored). The plan counted 145 generated cells that carry `schematic_function=` (not re-counted here); they lose it, and `gpdk/cells/_schematic.py` is deleted.

### 6. Generator inputs

`inspect.getsourcefile` finds a `.py` file and the decorator AST is readable for 359 of 359 core cells (`gf.cell(symbol='bend')` for `bend_euler`). `inspect.unwrap(cell) is not cell`, so the chain behaves as the generator expects. The category read from the module path (`gdsfactory.components.bends.bend_euler` gives `bends`) works.

No core cell carries tags: 0 of 359 name `tags=` in the decorator and 0 have a non-empty `.tags`. No core cell uses `schematic_function` or `check_instances` in its decorator. The generator's `_tags_for` reads `gf.kcl.factories` first and the decorator source second; the first does not exist in gdsfactory 10 and the second finds nothing, so every generated cell would lose its tags.

**Decision.** `_tags_for` drops the `gf.kcl.factories` branch. Whether to derive tags from the category is left to Step 7; the current tags are in the committed generated modules for comparison.

### 7. Bare-name lookup

With a project cell `straight` and core's `straight` both declared, `gf.get_component("straight")` and `gf.get_cell("straight")` return the project's cell. `gf.get_component("bend_euler")` (no project definition) returns core's. Qualified names work for both. `Pdk(prefix=...).cells["straight"]` is unambiguous. I did not test two project definitions of the same leaf (I expect an ambiguity error, from the documented rule).

**Decision.** The plan's Step 12 change of `gf.get_component(name)` to `all_cells[name]()` is not needed. R3 is lower than the plan assumed.

### 8. `from_yaml` and routing strategies

Source reading: `_run_routes` looks a bundle's strategy up in the `routing_strategies` argument, then in the context's generic PDK strategies (empty: `gf.get_active_pdk().routing_strategies` is `[]`), then in `gdsfactory.routing`. A project `Pdk` value is not consulted. It calls `strategy(component, ports1, ports2, **settings)` with the two port lists as positional arguments. A strategy that raises is turned into a `UserWarning` ("Routing failed for ...") and the route is skipped.

Observed:

- `routing_strategy: route_bundle` (a `gdsfactory.routing` name) with no dict: the route is built (6 instances).
- A plain `functools.partial(gf.routing.route_bundle, cross_section="strip")` in the dict: built (6 instances).
- The same partial wrapped by `gf.routing.factories.support_nets`, which is the form GPDK uses for most strategies: **2 instances** and the warning `Routing failed for 'r1': support_nets.<locals>.wrapper() takes from 1 to 2 positional arguments but 3 were given`. `support_nets` accepts `(component, nets=None, *, ports1, ports2)`; `from_yaml` passes the ports positionally.
- A local adapter `wrapper(component, ports1, ports2, **kwargs)` calling the strategy with keywords: built (6 instances).
- A name that is in no source: `Routing failed ... no attribute`, again only a warning.

`tests/test_samples.py:46` asserts `component.insts or component.get_polygons()`. A skipped route still leaves instances, so that test passes with the routes missing.

**Decision.** `gpdk/routing_strategies.py` and `gpdk/tech.py` wrap strategies with a local positional adapter instead of `support_nets`. `tests/test_samples.py` passes `routing_strategies=gpdk.PDK.routing_strategies` and fails on any warning containing `Routing failed`. The mismatch between `support_nets` and `from_yaml` is a gdsfactory issue to report (**Q10**). The adapter must also accept the schematic form `(component, nets)` if anything still calls it; I did not look for such a caller.

### 9. Wrapper cells

A `@gf.cell` that returns the core cell's component, and one that places it with `<<` and re-exports its ports with `add_ports`, both build with no warning and keep ports (`o1`, `o2`) and area (3.5 um^2 against 3.5 for the inner `straight(length=7)`). The wrapper's cell name is built from the leaf name and the wrapper's own parameters (`straight_L7_W0p5`).

When core's `straight` and a wrapper with the same leaf and the same signature (every generated GPDK wrapper) are placed in one cell and the GDS is written, the file keeps two cells, named `straight_L10_N2_CSstrip_WNone_PTNone$0` and `...$1`, even though the drawings differ. Nothing is merged.

**Decision.** The generated-wrapper design stays. R4 does not materialise.

### 10. Scratch components

A throwaway `gf.Component()` inside a cell body is accepted. Reading its polygons back (`get_polygons_points`) and adding them with `add_polygon` works (2.0 um^2 in the probe). Combining two with `gf.boolean(...)` works, but placing the result with `c << merged` raises `GdsfDivergenceWarning: placing an anonymous component "boolean"`; keeping only its polygons works.

**Decision.** Step 5's `mos.py` (rectangles drawn with `add_polygon`) needs no change. Any code that combines scratch components keeps the polygons, not the component.

### 11. Port types

- `grating_coupler_elliptical` ports: `o1` optical, `o2` unspecified. 9.51 reports a `vertical_te` port; `grating_coupler_rectangular` still does, with a `UserWarning` from gdsfactory itself.
- `add_port(..., port_type="dc")` (also `vertical_te`, `vertical_tm`, `edge_coupler`) stores the string and warns `UserWarning: Port type ... not in ["optical", "electrical", "placement"]`. That is not a `GdsfDivergenceWarning`, so the strict filter does not raise.
- `set_port_type("o1", "dc")` and `"vertical_te"` store the string with no warning; the port's `domain` stays `optical`.
- `CrossSection(port_type="vertical_te")` gives `domain='optical'`; `port_type="electrical"` gives `domain='electrical'`.
- Over the 340 shared cells built with default arguments, 297 have the same port names and port types as 9.51 and 43 differ. Counted per port on those 43 cells: `electrical` to `pad` 148, `optical` to `unspecified` 45, `vertical_te` to `unspecified` 21, `optical` to `electrical` 14, `electrical` to `unspecified` 7, `electrical` to `optical` 4, `vertical_tm` to `unspecified` 2, and 4 `optical` ports missing. The probe's own table also counts the unchanged ports of those cells (`electrical` to `electrical` 3, `optical` to `optical` 17).

**Decision (Step 11 of the pin update; replaces the default that waited for Q5).** The maintainer's answer is that `port_type` is legacy and the port `domain` is what matters. GPDK therefore declares domains and no free-form port types:

- `gpdk/tech.py`: `PORT_MARKER_LAYER_TO_DOMAIN`, `PORT_LAYER_TO_DOMAIN`, `DOMAIN_TO_PORT_MARKER_LAYER` replace the three `..._TYPE` tables (nothing in the repository read them). `vertical_te`, `vertical_tm` and `dc` are gone: the fibre-port marker layers (TE, TM) map to `optical`, the metal layers to `electrical`. The inverse has one marker layer per domain (`PORT`, `PORTE`).
- `gpdk/_schematic.py`: the port `kind` is a domain, `{"optical", "electrical"}`. The three fibre ports of grating couplers (`grating_coupler_elliptical`, `grating_coupler_rectangular`, and the shared `_GRATING_TE` list) were `vertical_te`; they are `optical` now and keep the old output otherwise: they carry no stub `cross_section` hint (an explicit `"cross_section": None` in the port declaration, which `_port_specs` honours).
- `tests/test_schematics.py` compares the declared kind with the built port's `domain`, not `port_type`.
- Not changed: `edge_coupler_silicon` (generated wrapper in `gpdk/cells/edge_couplers.py`) still has the core default `port_types=("optical", "edge_coupler")`. It is core's signature, the generator has no default override, and a hand edit would be undone by regeneration and change the settings golden file. The port's domain is `optical` anyway. Core also still makes `grating_coupler_rectangular` ports `vertical_te` with a `UserWarning`; its domain is `optical`.
- A default build of all 366 cells in the `gpdk.PDK.cells` view gives these (`port_type`, `domain`) pairs, counted per port (`build/gf10/reports/s18-port-domains.json`): `electrical`/`electrical` 1003, `optical`/`optical` 683, `pad`/`unspecified` 157, `unspecified`/`unspecified` 81, `placement`/`unspecified` 20, `vertical_te`/`optical` 2, `edge_coupler`/`optical` 1. One cell (`component_sequence`) needs an argument and was not built. So no port of an `optical` or `electrical` domain carries a different `port_type`, and the only free-form strings left come from core cells.

Eight cells still report the domain `unspecified` on a port the annotation declares `optical` (item 20). They are not fixed in GPDK: core builds those ports from a bare rectangle cross-section.

### 12. Schematic metadata

`gf.kcl.metadata_for` exists. Used as a decorator keyed by a qualified name it works and returns a function, but it raises `GdsfDivergenceWarning`: "gdsfactory.kcl.metadata_for(...) is a compatibility shim gdsfactory10 only partially understands and runs with; declare `tags` as `@gf.cell(tags=[...])`, the symbol as a native anchored symbol" (the probe prints that much; the message may continue). `gf.kcl.factories` does not exist (`hasattr` is false). Reading `gdsfactory/kcl.py` shows that only `dbu`, `to_dbu` and `to_um` are carried over from the kfactory layout; I did not run that module's fallback. I found no way to read the registered metadata back.

gdsfactory 10 has `@gf.cell(symbol=..., schematic=..., tags=...)`, `gf.definition(name)`, `gf.definitions`, `gf.factories_by_tag`, `Component.get_circuit()` and `@gf.model(...)`. Whether any of them carries Mosaic's device type, ports and model links is not known.

**Decision.** `gpdk/_schematic.py` keeps the metadata as data in a local registry (`CELL_METADATA`, filled by a local `_register(target)` decorator); `tests/test_schematics.py` reads it. **waiting for Q4**

### 13. Database unit

A written GDS has UNITS (0.001, 1e-9): 1 nm, the unit of `tests/gds_ref`. `gf.kcl.dbu` and `gf.Pdk().dbu` are 0.001.

### 14. `@gf.model` (Step 10 input)

`@gf.model(engine="sax", cells=["probepkg.cells.straight"])` is accepted, `gf.models()` lists it, and the function is returned unchanged. The engine is any string (`gdsfactory/_model.py`, `engine: str`; its own default is `"circulox"`). The maintainer's answer to Q16 is `"circuitsim"`, which `gpdk/models/declarations.py` now uses (`ENGINE`). Only the declaration and the listing were tested at the new pin (`tests/test_models.py`); that the circuitsim engine executes these functions was not tested.

### 17. Anonymous top component

An anonymous `gf.Component()` created outside a cell, into which a library cell (`gf.components.straight()`) is placed, fails in `write_gds` with `ValueError: reference "gdsfactory.components.waveguides.straight.straight$..." is not in the store`. It fails with the cell built before or built for the first time, and also inside `with gf.build():`. The same pattern inside a `@gf.cell` works, and so does an anonymous top that places a cell defined in the project (both checked in a scratch script, not in the probe). I did not find the cause (the library and the project appear to use different stores); this needs a report to the maintainers. Any sample that builds a top-level `gf.Component()` and places gdsfactory library cells in it will hit this.

### 18. `VIA3` and `M4` layer names

`via3` and `stacked_transformer` (default `layer_winding_primary="M4"`) draw on two layers that are not in gdsfactory's generic layer map: `M4` (53, 0) and `VIA3` (48, 0). gdsfactory 9 registered the two pairs in its layout at import time (`gf.kcl.layer()`, per the docstring of both cells). gdsfactory 10 resolves a layer name in the map of the project that starts the build; its own table (`gdsfactory/component_functions/layers.py`, `LAYERS`, which has `M4` and `VIA3`) is only the fallback "when the build names no project". `gdsfactory.gpdk`'s own `LayerMap` has neither name (searched the whole package: only `layers.py` and the two cells mention them), so under GPDK the lookup has no entry for them.

**Decision.** `gpdk/layer_map.py` declares `M4: (53, 0)` and `VIA3: (48, 0)` next to the real metals, with a comment that points here. They are not part of the PDK's metal stack: there is no `LAYER_STACK` level and no entry in `layers.yaml` (searched `gpdk/` for `M4` and `VIA3`: only the two cells and `layer_map.py`). The docstring warning of `stacked_transformer` (use `get_extended_layer_stack()` for simulation) stays true. GPDK now has 12 layer names that gdsfactory 10's `gdsfactory.gpdk` map lacks (the 10 of item 1 and these two); `tests/test_drift.py` only requires core's names to be contained in GPDK, so the superset is allowed. I did not run `stacked_transformer` without the two names to see the exact error; the reason is read from the sources above.

### 19. Models (Step 10)

`gpdk/models/declarations.py` declares every model of `gpdk_py_models.get_models()` (35 in an environment without circulax) with `@gf.model(engine="sax", name="gpdk.models.declarations.<model>", cells=[...])`. Each declaration wraps the model in a function with the same signature that calls it unchanged, because `gf.model` sets `model_name` and `engine` on the function it decorates and `gpdk_py_models` must stay free of gdsfactory. A model links to the GPDK cell of the same leaf name when there is one: 15 models do (the 14 SAX links of `gpdk/_schematic.py` and `straight_heater_metal`; counted from a probe listing, the cell names are `gpdk.cells.<module>.<name>`), 20 variant or building-block models (`straight_strip`, `mmi1x2_rib`, `directional_coupler`, ...) carry no link. `gpdk.models.declarations.MODELS` holds the wrappers by model name and replaces `PDK.models` in the tests.

The engine was `"sax"` here first; it is `"circuitsim"` now (item 14). Not known: whether a tool that scans source files for `@gf.model` sees declarations made in a loop; only the in-process `gf.models()` was checked. The notebooks that read `PDK.models` are not changed yet (Step 17).

### 20. Schematic metadata in the tests (Step 11)

`tests/test_schematics.py` reads `gpdk._schematic.CELL_METADATA` (item 12) and looks the cells up with `PDK.cells[<qualified name>]`. The check reads the port `domain` (item 11). Eight cells fail the per-port check "declared kind equals the GDS port domain" because the gdsfactory 10 core cell reports `unspecified` where the annotation says `optical` (all four ports of `crossing_etched`, both ports of `taper_parabolic`, one port of each of the other taper and grating-coupler cells; probe at the new pin, the same eight cells as with `port_type`): `crossing_etched`, `grating_coupler_elliptical`, `grating_coupler_elliptical_arbitrary`, `grating_coupler_elliptical_lumerical`, `grating_coupler_elliptical_trenches`, `taper_nc_sc`, `taper_parabolic`, `taper_sc_nc`. That is the divergence of item 11, so the check stays for them as a strict `xfail` (it fails the day the ports report the annotated kind). The annotations of those cells and the cells are not changed (only the three fibre-port kinds, item 11). **waiting for Q4** (where the metadata should live); Q5 is answered (item 11).

### 21. GDS comparison in the tests (Step 12)

- gdsfactory 10's own `gdsfactory.difftest.diff` works without klayout (Rust boolean) and returns a truthy `DiffResult` when the files differ, so the old `conftest.difftest` would have run. It is no longer the judge: the plan keeps the 9.51 references and wants an independent check, so `tests/conftest.py` compares with `klayout.db` (`gds_differences`: per-layer XOR of the flattened top cells, any non-empty result is a difference; text labels compared; cell names not compared). gdsfactory's `diff` is called only to write the old/new/xor review GDS.
- Without klayout every `test_gds` is **skipped** with the reason "klayout is not installed ..." (`requires_klayout`), and `difftest` raises instead of passing. `klayout` is the `klayout` extra of `pyproject.toml` (`uv sync --extra klayout`); `dev` does not include it. A check on `straight` shows the committed reference and the gdsfactory 10 file are not byte-identical (16904 and 1480 bytes), so the byte shortcut of `difftest` rarely applies.
- `tests/test_pdk.py` builds its cell names from the leaf of the qualified key (`PDK.cells` keys are `gpdk.cells.<module>.<name>`): references and test ids stay `straight`, `mmi1x2`, ... and the leaf must be unique (asserted). 362 names result. 18 have no GDS, settings or netlist reference (the 18 cells of item 4 that only gdsfactory 10 has), and 8 references have no cell (`add_electrical_pads_shortest`, `add_fiber_array`, `add_fiber_single`, `add_pads_bot`, `add_pads_top`, `fanout2x2`, `pack_doe`, `text_klayout`: the container cells left open under Q7 and Q8). The first run of `test_gds` (with klayout) writes a reference for a cell that has none and fails; run it again.
- `PDK.activate()` fixtures are removed from `test_pdk.py` and `test_electrical_cells.py` (a no-op that warns on gdsfactory 10). `gf.get_component(name)` is kept (item 7).
- `tests/test_tech.py` follows item 3: a copy is `dataclasses.replace`, the cards are dumped one by one, `ValidationError` still comes from the `TypeAdapter`. Containers are also keys of `PDK.cells` (qualified), so "containers are not in cells" no longer holds; the test checks the module of each container and that `pack_doe` is in neither.

### 22. Drift tests, routing adapter and sample schematics (Step 15)

- **Drift, tier A.** `get_cells([gf.components])` alone is the core side (item 4) and the comparison is by leaf name, since `PDK.cells` is keyed by qualified name. The signature comparison passes for all 359 core cells.
- **Drift, tier B.** A gdsfactory 10 `LayerMap` iterates over names, so the layer map is read with `items()`. Core's layer views are the Python value `gdsfactory.gpdk.LAYER_VIEWS` (core has no `layer_views.yaml`); it draws one layer, `WAFER` (999, 0), which `layers.yaml` has inside a group, so group members are followed. **One real difference in the layer stack:** core's gdsfactory 10 generic stack has six pn doping levels (`n`, `p`, `np`, `pp`, `npp`, `ppp`) on the waveguide silicon (thickness 0.22 µm); gdsfactory 9.51's core stack had none, and GPDK's own doping levels (`gpdk.layer_stack.DOPING`) use the 90 nm slab thickness (0.09 µm). `gpdk/layer_stack.py` is not changed (that would change a simulation input). The six levels are left out of the containment check and `test_doping_levels_differ_from_core_on_purpose` pins both thicknesses, so a change on either side fails. **Decision for a person:** keep GPDK's slab-thickness doping, or follow core.
- **Routing adapter (the work item of item 8).** `gpdk.tech.support_nets` replaces gdsfactory's: it accepts `(component, nets)`, `(component, ports1, ports2)` (the form `from_yaml` uses) and `(component, ports1=, ports2=)`, and raises `TypeError` for positional ports given together with keyword ports. Three tests in `tests/test_review_regressions.py` cover the forms.
- **Sample schematics.** `tests/test_samples.py` passes `gpdk.PDK.routing_strategies` to `from_yaml` and fails on any `Routing failed` warning. Before this, `lvs_*`, `sample_transceiver`, `playdough_*`, `switch_3d` and others built with their routes skipped and the test still passed. Result on this machine (one run, 15 schematics): 8 build with every route (one of them, `rings_demo`, is an empty canvas), 4 are skipped with the missing module named (doroutes, kfactory, playdough), 3 are strict xfails: `sample_pack_doe` (no `pack_doe`, Q7), and `lvs_pass2` and `sample_transceiver`, where the route joins ports of another cross-section than the strategy's and gdsfactory 10 raises "the route changes cross-section but the config has no transition" (`gdsfactory/_routes.py`). `layer_transitions` has no equivalent (inventory row 10), so those two routes are not built. **waiting for Q6**
- A script run with `run_python` failed `from_yaml` on samples with pads (`instance "pad1" has no realization`) where pytest did not. The cause is not known; pytest is the reference.

### 23. Samples (Step 16a)

- `gf.Section` exists in gdsfactory 10 but warns and loses `port_names`; `sample6` uses bands, `domain="optical"` and `extrude(ports={0: ("in", "out")})`.
- `Component.auto_rename_ports()` is gone. `gf.port.auto_rename_ports` returns a copy, and placing that copy in a cell raises `GdsfDivergenceWarning` (anonymous component), so `sample_big_device_optical` gives the clockwise names directly; they equal the function's output for n = 1, 2, 3, 16 (optical and electrical).
- The two transceiver samples were left for Step 16b: see item 24.

### 24. The transceiver samples (Step 16b)

Both samples now build on gdsfactory 10 (`gpdk/samples/transceiver_rings.py`, `transceiver_mzi.py`, with the helpers of `gpdk/samples/_placement.py`). Compared with the 9.51 GDS of the same sample, flattened, per layer, with `klayout.db`:

- **Placement.** `Instance` has no `transform`, `dtrans`, `dcplx_trans` or `dbbox`, and `gf.kdb.DTrans` cannot be composed. `Tf` (in `_placement.py`) has the `DTrans` semantics on exact integers; it was checked against 8 `add_ref` placements and 64 transform / set-transform cases (0 mismatches). Bounding boxes are `Box` tuples; a route's length is `straights_length(route)` in µm (9.51 printed database units).
- **Radius.** 9.51 got the radius 50 from `cross_section.strip(radius=50)`. gdsfactory 10 cross-sections have no radius, so `BEND_RADIUS = 50` is passed to the bends, the routers and the MZI cells (the core `mzi*` cells re-built with `bend=`). Ports of another width get the 10 µm taper of 9.51's `auto_taper`, placed by `auto_taper()`; a port of the route's width is only re-labelled with the strip profile (the router asks for a transition otherwise, Q6).
- **Last step of a route.** In 9.51 a final relative step along the axis of the end port (`{"dx": -10}`, `{"dx": 50}`) gave only the heading; the router closed the route itself with the last corner at `end_port + end_straight_length + radius`. gdsfactory 10 turns the last corner one radius after the last step, so the lanes sat 50 µm (one radius) from where 9.51 had them, and some closing legs ran along the whole route. `finish_steps()` replaces such a step by the coordinate `end_port + end_straight_length + 2 * radius`. This took the WG difference of `transceiver_rings` from 41 085 µm² (66 regions) to 3 637 µm² (44 regions); the first helper version had put the corner at `+ radius` and left lanes 50 µm off. Absolute last steps (`{"y": 2404.5}`) are not converted: doing so made routes of the filter bank cross (checked, undone). Passing `end_straight_length + radius` to the router instead had no effect on these routes.
- **Electrical routes** (`transceiver_mzi`): `route_bundle_electrical` is a mitered wire in gdsfactory 10 (no `radius=13/20/30`, no `allow_width_mismatch`), so the M1/M2/M3 wires differ by design.
- **Fill.** `kf.utils.fill_tiled` has no equivalent (Q15). `fill` defaults to **False** in both samples (it was `True` in `transceiver_mzi`); `fill=True` raises `NotImplementedError("... fill_tiled ...")` before anything is built. In 9.51 the bump pads and the electrical routing of `transceiver_mzi` sat under the same `if fill:`; they now sit under a new argument `pads` (default True), so the default build keeps them. The 9.51 reference files were built with `fill=True`, so the M3 layer of `transceiver_mzi` differs by the octagon fill (not separated from the wire difference, see below).
- **Result, `transceiver_rings`:** same bounding box (7963.846 × 5035.5). 14 of 18 layers differ: WG (1,0) by 3 637 µm² (44 regions; total 228 416 against 228 775 µm²); the other 13 layers by 3 to 55 µm² (`ring_single_pn`, accepted). **Not resolved**, routes that still differ in WG (by the `route_bundle` call that draws them, `transceiver_rings.py` line numbers of this commit): the `dpd` bundle (`steps=[{"dx": ..., "dy": ...}, {"y": 1691}]`, six routes, 13 to 340 µm² each, mostly extra WG near y = 2420); the two routes per ring that go to `mpd_det` (`steps_te` / `steps_tm`, four routes, 7 to 1 040 µm²; the largest are rings 2 and 3); two routes ending in `{"dx": -10}` for `power_comb` (13 µm² each); and the eight short routes from the ring modulators (2 µm² each). The `dpd` and `mpd_det` routes end in an absolute `y` step. The cause is **not determined**: I did not show whether it is the gdsfactory 10 router or the port.
- **Overlaps of WG shapes** (area covered at least twice, flattened): 9.51 125.5 µm² in 464 regions; gdsfactory 10 443.4 µm² in 497 regions; 33 regions (318 µm²) exist only in gdsfactory 10. They are at y = 2380 to 2430, next to the `dpd` routes (the largest, 154 µm², at x = 626); the other 0.25 to 0.4 µm² slivers lie at joins. Route-against-route and route-against-device overlaps were **not** told apart.
- **Result, `transceiver_mzi`:** same width (9969.75); height 5753.0 against 5890.0 (the 9.51 file has the fill, unverified as the cause). Differing layers: WG (1,0) 3 604 µm² (36 regions), M3 (49,0) 282 697 µm² of 11.4 million (fill and mitered wires, not separated). The other 16 layers are identical.
- Not verified: the ring routes' lengths against 9.51 (the 9.51 environment is not available in this session).

### 25. `pack_doe` (Step 13 of the pin update)

The maintainer asked for `pack_doe` to be ported. gdsfactory 10 has `pack_doe_grid` (a grid) and only a review stub named `pack_doe` (`@stub(reason="needs: port")`), so GPDK carries its own cell: `gpdk/cells/pack_doe.py`, a hand-written `@gf.cell` built on core's `generate_doe` and `gf.pack`, with gdsfactory 9's behaviour kept: `ValueError` if the shapes need more than one bin, `info["doe_names"]` and `info["doe_settings"]`.

- **Registration.** `.github/generate_cells.py` already keeps a list of hand-written modules (`HAND_WRITTEN`, ADR 0001) that `gpdk/cells/__init__.py` re-exports and `--check` does not compare. `pack_doe` is added there; it is a key of `PDK.cells` and not of `PDK.containers` (those are the generated container cells).
- **Parameters.** gdsfactory 9's `**kwargs` for `pack` are explicit parameters. `text` is the *name* of a text cell (as in `pack_doe_grid`), not a function. `name_prefix` (a uuid in the name) and `csvpath` (a file side effect) are not exposed.
- **Layout differs for more than one shape.** `gf.pack` of gdsfactory 10 is a shelf packer, not rectpack's MaxRects (its docstring says so), so a DOE of several shapes is not placed as in 9.51. `tests/test_pack_doe.py` checks what must hold for any packer: the children are the DOE's components (once each), ports are `<index>_<name>`, no two children overlap and their gap is at least `spacing`, the netlist has one instance per child, and the two error cases. For the default DOE (one 5 µm straight) the GDS equals the 9.51 reference (XOR 0, `tests/test_pdk.py::test_gds[pack_doe]`).
- **References.** The settings and netlist references of `pack_doe` are regenerated (new cell name `pack_doe_Dstraight_SNon_b9e6d663`, the child name encoded and capped at 32 characters, more settings keys than the old `**kwargs` form). The GDS reference is unchanged.
- **The anonymous bin.** `gf.pack` returns anonymous components. Returning the first one from the `@gf.cell` builds, writes GDS and raises no warning (one run); no wrapper component was needed, unlike the pattern of item 17.
- **`DOE settings` through `gf.get_component`.** `gf.get_component("pack_doe", settings=...)` cannot carry a DOE's `settings`: `settings` is `get_component`'s own override keyword. Call `gpdk.cells.pack_doe(...)` or name `pack_doe` in a schematic (there the keyword goes to the cell).
- **`sample_pack_doe.pic.yml` still does not build**, for another reason: it names `add_fiber_array` (for its `pack_doe` and its `pack_doe_grid`), a plain function of `gdsfactory.routing` that gdsfactory 10 does not register as a cell and GPDK does not wrap (item 4 and "Cells that exist on one side only"; **waiting for Q7**): `from_yaml` raises "no cell factory named 'add_fiber_array'". It stays a strict xfail with that reason; a test builds a schematic with `pack_doe` and `extend_ports` as the DOE function.

### 26. Pin `436d4fa` and `gf.Technology` (steps 1 to 12 of the pin update)

GPDK pins gdsfactory to commit `436d4fa6588c0b70a4d0b71d13a71ed20c398cb6` (20 Dec 2026, upstream PR 5222), no longer `1e14e40` (17 Dec). The version string is `10.0.0rc3` at both, so the pin stays a commit (`[tool.uv.sources]`).

- **Why this commit.** It is the newest one whose source could be read in full; it contains the 32-character name cap (PR 5204), so the names in the test references change once; and the Windows fixes (PR 5138). The release candidate of 18 Dec cannot contain the changes of 19 and 20 Dec (PR 5204, 5207, 5215 to 5217). Which commit the `v10.0.0rc3` tag points to was not established (the clone has no tags).
- **`Pdk` is gone.** `gf.Pdk` raises a `MigrationError` at import; `gf.Technology` replaces it and holds process data only. `gpdk/tech.py` declares `TECH = gf.Technology(...)` as a plain module-level assignment (the form that discovery reads from source), with the layers, stack, views, constants, connectivity, `layer_transitions` and `routing_strategies` as *names* and `materials` as `gf.Material` objects (`MATERIALS`, six keys: `si`, `sio2`, `sin`, `Si`, `SiO2`, `SiN`).
- **What stays in GPDK.** `gpdk.PDK` is a frozen dataclass `GpdkKit` (`tech`, `cells`, `containers`, `cross_sections`, `routing_strategies`, `material_cards`, `materials_index`) with forwarding properties for the process data, so code that read `PDK.layer_stack` or `PDK.get_constant` still works. `activate()` and `activate_pdk()` are no-ops. `PDK.cells` is keyed by leaf name through `get_cells` (366 cells before `pack_doe`, 367 after; the old prefix view also listed one private cell). `materials_index` (callables) stays for gplugins consumers. **waiting for Q3** (whether a GPDK-owned value is the intended shape).
- **Transitions and strategies.** `LAYER_TRANSITIONS` has tuple keys and string values; the `WG_ABSTRACT` partial is dropped, because a callable cannot be stored and nothing in gdsfactory 10 reads that entry. The 15 routing strategies are module-level names of `gpdk/routing_strategies.py`, each wrapped by `support_nets`, and `TECH.routing_strategies` maps each key to `gpdk.routing_strategies.<key>`.
- **Geometry, old pin against new pin.** Every cell built at `1e14e40` and at `436d4fa` has the same geometry except `version_stamp` (the clock, both versions) and `wire_corner45`. The new shape of `wire_corner45` comes from gdsfactory core (PR 5207), not from GPDK; its reference is accepted as a divergence. (Ports and labels: names change with PR 5204, 5139 and 5215; not re-listed here.) `tests/test_pdk.py` passed with 1439 tests at that point.
- **Doping.** The six pn doping levels keep GPDK's 90 nm slab thickness (item 22); the maintainer's answer closes that question. `test_doping_levels_differ_from_core_on_purpose` stays.

### 27. `from_yaml` and gdsfactory issue 5199 (workaround)

`gf.read.from_yaml` takes the caller's current store, builds each instance with `factory(**params)` (each GPDK cell enters a build that binds the store of the technology that owns the cell, GPDK's, since `TECH` exists) and composes in the first store, which holds no realization: `instance ... has no realization`. The issue is open upstream. `gpdk.from_yaml` (`gpdk/_from_yaml.py`) calls the reader inside `gf.build(tech=TECH)` with GPDK's strategies, so one store serves the whole read. `tests/test_samples.py` and `tests/test_lvs_rules.py` use it; `test_from_yaml_without_build_scope_5199` runs the bare reader in a fresh interpreter as a strict xfail, so a fixed upstream reports an XPASS and the helper can go. Under pytest the bare reader succeeded, as it did at the old pin (the process-wide state differs); only a script showed the failure. **waiting for Q1**: is `with gf.build(tech=gpdk.TECH): gf.read.from_yaml(...)` the intended pattern until the fix?

### 28. Routes of `transceiver_rings` at the new pin (Step 14)

Measured at `436d4fa` (`plan-gf10/s19_rings.py`, `r1_routes.py`, `s19_lanes2.py`; fresh store, sample built with `fill=False`, WG layer, against the 9.51 GDS).

- **The pin did not change the numbers.** Before any edit: WG XOR 3 636.9 µm² (20 regions only in 9.51, 54 only in 10), self-overlap 443.44 µm² in 497 regions against 125.51 µm² in 464 regions in 9.51; 33 regions (317.93 µm²) exist only in 10. They are the numbers of item 24.
- **`finish_steps` is still needed.** With it replaced by the identity the sample does not build: `ValueError: the bend radius does not fit the polyline` (the `route_tm` call of the filter bank).
- **The 33 regions are route against route, not route against device.** 32 regions, 317.87 µm², are covered by two routes; the other one is 0.06 µm². 297.7 µm² come from two pairs of the `dpd` bundles of ring 2 and ring 3 (154.5 and 143.2 µm²); 10.7 µm² from the bundles of rings 0 and 1.
- **Cause.** gdsfactory 9 ran the horizontal lanes of a `dpd` bundle at `end_y - end_straight_length - radius`; the bundles of rings 0 and 3 have `end_straight_length=54`, those of rings 1 and 2 have 0. 9.51's lanes: y = 2430 and 2422.5 (rings 1 and 2) and 2376 and 2368.5 (rings 0 and 3). gdsfactory 10 closes a bundle at `end_y - radius` whatever `end_straight_length` says (the same behaviour as for single routes, item 24), so all four bundles ran at 2430 and 2422.5, and ring 3 lay over ring 2 for about 365 µm. A waypoint on the vertical lane does not turn it (the router continues straight), so the sample now adds two steps for those rings: the level `end_y - end_straight_length - radius - 3.75` (the middle of the two lanes, whose pitch is 7.5 µm) and then the x of the end port nearest to the lane. The backbone of 9.51 itself was not available (no 9.51 interpreter in this session); the levels were read from its GDS.
- **Result.** WG XOR 232.0 µm² (9 regions only in 9.51, 15 only in 10); self-overlap 125.57 µm² in 465 regions (9.51: 125.51 in 464; one extra region of 0.06 µm²); route/route overlap 0. The WG area is 228 733.6 µm² against 228 775.3 in 9.51. What is left: the eight short ring-modulator routes (2 µm² each, the `ring_single_pn` slab simplification, accepted) and the `mpd_det` TM route of ring 3 (sample line `route_bundle([ps_tm.ports["o4"]], [mpd_det.ports["o1"]], steps=steps_tm)`: 120.3 µm² only in 9.51 and 78.6 µm² only in 10 near (-557, 2504)), which is not a route/route overlap and is accepted as a divergence. The other layers are as in item 24.
- `pytest tests/test_samples.py -k transceiver`: 4 passed, 1 xfailed (409 s, one run).
- Not done: a per-route comparison with 9.51's `route.backbone` (needs the 9.51 interpreter).

### 29. Tapers (Step 15)

**Not done.** `lvs_pass2` and `sample_transceiver` still do not build their pad routes (strict xfails, unchanged). The maintainer's answer is that tapers come from materializers. What was learned:

- A transition is a component factory in the route's config; it is used only when the spine is straight (`gdsfactory/_routes.py`: "a transition needs a straight spine (corners are deferred)"), and a `@gf.materializer` is shaped `(c, spines, **config)` (`gdsfactory/_materializer.py`). I did not read how a schematic route names a transition or a gpdk materializer; no materializer was written.
- Tried and reverted: a gpdk strategy that places `taper_electrical` on each port whose width differs from `metal3` (10 µm) and routes from the far end of the taper (the pad port is 100 µm wide, the via-stack port 11 µm). The route is then built, but `from_yaml`'s compose step stops with `net "bundle1-pad1,e3-instance1,e1" has incompatible port cross-sections`. So a taper drawn beside the route does not help for a net between ports of different profiles: the transition has to be part of the route's declared config. The samples can do it (`_placement.auto_taper`), because they route from ports they build themselves.
- `layer_transitions` stays as data (item 26; the `WG_ABSTRACT` entry is dropped). **waiting for Q2** (own materializer, or wait for transitions on routes with corners).

## Geometry differences

Compared: the 9.51 baseline build (`build/gf10/baseline-9.51/gds`, 352 cells) against the gdsfactory 10 run (`build/gf10/run-10b/gds`, 362 cells), per layer, flattened, with `klayout.db` (`tools/gf10_port/compare.py`; report `build/gf10/reports/xor-step9.json`). 362 of 362 cells build; 344 are in both runs; 327 have XOR 0.0 µm² on every layer; **17 differ**. 26 names are on one side only (see "Cells that exist on one side only"). 45 cells differ in their ports and 14 in their labels.

Causes were read from the gdsfactory 10 sources in `.venv-gf10` and the 9.51 sources in `.venv-gf951`. "Ours" means a defect in GPDK or its generator; for none of the 17 cells is there anything left to change in `gpdk/`. Areas are XOR areas in µm², largest first.

| # | Cell | XOR (µm², layer) | Cause | Evidence | Action |
|---|---|---|---|---|---|
| 1 | `switch_tree` | 3747.155 (1/0), 3327.0 (47/0), 726.0 (45/0, 49/0), 73.5 (43/0, 44/0) | **Ours, in the 9.51 baseline** | The 9.51 GPDK wrapper drew a `splitter_tree` of plain `mmi1x2` couplers at 500/100 spacing: its baseline settings say `coupler: mmi1x2`, `spacing: [500, 100]`, and 5 ports. gdsfactory 9.51's own `switch_tree` is a `splitter_tree` of `mzi1x2_2x2` with a `straight_heater_metal` arm (`functools.partial` in `components/containers/splitter_tree.py`); the wrapper kept the spacing but lost the partial's `coupler`. gdsfactory 10's cell uses the `mzi1x2_2x2_heater` coupler. Built in `.venv-gf951` with the generic PDK, 9.51's core `switch_tree` has 29 ports and the bounding box (-10, -75.25; 1401, 78.125), the same as the gdsfactory 10 cell, and **XOR against the gdsfactory 10 GDS is 0.0 µm²** on every layer. The 29 against 5 ports (electrical `e1_0_1`... of the mzi couplers, and the shifted index of the `o2_1_*` S-bend ports) are the same cause. | Nothing to fix: the generator now emits the gdsfactory 10 signature. The 9.51 reference is the defect; Step 14 regenerates `switch_tree.gds` (accepted divergence). The wrapper source of 9.51 was not re-read; the diagnosis rests on the baseline settings and the core comparison. |
| 2 | `spiral_racetrack_fixed_length` | 314.508 (1/0) | Changed geometry in gdsfactory 10 (algorithm) | 9.51 `_req_straight_len` samples 100 straight lengths and interpolates linearly (`interp1d`); gdsfactory 10 solves for the straight length on the built spiral (bracketed secant, tolerance 1e-6 µm). Straight length 48.892 against 42.954 µm. The merged waveguide area, divided by the width 0.5 µm, gives about 1047 µm of waveguide for 9.51 and about 1000.03 µm for gdsfactory 10, for `length=1000` (derived from areas 523.588 and 500.017 µm²; the bounding boxes are equal). The `min_radius` default is 10.0 in gdsfactory 10 and `None` (the cross-section radius, also 10) in 9.51: the same value. Ports equal. | Accept; Step 14 regenerates. gdsfactory 10 is the one that meets the requested length. I did not find why 9.51 overshoots by about 47 µm. |
| 3 | `version_stamp` | 209.217 (1/0) | Live clock (both versions) | The text is `datetime.now()` in both 9.51 and gdsfactory 10 (`version_stamp.py`), so two builds never match. Not removed randomness: nothing in the 17 cells is. In `skip_gds` (the tests never compare it). The `version` default changed from `None` to `""` (both false). | None. |
| 4 | `coupler_adiabatic` | 175.978 (1/0) | Changed geometry in gdsfactory 10 | 9.51 places `coupler_straight(length=length2)` with its default gap and two tapers of their default length (not read), and does not use `wg_sep` for the coupling gap (its docstring: `wg_sep` is center to center); the cell is 110 µm long. gdsfactory 10 places `coupler_straight(length=0, gap=wg_sep)` and tapers of `length2` (its docstring: "the tapers span the entire coupling region"), 100 µm long = `length1 + length2 + length3`, with the gaps now edge to edge. Ports move: `o1` (-30, -1) to (-70, -1), `o2` (-30, 1.77) to (-70, 2.5), `o3` (80, 1.77) to (30, 2.5), `o4` (80, -1) to (30, -1). Widths and orientations equal. | Accept; Step 14 regenerates. |
| 5 | `ring_single_pn` | 14 layers, 0.73 to 13.87 each: 41/0 13.869, 40/0 11.780, 1/0 8.283, 25/0 7.906, 23/0 7.754, 3/0 7.739, 21/0 7.609, and 7 more (see the report) | Changed geometry in gdsfactory 10 (documented there as a known divergence) | The docstring of the gdsfactory 10 cell says gdsfactory 9 simplifies the undoped slab with shapely, which gdsfactory 10 cannot reproduce, so it draws the slab simplified by 0.05 µm and "the cell is accepted as `diverges`". Both versions centre the ring on its bounding box (`ring.center = (0, 0)`), so the changed slab moves the whole ring: SLAB90 (3/0) box x from -7.297..7.555 (9.51) to -7.425..7.426, ring ports `gnd` (-2.185, 0.455) to (-2.314, 0.292) and `sig` (6.006, -2.041) to (5.878, -2.203), a shift of (-0.129, -0.163) µm. The bus waveguide (WG y min -5.474) does not move. The merged area per layer differs by at most 0.012 µm², except SLAB90 (182.149 against 180.822). | Accept; Step 14 regenerates. |
| 6 | `straight_heater_doped_strip` | 82.396 (24/0, NPP) | Changed geometry in gdsfactory 10 | 9.51 `gf.path.transition` transitions only the sections the two cross-sections share by name, so the NPP bands exist only between the via stacks (x from -0.2 to 300.2). gdsfactory 10's `taper_cross_section` pairs auxiliary bands "by layer and occurrence", so the 10 µm tapers carry NPP too (x from -10 to 310; 1841.604 against 1924.0 µm², the difference being the two tapers). Not our default: calling the wrapper with `cross_section="strip_heater_doped"` and `cross_section_heater="rib_heater_doped"` (what 9.51 resolved) gives the same per-layer areas as the default call, and 82.396 µm² of XOR against the 9.51 file (scratch script `plan-gf10/w7_build10.py`). Ports equal. | Accept; Step 14 regenerates. The settings differ in text only (`cross_section: None` is resolved inside the cell). |
| 7 | `text_freetype` | 3.031 (1/0) | Changed default | 9.51 draws with its proprietary default font (`PATH.font_ocr`, `OCRmApttf` in the cell name); gdsfactory 10's `font=None` uses a bundled public-domain OCR-A (see the wrapper docstring in `gpdk/cells/texts.py`). Box 4.579 x 5.172 against 4.412 x 5.019 µm; area 14.744 against 13.343 µm². | Accept. GPDK cannot ship the proprietary font. |
| 8 | `ring_double_pn` | 0.212 (3/0), 0.007 (20/0), 0.0057 (21/0), 0.0038 (1/0) | DBU slivers (changed construction) | The arcs are swept in the Rust core, not placed as all-angle instances snapped on the grid. Same bounding boxes; the heater via port `htr_top_sig` moves 1 nm (1.922 to 1.923). The 9.51 cell is already platform dependent: `tests/test_pdk.py:122-129` has a separate macOS reference for it. | Accept as a sliver. Mechanism not traced. |
| 9 | `grating_coupler_rectangular` | 0.22 (1/0) | DBU sliver | The grating ends at x = 164.626 (9.51) and 164.625 (gdsfactory 10): a 1 nm edge over the 220 µm of the 20 teeth. | Accept. |
| 10 | `crossing45` | 0.0664 (1/0) | DBU slivers (changed construction) | 9.51 places four `bezier` references and the crossing at positions snapped to the grid (5 instances); gdsfactory 10 returns one flat cell (0 instances). Mechanism of the 0.07 µm² not traced. | Accept. |
| 11 | `array_polar` | 0.0269 (1/0) | DBU slivers + port correction | 9.51 has 6 top-level instances, gdsfactory 10 has 2. The port list also differs (16 ports, e.g. `o1_2` at (35, 63.301) with orientation 0 in 9.51 and at (12.679, 61.962) with orientation 60 in gdsfactory 10): 9.51 reports the unrotated port of the instance although its box shows the 60 degree rotation; gdsfactory 10 reports the rotated one. | Accept. |
| 12 | `ring_double_bend_coupler` | 0.0135 (1/0) | DBU sliver | Same boxes; areas 36.781 against 36.780. | Accept. |
| 13 | `spiral_inductor` | 0.01 (41/0) | DBU sliver | Area 106913.037 against 106913.035; in `skip_gds`. | Accept. |
| 14 | `coupler_ring_bend` | 0.0088 (1/0) | DBU sliver | Same area to 3 digits (32.074). The cell name field `R` is `None` in 9.51 and `0` in gdsfactory 10 (a changed default; the geometry does not show it). | Accept. |
| 15 | `coupler_bend` | 0.0057 (1/0) | DBU sliver | Areas 18.823 against 18.822; 3 instances against 2. | Accept. |
| 16, 17 | `ring_double_heater`, `ring_single_heater` | 0.0001 (47/0) | DBU slivers | Merged areas equal to 3 digits. | Accept. |

Rows 8 to 17 differ by at most 0.22 µm² per layer, on outlines of the same size; Step 14 decides whether they stay in `skip_gds` or get a new reference.

**Removed randomness:** none. No cell among the 17 differs because gdsfactory 9 drew with a random number; `version_stamp` differs because of the clock.

### The 45 cells with port differences

Port names, positions, orientations and widths are equal except where the table above says otherwise. The rest are port types (what Step 8 mapped). Counted from `xor-step9.json`:

| Count | Change | Cells | Cause |
|---|---|---|---|
| 13 | `vertical_te` / `vertical_tm` to `unspecified` | `add_fiber_array_optical_south_electrical_north` (4 ports), `grating_coupler_dual_pol`, `grating_coupler_elliptical` and its `_arbitrary`, `_lumerical`, `_lumerical_etch70`, `_te`, `_tm`, `_trenches`, `_uniform` variants, `grating_coupler_te`, `grating_coupler_tm`, `grating_coupler_tree` (8 ports) | gdsfactory 10 has three port domains; its grating couplers report `unspecified` for the fibre port (item 11). Open question Q5. |
| 15 | `optical` to `unspecified` | `arrow_junction`, `crossing_etched`, `fiber`, `fiber_array`, `h_junction`, `meander_channel`, `nxn`, `ramp`, `t_junction`, `taper_hecken`, `taper_meander`, `taper_nc_sc`, `taper_parabolic`, `taper_sc_nc`, `ytron_round` | The cell builds its port with a cross-section made without `domain=` (`gf.rect(layer, width)`, e.g. `taper_parabolic`), and gdsfactory 10 defaults that to `unspecified` (the same warning as the 566 `UserWarning`s of "Other consequences"). Read in `taper_parabolic`; the other 14 were not opened. |
| 4 | `electrical` to `unspecified` | `optimal_step`, `resonator_lumped` (`output`), `spiral_inductor`, `via_stack_corner45` | Same mechanism; `resonator_lumped` changes only one of its two ports. Not opened in source. |
| 4 | `optical` to `electrical` | `stacked_transformer`, `symmetric_transformer`, `transmon`, `transmon_circular` | gdsfactory 10 types the metal ports by their layer; 9.51 typed them `optical`. An improvement, not a defect. |
| 1 | `inductor` | 2 ports `optical` to `unspecified` (`P1`, `P2`), 2 `optical` to `electrical` (`o1`, `o2`) | Both mechanisms above. |
| 2 | `electrical` to `pad` | `bump_pad` (4 ports), `bump_pad_grid` (144 ports) | gdsfactory 10 keeps the string `pad` that the cell's `port_type="pad"` default asks for; the 9.51 source has the same default (checked), yet the baseline reports `electrical`. Why 9.51 reported `electrical` was not traced. |
| 1 | `electrical` to `optical` | `spiral_racetrack_heater_doped` (4 heater ports `bot_e1`, `bot_e2`, `top_e1`, `top_e2`) | Looks like a gdsfactory 10 defect (metal heater ports typed `optical`); geometry is equal (XOR 0). Not traced; to report upstream. |
| 4 | geometry | `array_polar`, `coupler_adiabatic`, `ring_single_pn`, `ring_double_pn` | Rows 11, 4, 5 and 8 above. |
| 1 | names | `switch_tree` | Row 1: 4 `o2_1_*` ports missing, 28 extra. |

Nothing here is a GPDK defect, so nothing was changed in `gpdk/`; the choice not to force `vertical_te` back onto the grating couplers is the Step 8 decision (item 11).

### Labels

14 cells have labels only in the gdsfactory 10 run, all on layer (206, 0) (`LABEL_INSTANCE`): `cutback_*` (9 cells), `delay_snake`, `delay_snake2`, `splitter_tree`, `staircase`, `switch_tree`. gdsfactory 10 writes an instance-name label for every reference given an explicit `name=` (`gdsfactory9-to-gdsfactory10.md:228-231`); the label texts (`coupler_0_0`, `A1`, `-1`) are such names. Not checked cell by cell. They do not show in a polygon XOR; Step 14 decides whether to regenerate those references.

### Cells that exist on one side only

**18 names only in gdsfactory 10** (not in the 9.51 baseline, so there is no reference to compare): the 18 listed under item 4 (`bend_s_mode_converter`, `bendu_double`, `coupler_bent_half`, `crossing_arm`, `free_propagation_region_input`, `free_propagation_region_output`, `grating_coupler_dual_pol_unit_cell`, `mzi1x2_2x2_heater`, `polarization_splitter_rotator_bend`, `resistance_meander_net`, `resistance_meander_row`, `straight_double`, `taper_meander_arc`, `taper_meander_section`, `taper_terminator`, `transformer_concentric_secondary`, `via_stack_heater_meander_doped`, `via_stack_heater_ring_pn`). They build.

**8 names only in the 9.51 baseline** (the "container" cells missing from the run): `add_electrical_pads_shortest`, `add_fiber_array`, `add_fiber_single`, `add_pads_bot`, `add_pads_top`, `fanout2x2`, `pack_doe`, `text_klayout`.

- **Why.** The generator reads `get_cells([gf.components])` (item 4), and in gdsfactory 9 these came from `gdsfactory.containers`. In gdsfactory 10 there is no such module. Six are plain functions in `gdsfactory.routing` (`add_fiber_array`, `add_fiber_single`, `add_pads_bot` and `add_pads_top` from `routing/add_pads.py`, `add_electrical_pads_shortest`, `fanout2x2`): not `@gf.cell`, no `tags`, not returned by `get_cells`. `pack_doe` and `text_klayout` have no function of that name in gdsfactory 10 at all (`pack_doe_grid` is registered instead; the other two are the review stubs of Q7).
- **Can they be registered?** The six: yes. A `@gf.cell` whose body returns the routing function's component builds and writes GDS with `GdsfDivergenceWarning` raised, for all six (scratch script `plan-gf10/w9b_containers.py`, default arguments, one run). Two other shapes do not work: calling the function and writing the result directly fails for `add_fiber_array`, `add_fiber_single`, `add_pads_bot`, `add_pads_top` and `fanout2x2` (an anonymous component, as in item 17, or "not in the store"), and placing the result in a cell with `c << fn()` raises `GdsfDivergenceWarning` ("placing an anonymous component"). So the wrapper must `return fn(...)`. It is **not done here**: it needs a generator change (a second source of functions, `gdsfactory.routing`, whose signatures use `Annotated[..., MirrorAdded]`, `PortsFactory` and `Sequence[Step]`), and the output is then a new reference to compare against the 9.51 file (the geometry of these six was not compared). `pack_doe` and `text_klayout` cannot be registered. **waiting for Q7, Q8**
- `add_electrical_pads_top` and `add_electrical_pads_top_dc` are in `SKIP_TEST` (they need a positional component), so they are in neither run.

### Routing strategies under `GdsfDivergenceWarning`

`plan-gf10/step9_routing2.py` runs every strategy of `gpdk.PDK.routing_strategies` once, routing two `straight` cells, with the warning raised. Before: `route_bundle_electrical` raised (`allow_width_mismatch` "is not honored by gdsfactory10's route_bundle"), and `route_bundle_sbend_metal3` raised `KeyError: bend_s has no port "e1"; it has o1, o2` (not a warning). After removing `allow_width_mismatch=True` from `routing_strategies.py` and `port_name="e1"` from `routing_strategies.py` and `tech.py`: 11 of 11 strategies that run pass (`route_bundle` and `route_bundle_all_angle`, unchanged, were served from the store's cache in the second run and passed in the first); `route_astar`, `route_astar_metal3`, `route_bundle_3d` (doroutes) and `route_bundle_playdough` are skipped, the packages are not installed. The strategies were called in the nets form `(component, [(port1, port2)])` of `support_nets`. `route_bundle_all_angle` keeps `bend=`, `straight=`, `separation=`: they are in gdsfactory 10's signature and raise nothing. Two behaviours differ and were not tested for geometry: the electrical strategy no longer checks port widths, and `route_bundle_sbend` has `enforce_port_ordering=False` where 9.51's was `True` (it sorts the ports along the axis). The positional adapter of item 8 is **not** in the code yet; it belongs to the samples and `test_samples` step.

## Other consequences for the plan

- `GdsfDivergenceWarning` is raised for only 1 of 340 core cells built with default arguments (`add_fiber_array_optical_south_electrical_north`, "placing an anonymous component"). 566 `UserWarning`s ("CrossSection created without `domain=`") come from gdsfactory's own code and are not GPDK's.
- `component_sequence` needs a positional argument and raised, as in `tests/test_pdk.py` (`skip_test`).
- Step 7 counts: GPDK has 359 core names to cover (366 in the 9.51 registry minus the 7 hand-written cells); gdsfactory 10 supplies 341 of them.

## Not verified

- Resolving `gdsfactory>=10.0.0rc3,<11` with the git source in `[tool.uv.sources]`, and whether `exclude-newer` filters a git source. I did not run `uv`.
- Whether a Rust toolchain is needed on Windows to build the wheel. The environment I used was already built.
- Whether any gdsfactory 10 code reads `Pdk.layer_transitions` or `Pdk.connectivity` (the probe lists files that mention the names).
- How two project definitions with the same leaf name behave under a bare-name lookup.
- Whether the gdsfactory demo project, which the plan says is almost GPDK, agrees with these findings. I did not read it.
- Everything in doroutes, playdough, gplugins, gflvs, gsim and gdsfactoryplus on gdsfactory 10. None of them is installed in the probe environment.
- Anything that needs the cloud. Step 19 is unchanged: no cloud jobs.

## Questions still open

Q1 (layer map form: answered by evidence, not confirmed); Q2 (`Pdk` shape, `prefix`, `containers`); Q3 (wrappers or direct declarations; item 9 says wrappers work); Q4 (`metadata_for` replacement); Q5 (port types beyond the three domains); Q6 (`layer_transitions`, `connectivity`); Q7 (review stubs `pack_doe`, `text_klayout`); Q8 (`gdsfactory.containers`; where `rotate90`, `add_fiber_array` and the others live); Q10 (`from_yaml` calls strategies positionally while `support_nets` takes `nets`); Q16 (`@gf.model` engine name for SAX). New from the probe: the anonymous top component that cannot write a library cell (item 17).
