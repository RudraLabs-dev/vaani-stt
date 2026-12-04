# CI and Releases

Two GitHub Actions workflows run on this repository.

| Workflow | File | Runs when | Does |
|---|---|---|---|
| **Release** | `.github/workflows/release.yml` | App code changes on `main`; pull requests; manual run | Tests, builds, and releases a new version |
| **Wiki** | `.github/workflows/wiki.yml` | Anything in `wiki/` changes on `main`; manual run | Publishes `wiki/` to this wiki |

## Release workflow

### When it runs

| Event | Paths | Result |
|---|---|---|
| Push to `main` | `vaani/**`, `scripts/**`, `pyproject.toml` | Test → build → **GitHub release** → PyPI (when switched on) |
| Pull request | the same, plus `tests/**`, the workflow and its script | Test → build only, no release |
| Manual (Actions → Release → Run workflow) | | On `main`: a full release. On other branches: test and build only |

Changes to anything else (`README.md`, `docs/`, `wiki/`, `tests/` alone) do not create a
release. To push a code change without releasing, put `[skip ci]` in the commit message.

### Jobs

1. **Test**, on Python 3.10, 3.12 and 3.14: installs Vaani with all extras and `libespeak-ng1`,
   restores the models from the Actions cache (downloading them the first time), then runs
   the whole test suite, including the end-to-end tests.
2. **Build**: chooses the version (below), builds the sdist and wheel, and checks them with
   `twine check`.
3. **GitHub release**: creates the tag `vX.Y.Z` on the tested commit and a release named
   *Vaani X.Y.Z* with the wheel and sdist attached. Release notes are generated from the
   commits and pull requests since the previous release.
4. **Publish to PyPI**: only when switched on (below).

Only one release runs at a time, so two quick pushes never get the same version.

### How the version is chosen

The starting point is `__version__` in `vaani/__init__.py`. `pyproject.toml` reads the
version from there. `.github/scripts/next_version.py` compares it with the existing `vX.Y.Z`
tags:

| `__version__` | Existing releases | Next release |
|---|---|---|
| 0.1.0 | none | **0.1.0** |
| 0.1.0 | v0.1.0 | **0.1.1** |
| 0.1.0 | v0.1.0 … v0.1.5 | **0.1.6** |
| 0.2.0 | v0.1.0 … v0.1.6 | **0.2.0** |
| 0.1.0 | v0.2.3 | ✘ fails: raise `__version__` first |

So every code change on `main` becomes the next **patch** release automatically. For a new
**minor** or **major** version, raise `__version__` (for example to `0.2.0`) in your change.

CI writes the chosen number into `vaani/__init__.py` only inside the build, so the wheel
reports it (`vaani --version`). That change is not committed: in the repository,
`__version__` stays the base of the current series, and the tags hold the released numbers.

Try it locally:

```bash
python3 .github/scripts/next_version.py        # prints the next version, changes nothing
```

### Switching on PyPI publishing

Publishing uses PyPI **Trusted Publishing**, so no API token is stored in GitHub.

1. On [pypi.org](https://pypi.org/manage/account/publishing/), add a *pending publisher*:
   project `vaani-stt`, owner `RudraLabs-dev`, repository `vaani-stt`, workflow
   `release.yml`, environment `pypi`.
2. In the GitHub repository: **Settings → Environments → New environment** named `pypi`.
   Optionally add required reviewers, so each upload waits for approval.
3. **Settings → Secrets and variables → Actions → Variables → New repository variable**:
   `PYPI_PUBLISH` = `true`.

From the next release on, the *Publish to PyPI* job uploads the same wheel and sdist that
are attached to the GitHub release. A version number can be uploaded to PyPI only once,
even if it is deleted later.

### When a release fails

- **Tests or build failed:** nothing was released. Fix the problem and push again.
- **The GitHub release failed:** re-run the failed jobs from the run's page.
- **PyPI failed after the GitHub release:** re-run only the failed *Publish to PyPI* job.
  Do not push a new commit just to retry: that would create the next version instead.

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
  The PyPI job gets only `id-token: write`.
- **Linting** is not part of CI yet. `ruff check` reports findings on the current code with
  its default rules, which should be fixed before it becomes a required step.
