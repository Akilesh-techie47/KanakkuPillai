# Third-Party Notices

Yuva Inventory System v3.3 bundles or depends on the following third-party
software components. Each is used under its respective open-source license.

---

## Runtime Dependencies (bundled in the installer)

| Component | Version | License | Copyright |
|---|---|---|---|
| CustomTkinter | 6.0.0 | MIT | © 2023 Tom Schimansky |
| pandas | 3.0.5 | BSD-3-Clause | © 2008-2011, AQR Capital Management; © 2008-2014, Lambda Foundry; © 2010-2024, The pandas Development Team |
| numpy | 2.5.2 | BSD-3-Clause | © 2005-2025, NumPy Developers |
| matplotlib | 3.11.1 | Matplotlib License (PSF-derived) | © 2012-2025, Matplotlib Development Team |
| Pillow | 12.3.0 | MIT-CMU | © 1995-2011, Secret Labs AB; © 2010-2025, Jeffrey A. Clark |
| openpyxl | 3.1.5 | MIT | © 2010 openpyxl |
| reportlab | 5.0.1 | BSD | © 2000-2025, ReportLab Europe Ltd. |
| bcrypt | 5.0.0 | Apache-2.0 | © 2013 pyca/cryptography |
| tzdata | 2026.3 | Apache-2.0 | © 2017 by Arthur David Olson |
| darkdetect | 0.8.0 | BSD-3-Clause | © 2020 Alberto Shout |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause | © Donald Stufft and individual contributors |
| fonttools | 4.63.0 | MIT | © 2016 by Olivier Bertin |
| kiwisolver | 1.5.0 | BSD | © 2015,16 Brecht Machiels |
| cycler | 0.12.1 | BSD | © 2015 matplotlib developers |
| contourpy | 1.3.3 | BSD-3-Clause | © 2020, Ian Thomas |
| pyparsing | 3.3.2 | MIT | © 2023 Paul McGuire |
| python-dateutil | 2.9.0.post0 | Apache-2.0 OR BSD-3-Clause | © 2003-2017, Gustavo Niemeyer; © 2012-2025, Paul Ganssle |
| tzlocal | 5.4.4 | MIT | © 2018 Lennart Regebro |
| six | 1.17.0 | MIT | © 2010-2024, Gregory P. Smith |
| et-xmlfile | 2.0.0 | MIT | © 2024, Eli Schwenn |
| setuptools | 84.0.0 | MIT | © Jason R. Coombs and contributors |

## Bundled Non-Python Components

| Component | License | Notes |
|---|---|---|
| Tcl/Tk | Tcl/Tk License (BSD-style) | Python standard-library GUI backend |
| DejaVu Fonts | Bitstream Vera / DejaVu License | Bundled with matplotlib |
| STIX Fonts | SIL OFL 1.1 | Bundled with matplotlib |
| Python 3.13 Runtime | PSF-2.0 | CPython interpreter |

## Build-Time Dependency (NOT redistributed)

| Component | Version | License | Notes |
|---|---|---|---|
| PyInstaller | 6.22.2 | GPL-2.0-or-later (with linking exception) | Build tool only; not bundled in the installer or shipped to customers |

---

All components listed above are used under permissive open-source licenses
that permit commercial distribution. No GPL/AGPL runtime dependency is
included in the shipped application.

This file should be distributed alongside the application and made available
in Settings → About.
