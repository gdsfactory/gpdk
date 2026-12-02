# uv.lock is intentionally not committed; CI regenerates it at install time.
UV_LOCK_UNTRACKED := 1

install:
	uv venv --python 3.12
	uv sync --extra docs --extra dev

dev: install
	curl -sf https://raw.githubusercontent.com/doplaydo/pdk-ci-workflow-public/main/templates/.pre-commit-config.yaml -o .pre-commit-config.yaml
	uv run pre-commit clean
	uv run pre-commit install

test:
	uv run pytest -s tests

# gfpex is optional and not locked; --no-sync keeps the gfpex / kfnetlist installed by hand.
test-pex:
	uv run --no-sync python -c "import gfpex.gfpex"  # fail here, not skip in pytest, if gfpex or a dependency is missing
	uv run --no-sync pytest tests/test_pex_gpdk.py -v

test-notebooks:
	@fail=0; \
	for notebook in $$(find notebooks -name "*.ipynb" | sort); do \
		case "$$notebook" in \
			*inverter_design_tutorial*) \
				echo "Skipping $$notebook (committed outputs; needs ngspice, gfpex and the gdsfactory-drc runner)"; continue;; \
			*hfss_*|*hfss-*|*matlab_*|*matlab-*|*_meep*|*meep_*) \
				echo "Skipping $$notebook (needs tools unavailable in CI)"; continue;; \
			*30_mzi*) \
				echo "Skipping $$notebook (needs tidy3d, which pins filelock<4 against the repo security floor)"; continue;; \
			esac; \
		echo "Executing $$notebook"; \
		uv run jupyter nbconvert --to notebook --execute "$$notebook" \
			--output-dir "$${TMPDIR:-/tmp}/gpdk-notebooks" \
			--ExecutePreprocessor.timeout=600 || fail=1; \
	done; \
	test "$$fail" -eq 0

test-force:
	uv run pytest -s tests --update-gds-refs --force-regen

cells-check:
	uv run python .github/generate_cells.py --check

cells-regen:
	uv run python .github/generate_cells.py --write

docs:
	uv run python .github/write_cells.py
	# committed outputs: running it needs ngspice, gfpex and the gdsfactory-drc runner (see the notebook)
	uv run --extra docs jupyter nbconvert --to markdown --embed-images notebooks/inverter_design_tutorial.ipynb --output-dir docs
	cp CHANGELOG.md docs/changelog.md
	cp README.md docs/index.md
	uv run --extra docs zensical build -f docs/zensical.toml

build:
	rm -rf dist
	uv build

update-pre:
	pre-commit autoupdate

export-index:
	@:

.PHONY: install dev test test-pex test-force test-notebooks cells-check cells-regen docs build update-pre
