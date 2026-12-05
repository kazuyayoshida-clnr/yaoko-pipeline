"""
外気温・湿度を Open-Meteo から取得するモジュール（APIキー不要）。
https://open-meteo.com/  … 15分ごとの現在値。取得は CACHE_SEC ごとに1回。
取得失敗時は直前の値を返す（それも無ければ None）。
"""

import json
import time
import urllib.request

from config.data_config import SITE_LATITUDE, SITE_LONGITUDE

CACHE_SEC    = 900
HTTP_TIMEOUT = 10

_cache: dict = {"t": None, "rh": None, "fetched": 0.0}


def get_weather() -> tuple[float | None, float | None]:
    """Returns: (外気温℃, 相対湿度%)"""
    if time.time() - _cache["fetched"] < CACHE_SEC and _cache["t"] is not None:
        return _cache["t"], _cache["rh"]
    url = ("https://api.open-meteo.com/v1/forecast"
           f"?latitude={SITE_LATITUDE}&longitude={SITE_LONGITUDE}"
           "&current=temperature_2m,relative_humidity_2m&timezone=Asia%2FTokyo")
    try:
        with urllib.request.urlopen(url, timeout=HTTP_TIMEOUT) as res:
            cur = json.loads(res.read())["current"]
        _cache.update(t=float(cur["temperature_2m"]),
                      rh=float(cur["relative_humidity_2m"]),
                      fetched=time.time())
    except Exception as e:
        print(f"[weather] 取得失敗: {e}")
        _cache["fetched"] = time.time() - CACHE_SEC + 60  # 1分後に再試行
    return _cache["t"], _cache["rh"]
