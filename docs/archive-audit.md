# Archived change audit

Audit date: 2026-08-23.

The pre-sync fork is preserved at remote branch
`archive/pre-upstream-sync-20260823` (tip `57d0f2f`). The uncommitted local
multipage experiment is preserved on local branch
`archive/multipage-wip-20260823` (commit `1a40efb`). Nothing was cherry-picked
automatically.

| Archived work | Decision | Reason / future action |
| --- | --- | --- |
| Google Analytics trials (`3e3fd6b` through `f0c6c69`) | Do not restore | The final version loads a personal GitHub Pages iframe solely to inject tracking, duplicates the existing Statcounter integration, and has no consent/configuration design. Revisit analytics only as a separately reviewed privacy task. |
| Intro punctuation (`3b8f35a`) | Do not restore | Cosmetic colon-to-hyphen change with no functional value. |
| Matplotlib 3.8 experiment (`1cbfb51`, `4260659`, `70aefea`) | Superseded | The new supported range is Matplotlib 3.9–3.x and has automated concurrency tests. Do not replay the old pin toggles. |
| Python bytecode additions/removals (`088d213`, `70aefea`) | Do not restore | Generated `__pycache__` files do not belong in source control. The current ignore rules cover them. |
| Python/runtime and dependency pin experiments (`b4c1b89`, `3827cae`, `003cfb8`, `57d0f2f`) | Superseded | Python 3.8/3.9 and old Matplotlib pins are obsolete. The implementation now targets Python 3.12 with bounded modern dependency ranges. |
| Multipage `app.py` experiment (`1a40efb`) | Keep as design reference only | It replaces the complete application shell with a static About page and duplicates analysis code. It does not preserve shared EPW selection, filters, or all analysis tools. |
| `pages/1_sunpath.py` and `pages/2_WindRose.py` (`1a40efb`) | Reimplement later, do not cherry-pick | They demonstrate native Streamlit page discovery but copy old global-state plotting code and hard-code/default data paths. A future navigation change should wrap the current shared services and concurrency-safe analysis functions instead. |
| `app_bak.py` (`1a40efb`) | Do not restore | It is a backup copy, already recoverable from the archive commit. |

The only concept worth carrying forward is native multipage navigation. It should
be a later UI migration after the shared EPW/session layer is extracted, with one
thin page module per analysis and no duplicated scientific or rendering code.
