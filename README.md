# Anno Mod Build

Build and package Anno 1800 and Anno 117 mods with native annomod tools.

```yaml
- uses: actions/checkout@v4
- uses: jakobharder/anno-mod-build@v1
```

With neither `mods` nor `shared` set, the action packages normal mods from `mods/`
and shared mods from `shared/`. If neither folder exists, it uses `**/modinfo.json`
and packages all matches as normal mods. Unmatched groups are skipped.

Subfolders containing `modinfo.json` or `modinfo.jsonc` are copied in full into
their parent's package, without separate packages or release notes. Root build
rules are unchanged; building nested mods is not supported.

| Input | Default | Purpose |
| --- | --- | --- |
| `mods` | Auto-discovered | Normal-mod folder, metadata file, or native glob. |
| `shared` | Auto-discovered | Shared-mod folder, metadata file, or native glob. |
| `package` | `true` | Create release ZIPs and validate release notes; set to `false` to build only. |
| `output` | `out` | Built mods and optional ZIPs. |
| `version` | Reviewed tools pin | Optional exact annomod release override. |

Setting either input disables automatic discovery; only explicit selections are built.
Keep internal bundled components outside those selections, e.g. in `sub/` when using
`mods/` and `shared/`. Either selection may match no mods; that group skips successfully.
Selecting the same mod in both groups fails before
building. Missing literal paths, malformed globs, and build failures fail the step.
`package` accepts only `true` or `false`, never a filename template.

After all selected mods build successfully, the action runs `annomod check` on
the output directory, using each mod's game metadata. This validates metadata,
asset GUID registrations and ownership, XML and includes for both ordinary and
package builds. Check failures fail the action. If neither selection matches any
mods, the check is skipped. Patch execution checks require game data and are
skipped here.

Normal packages use `{name}-{version}.zip`; shared packages use `{id}.zip`.
Keep shared ModIDs stable to preserve predictable download URLs. The version in
normal ZIP names comes from each mod's metadata, independently of the Git tag.

Packaging requires `README.md` beside each selected modinfo and a nonempty
chapter matching its `Version`, such as `## 1.2.3` or `### v1.2.3` under
`## Changes`. Ordinary builds do not require release notes. Bundled components
are not packaged or release-checked separately unless explicitly selected.

The action sets up Python 3.12, installs and verifies native annomod, rdm4 and
annotex tools in the runner temporary directory, and adds them to PATH. Windows
x64, Linux x64 and macOS arm64 bundles are supported. Outputs `path` and `version`
identify the installed tools directory and semantic version.

## Version policy

Action releases are independent of annomod releases. `tools.lock.json` pins
annomod to **v3.2.2**; the action never downloads an implicit latest version.
That exact release must provide the native tools bundles and checksums in
[jakobharder/anno-mod-loader](https://github.com/jakobharder/anno-mod-loader/releases).

`@v1` tracks tested compatible action releases, which may update the reviewed
tools pin. For reproducible builds, pin an exact action version or commit and,
if needed, set `version` to an exact tools release tag. Converter updates may
change output bytes, so increment mod versions when releasing changed packages.
Custom naming and advanced build options remain available through the native CLI.

Use [anno-modio-upload](https://github.com/jakobharder/anno-modio-upload) to upload
existing GitHub release ZIPs when a release becomes stable.

## Development

```sh
python -m unittest discover -s tests -p '*_test.py'
```

CI runs the tests on Windows, Linux and macOS. Test changes and a tools-pin update
before publishing a new exact action release and moving the compatible `v1` tag.
