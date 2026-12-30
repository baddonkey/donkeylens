---
name: release-donkeylens
description: "Cut a new release: bump version, then publish the installers built by CI"
disable-model-invocation: true
argument-hint: "new version, e.g. 0.2.0"
---
Cut a new release of DonkeyLens.

## Inputs

The user has provided (or will confirm) a release target: **$ARGUMENTS**

Accepted values:
- `patch`, `minor`, `major` (auto-increment from current `__version__`)
- explicit version `x.y.z`
- explicit triplet `major minor patch`

## Steps

1. **Verify working tree is clean**
   - Run `git status --short`. If there are uncommitted changes, ask the user to commit or stash first.

2. **Prepare release PR (Windows)**
   - Run the PR-prep stage with the provided release target:
     - `python scripts/release_windows.py $ARGUMENTS --stage prepare-pr`
   - This stage bumps version metadata, commits, pushes the current branch, and opens/reuses a PR to `main`.
   - It must not run on `main`.

3. **Stop and wait for merge**
   - Tell the user to merge the PR through the normal review process.
   - Do not push `main` directly.

4. **Publish after merge**
   - Reuse the installers that the `Native Packages` workflow built for the release PR.
     Check them first; this publishes nothing:
     - `python scripts/release_all.py <resolved-version> --pr <PR number>`
   - After the user approves going live, publish:
     - `python scripts/release_all.py <resolved-version> --pr <PR number> --publish`
   - The videos linked in the README are copied from the latest release. If the user has
     a new version of one, add `--video <path>` to both commands, once per file.
   - The version must be explicit (`x.y.z`), not `patch/minor/major`.
   - If artifacts are missing, expired, or do not match, follow
     [Native Installer Builds](../../../docs/continuous-integration.md#native-installer-builds).

5. **Summary**
   - Confirm PR URL, merged state, pushed tag, release URL, and uploaded artifacts.
