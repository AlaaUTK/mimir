"""
Uygulamanın tek teslim sürümü (app/version.py).

Sürüm değiştirilirken aynı numara şu yerlerde de güncellenir; `tests/test_surum.py` hepsinin
aynı olduğunu denetler:
  - run.bat (pencere başlığı ve açılış yazısı),
  - app/static/index.html (yan menü altı ve `?v=` önbellek parametreleri).
"""

APP_VERSION = "1.0.0"
