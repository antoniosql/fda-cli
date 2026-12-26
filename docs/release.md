# Verify a release of fda-cli

The distribution and the console command are both named `fda-cli`. The import
and the wheel filename use `fda_cli`. Use Python 3.11 or later. Building and
checking the distributions does not require Fabric or publishing credentials.

## Build from the repository root

Use a development environment with the project installed. Keep the version in
`pyproject.toml`, `src/fda_cli/__init__.py`, the editable entry in `uv.lock`,
the installation instructions and the changelog in sync. The lockfile is for
development. Installing a wheel requires only Python and pip.

```powershell
python -m pip install build twine
$version = (python -c "import tomllib,pathlib; print(tomllib.loads(pathlib.Path('pyproject.toml').read_text('utf8'))['project']['version'])")
$dest = "dist/$version"
python -m build --outdir $dest
$wheel = "$dest/fda_cli-$version-py3-none-any.whl"
$source = "$dest/fda_cli-$version.tar.gz"
python -m twine check --strict $wheel $source
Get-FileHash -Algorithm SHA256 -LiteralPath $wheel,$source
python -m zipfile -l $wheel
python -m tarfile -l $source
```

The default build creates the source archive first and builds the wheel from
that archive. Inspect both listings. The wheel must contain the three starter
templates. Reject any build containing a private `.env`, real credentials,
local results, baselines, caches or unrelated files. Only synthetic examples
and fixtures belong in the source distribution.

## Test the installed command

In a new virtual environment outside the repository, install the exact wheel
using its full path. Run `python -m pip check`, `fda-cli --version` and the
[starter walkthrough](../README.md#start-a-project-from-the-installed-cli).
Run `init` twice on the same directory. The second call should exit 2 and
leave all three files unchanged. Verify that `fda-cli report out/results.json`
reproduces the saved report. Record first sign-in time separately when a
session already exists. See the [lab procedure](live-validation.md#local-client).

Run the [development checks](../AGENTS.md#commands) and verify the
[release checklist](../openspec/changes/add-core-evaluation/tasks.md#6-release).
Record the interpreter, package version, checksums and test results. Keep
answers and identity details out of shared reports.

## Publication

Check the name against the [PyPI index](https://pypi.org/simple/fda-cli/).
A missing entry does not reserve the name. Use an authorised publishing
credential outside the project. Upload only the two verified archives for the
intended version. Avoid wildcards over `dist/`, which may contain older builds.

After uploading the candidate, install that exact version from PyPI in a new
environment and repeat the checks. Resolve the outstanding verification items
before preparing the stable version. Rebuild and verify both stable distributions
with their final metadata and repeat the installation check after publication.
