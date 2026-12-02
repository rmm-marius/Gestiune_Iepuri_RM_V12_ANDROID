# Gestiune Iepuri RM V12 Android

Aceasta este versiunea Android completa pregatita pornind din baza CLEAN V11.8.

Schimbari de stabilitate Android:
- pachete Python explicite prin __init__.py;
- startup fara import global openpyxl/reportlab;
- SQLAlchemy ramane dependenta de startup;
- Excel si PDF sunt incarcate numai la folosirea functiei;
- crash handler de startup afiseaza eroarea si incearca sa o salveze;
- fonturile DejaVuSans si DejaVuSans-Bold sunt incluse;
- workflow unic GitHub Actions pentru arm64 / PySide6 6.12.0.

Pentru build: incarca continutul acestui folder in repository si ruleaza workflow-ul
"Build Android V12 Full Application arm64" manual din GitHub Actions.
