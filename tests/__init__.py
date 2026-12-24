"""Test paketi. `python -m unittest discover -s tests -t .` koşusunda testler `tests.test_*` adıyla yüklenir; test dosyaları
ortak hazırlığı `import _yol` ile ve birbirinin yardımcılarını (`from test_karar_istemci import ...`) düz adla alır. Bu
yüzden tests/ klasörü içe aktarma yoluna eklenir (`-s tests` koşusunda zaten eklidir)."""
import sys
from pathlib import Path

_KLASOR = str(Path(__file__).resolve().parent)
if _KLASOR not in sys.path:
    sys.path.insert(0, _KLASOR)
