# Linux execution component

The source snapshot comes from [wmww/tawc](https://github.com/wmww/tawc/tree/dbbb0028b95c229b61c32f65f5d3138e68b210e1/tawcroot). See `inputs.lock` for the revision, selected paths, production binary checksum and each input hash. The snapshot includes the upstream MIT notice. No upstream files have been patched. Only the production ARM64 Make target is part of this build. The independent test contracts live in `tests/`.

For an update, export the same paths from a reviewed commit to a temporary directory, copy its notice, compare source, update the manifest, and repeat the offline build and device checks. Document local fixes and their regression cases separately. Preserve the previous workspace format until the new version has passed restore and reopen tests.
