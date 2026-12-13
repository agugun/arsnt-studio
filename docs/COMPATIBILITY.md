# Read-only preview compatibility

Studio and ARSNT Core have separate versions. This matrix records the scope verified for Studio 0.1.0.dev0.

| Component | Verified scope |
| --- | --- |
| Native desktop | Ubuntu 26.04.1 LTS x86-64, GNOME Wayland, CPython 3.12.13 and PySide6 6.12.1. Tested with public SPE1 and SPE9. |
| Automated Qt suite | Linux offscreen CI on Python 3.11 and 3.12. Native Windows, macOS, WSLg and other desktop sessions are unverified. |
| ARSNT Core | 1.1.0 release, commit `215df661ded4fd048a40a24331542bb1048c085e`, SQLite schema 24 and database metadata `schema_by = '1.1.0'`. Studio rejects other schema and metadata values. |
| Optional Core CLI actions | `arsnt 1.1.0` package or clean `v1.1.0` release-tag CLI on PATH. Studio checks paths and migration markers before starting `data show` or `data check`. |
| SQLite runtimes | Studio used Python SQLite 3.50.4 for its read-only board. The installed Core CLI used SQLite 3.54.1 for its commands. |
| Package format | Python source distribution and pure-Python wheel. PySide6, ARSNT Core and other programs are supplied separately. |

Keep the workspace on a local filesystem in the same Linux environment as Core. SQLite WAL reads can need access to the database's `-wal` and `-shm` sidecars or permission to create them in the same directory. A lock that prevents a board read marks the current observation stale. A Core inbox check that cannot acquire its write lock reports **Unknown**. [SQLite WAL behavior](https://sqlite.org/wal.html#readonly)

The board and manual data results are observations of the selected study. Opening an artifact hands the file to the selected system application. External viewers can load network resources embedded in HTML, so open trusted output. The continuation prompt stays on the clipboard until the user pastes it.

## Distribution and licenses

- Studio declares GPL-3.0-or-later in its metadata and includes the license in both archives. Keep the license and corresponding Studio source available when distributing the wheel. [Studio license](../LICENSE)
- The Python interpreter is installed separately and covered by the Python Software Foundation license and accompanying notices. The local Studio wheel also leaves Qt for Python to its upstream wheels. The resolved PySide6 6.12.1 installation included Essentials, Addons, PDF, WebEngine and Shiboken. The Qt packages retain their own license choices and third-party notices. If packaging a bundled installer later, review the actual Qt modules, platform plugins, embedded third-party code and required source and notices for that bundle. [Python license](https://docs.python.org/3.12/license.html), [Qt for Python licensing](https://doc.qt.io/qtforpython-6/commercial/index.html), [Qt redistribution obligations](https://www.qt.io/development/open-source-lgpl-obligations)
- The SPE1 and SPE9 decks used for verification came from OPM. Those deck headers identify ODbL 1.0 and the Database Contents License. The Studio archives contain synthetic test definitions and no SPE decks, reports, run files, or study databases. [OPM test data](https://github.com/OPM/opm-tests), [OPM data licensing](https://opm-project.org/?page_id=559)
