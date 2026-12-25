# Vendored build inputs

Unmodified upstream files used by tests and release builds, so that those jobs
do not depend on third-party servers being reachable.

- `vec1/`: source of the SQLite Vec1 extension (commit
  `803d64f73ba09b9a0ea338b5c621493ac857d1e3`) and the two headers it needs from
  the SQLite 3.51.1 amalgamation. `scripts/build_vec1.py` checks their SHA-256
  digests before every build; update both together.
- `licenses/`: license texts that upstream packages do not ship themselves,
  stored as `<component>/<version>/<file>`.

After a dependency update, a build downloads any text missing for the new version
and prints a warning naming the path and URL. Add that file here, unmodified, and
delete the folder of the old version.
