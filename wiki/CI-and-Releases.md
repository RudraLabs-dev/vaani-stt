# CI and Releases

Three GitHub Actions workflows run on this repository.

| Workflow | File | Runs when | Does |
|---|---|---|---|
| **Tests** | `.github/workflows/tests.yml` | Every pull request; manual run; the start of every release | Builds the package and tests it. Never releases anything |
| **Release** | `.github/workflows/release.yml` | App code changes on `main`; manual run | Runs the tests for a new version, and releases it after approval |
| **Wiki** | `.github/workflows/wiki.yml` | Anything in `wiki/` changes on `main`; manual run | Publishes `wiki/` to this wiki |

So in the **Actions** list, a run called *Tests: …* belongs to a pull request, and only *New release from
main* is a release.

## Tests and Release workflows

### When it runs

| Event | Paths | Result |
|---|---|---|
| Push to `main` | `vaani/**`, `scripts/**`, `pyproject.toml` | Build → test → **approval** → **GitHub release** → **PyPI**, **Ubuntu PPA** and **Fedora COPR** |
| Pull request | all | **Tests** only: build → test, no release |
| Manual (Actions → Release → Run workflow) | | On `main`: a full release, with approval. On other branches: nothing |
| Manual (Actions → Tests → Run workflow) | | Build → test only, on any branch |

Changes to anything else (`README.md`, `docs/`, `wiki/`, `tests/`, `debian/`, `fedora/` alone) do not
create a release. To push a code change without releasing, put `[skip ci]` in the message of the
merge commit (not in a commit of the pull request, which could then not be merged).

### Jobs

The first seven are the Tests workflow, which a release runs first. The others are only in a release.

1. **Build**: chooses the version (below), builds the sdist and wheel with it, and checks them
   with `twine check`.
2. **Code checks**: `ruff`, `mypy` and `shellcheck`, as on [Development](Development#checks).
3. **Test**, on Python 3.10, 3.12 and 3.14: installs that wheel with all extras,
   `libespeak-ng1` and the libraries Qt needs, restores the models from the Actions cache (downloading them the first
   time), then runs the whole test suite, including the end-to-end tests. One test checks that
   `vaani --version` prints the number of the new release.
4. **Install on a new Ubuntu**, on 22.04, 24.04 and 26.04: `.github/scripts/fresh_install.sh`
   installs the wheel with pipx in an empty container, runs `vaani install`, and starts the app on
   X11 and on Wayland. It fails if `vaani install` misses a system package that Vaani needs
   (the list is in `vaani/osdeps.py`), or does not say what to do when `sudo` is refused.
5. **Ubuntu packages**, for 22.04, 24.04 and 26.04: one job makes the source packages. For each
   Ubuntu version, another builds the package from them the way Launchpad does, in an empty
   container and without a network, and checks it with `lintian`. Then
   `fresh_install.sh` installs it with apt in another empty container, starts the app, turns a
   recording into text, runs the test suite with the Python packages of Ubuntu, and checks that
   removing the package leaves nothing behind.
6. **Fedora packages**, for 44 and 45: `fedora/build-source.sh` makes the source package,
   `build_fedora_package.sh` builds the package from it in an empty Fedora container without a
   network, and `fresh_install.sh` tests it like the Ubuntu one. The packages are attached to the run
   as `fedora-44-package` and `fedora-45-package`. How the package is made: [`fedora/README.md`](https://github.com/RudraLabs-dev/vaani-stt/blob/main/fedora/README.md).
7. **All tests passed**: succeeds only if the build and all these jobs did. This is the check
   that `main` requires (below).
8. **Check that releases need approval**: stops the run if the environment `release` has no
   required reviewers (below).
9. **GitHub release**: waits for approval, then creates the tag `vX.Y.Z` on the tested commit and a release named
   *Vaani X.Y.Z* with the wheel and sdist attached. Release notes are generated from the
   commits and pull requests since the previous release.
10. **Publish to PyPI**: uploads the same wheel and sdist (setup below). The approval of the
    GitHub release covers this too.
11. **Send to the Ubuntu PPA**: waits for the same approval and for the GitHub release, then signs
    the source packages of job 5 and uploads them to Launchpad (setup below). If this fails, GitHub and PyPI
    still have the release.
12. **Build on Fedora COPR**: waits for the same approval and for the GitHub release. Then it has COPR
    build the package from the new tag, and waits up to an hour for the result (setup below).

Only one release runs at a time, so two quick pushes never get the same version. A run that
waits for approval counts as running: the next push waits until you approve or reject it. If
more pushes follow, only the newest one waits, and its release contains all of them.

### Approving a release

The names of the jobs show the version, for example *Release v0.1.7 on GitHub*. The name of the
run itself cannot: GitHub fixes it at the start, before the version is chosen.

When the tests have passed, GitHub tells the reviewers. Open the run under **Actions**, then
**Review deployments** → `release` → **Approve and deploy** or **Reject**. After a rejection
nothing is released, no tag is created, and the next release gets the same number.

Set this up once, as an administrator of the repository:

1. **Settings → Environments → New environment**, named exactly `release`.
2. Tick **Required reviewers**, add who may approve (up to six; one approval is enough) and
   click **Save protection rules**.
3. Leave **Prevent self-review** off if the same person merges and approves.
4. Untick **Allow administrators to bypass configured protection rules**, so nobody skips it.

Until this is done, the run fails after the tests and releases nothing. Then choose
**Re-run failed jobs** on the page of that run.

### Protection of `main`

The ruleset `Protect-main` (**Settings → Rules → Rulesets**) blocks deleting `main` and force
pushes, and accepts changes only through a pull request with a green **All tests passed**.
Require only that check: GitHub matches checks by their exact name, and the names of the test
jobs contain the version in a release.

### How the version is chosen

The starting point is `minimum_version` in `pyproject.toml`. `.github/scripts/next_version.py` compares it with the existing `vX.Y.Z`
tags:

| `minimum_version` | Existing releases | Next release |
|---|---|---|
| 0.1.0 | none | **0.1.0** |
| 0.1.0 | v0.1.0 | **0.1.1** |
| 0.1.0 | v0.1.0 … v0.1.5 | **0.1.6** |
| 0.2.0 | v0.1.0 … v0.1.6 | **0.2.0** |
| 0.1.0 | v0.2.3 | ✘ fails: raise `minimum_version` first |

So every code change on `main` becomes the next **patch** release automatically. For a new
**minor** or **major** version, raise `minimum_version` (for example to `0.2.0`) in your change.

The number itself is not in any file: the tags hold it, and
[setuptools-scm](https://setuptools-scm.readthedocs.io/) puts it into the package when that is
built. `vaani --version` prints:

| Installed from | Example |
|---|---|
| A released package, or the source on a release tag | `Vaani 0.1.4` |
| The source some commits after a release | `Vaani 0.1.4+g1a2b3c4d5` (the last release and the commit) |
| The source with uncommitted changes | `Vaani 0.1.4+g1a2b3c4d5.d20270115` (also the date) |
| A copy of the source without git and tags | `Vaani 0+unknown` |

Try it locally:

```bash
python3 .github/scripts/next_version.py        # prints the next version, changes nothing
```

### PyPI publishing

This is switched on since v0.1.5. Publishing uses PyPI **Trusted Publishing**, so no API token is stored in GitHub.
This is how it was set up:

1. On [pypi.org](https://pypi.org/manage/account/publishing/), add a *pending publisher*:
   project `vaani-stt`, owner `RudraLabs-dev`, repository `vaani-stt`, workflow
   `release.yml`, environment `pypi`.
2. In the GitHub repository: **Settings → Environments → New environment** named `pypi`.
   It needs no reviewers: this job runs only after the release was approved.
3. **Settings → Secrets and variables → Actions → Variables → New repository variable**:
   `PYPI_PUBLISH` = `true`. It must be a repository variable, not a secret or a variable of an
   environment. Without it the job is skipped; delete it to switch publishing off.

A version number can be uploaded to PyPI only once,
even if it is deleted later.

### Ubuntu PPA

[`ppa:rudralabs/stable`](https://launchpad.net/~rudralabs/+archive/ubuntu/stable) belongs to the
Launchpad team *Rudra Labs*. Launchpad accepts only signed source packages, and builds the `.deb`
from them itself. That takes a while after the upload: the state is on the page of the PPA under
**View package details**, and Launchpad mails the owner of the key if it rejects a package.

| File | Does |
|---|---|
| `debian/` | Describes the package. `debian/README.source` says what is in it and why |
| `debian/wheels/<series>.txt` | The ready-made Python packages for one Ubuntu series, with checksums. Each file here gives one source package |
| `.github/scripts/build_ubuntu_package.sh` | Builds the package from its source package, and checks it |
| `.github/scripts/upload_to_ppa.sh` | Signs the source packages and uploads them. Tries again if Launchpad refuses an upload, and skips a version that the PPA already has |

The environment `release` holds two secrets: `PPA_GPG_PRIVATE_KEY`, a signing key made only for
this, and `PPA_GPG_PASSPHRASE`, its password. Only the upload step of an approved release sees
them. To replace the key, add the new one on Launchpad, change both secrets, and then remove the
old one on Launchpad.

If only the packaging was wrong, the same version of Vaani can be uploaded again by hand with a
higher package number: `debian/build-source.sh 0.1.8 dist/deb 2` makes `0.1.8-0ppa2`.

### Fedora COPR

The project [`rudralabs/stable`](https://copr.fedorainfracloud.org/coprs/rudralabs/stable/) belongs to the
Fedora account *rudralabs*. COPR gets the sources itself, builds the `.rpm` for each Fedora release and
signs it. So GitHub sends nothing but the number of the version.

| File | Does |
|---|---|
| `fedora/` | Describes the package. `fedora/README.md` says what is in it and why |
| `fedora/copr-sources.sh` | Runs on COPR, and gets the sources of the version |
| `.github/scripts/build_on_copr.sh` | Starts the build, and fails if COPR does not build that version. Skips a version that COPR already has |

COPR can have a queue of several hours. If the build still waits after an hour, the job ends with a warning and
the address of the build, and COPR goes on by itself. Look there later whether it worked.

This is how it was set up:

1. On COPR: **New Project** named `stable`, with the chroots `fedora-44-x86_64` and `fedora-45-x86_64`.
   Internet access during builds stays off.
2. **Packages → New package → Custom**: name `vaani-stt`, the text of `fedora/copr-sources.sh` as the script,
   `git-core curl python3-pip rpm-build bsdtar` as its build dependencies, and `sources` as the result directory.
   Tick **Auto-rebuild**, which lets the webhook start builds. COPR keeps its own copy of the script: after a
   change in the repository, change it there too.
3. **Settings → Integrations** shows the address of the *custom webhook*. With `vaani-stt/` at its end, it is the
   secret `COPR_WEBHOOK` of the environment `release`. Who knows it can start a build of a version that is
   already released, and nothing else. **Generate a new webhook** there replaces it.

For a new Fedora release, add its Python to `fedora/` (`fedora/README.md`) and to the jobs in `tests.yml`,
and then its chroot to the project.

If only the packaging was wrong, correct it on `main`, and have the same version built again by hand:
`COPR_WEBHOOK=… .github/scripts/build_on_copr.sh 0.1.12 2` makes `0.1.12-2`.

### When a release fails

- **Tests or build failed:** nothing was released. Fix the problem and push again.
- **"Check that releases need approval" failed:** set up the environment `release` (above),
  then re-run the failed jobs.
- **The GitHub release failed:** re-run the failed jobs from the run's page.
- **PyPI failed after the GitHub release:** re-run only the failed *Publish to PyPI* job.
  Do not push a new commit just to retry: that would create the next version instead.
- **The PPA upload failed:** re-run only that job. If Launchpad's server refused the upload, wait a
  while first: the script has already tried five times. The job asks for approval again, and sends
  only what is missing.
- **Launchpad rejected the package or could not build it:** the mail or the build log on the page
  of the PPA says why. Fix `debian/`, and upload a higher package number (above).
- **The build on COPR failed:** the job links to it, and the build log there says why. If COPR had a problem,
  re-run only that job. If the packaging is wrong, fix `fedora/` and build a higher package number (above).

## Wiki workflow

The wiki is written in the **`wiki/` folder of the main repository** and reviewed like
code. When a change to `wiki/` reaches `main`, the workflow clones this wiki, replaces its
pages with the contents of `wiki/`, and pushes the result as *github-actions[bot]*.

> **Edits made in the wiki's web editor are overwritten** by the next run. Always edit the
> files in `wiki/`.

### Writing pages

| Rule | Example |
|---|---|
| The file name is the page name, with `-` for spaces | `wiki/Getting-Started.md` → *Getting Started* |
| `Home.md` is the start page | |
| `_Sidebar.md` and `_Footer.md` appear on every page | |
| Link to a page by its file name without `.md` | `[Getting Started](Getting-Started)` |
| Link to a section with `#` and the heading in lower case, with `-` for spaces | `[Typing](Settings#typing)` |
| Keep the folder flat | GitHub wikis link pages by name, not by folder |

Add every new page to `_Sidebar.md`. Mermaid diagrams in ```` ```mermaid ```` blocks are
rendered.

### Running it by hand

Actions → **Wiki** → **Run workflow**. Use this after someone edited the wiki in the browser,
to put the `wiki/` version back.

## Notes

- **SHA-256 repository.** This repository and its wiki use SHA-256 object IDs, which GitHub
  supports as a preview. The workflows use `actions/checkout@v7`; versions before 6.0.3
  cannot check out SHA-256 repositories. Third-party actions that run Git themselves may
  need checking before you add them.
- **Permissions.** Both workflows use the built-in `GITHUB_TOKEN`. The release job gets
  `contents: write` to create tags and releases, and the wiki job gets it to push to the wiki.
  The approval check gets only `actions: read`, the PyPI job only `id-token: write`, and the PPA and
  COPR jobs can only read.
- **Linting** is not part of CI yet. `ruff check` reports findings on the current code with
  its default rules, which should be fixed before it becomes a required step.
