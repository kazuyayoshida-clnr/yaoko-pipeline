import os

_W1_BASE = "/sys/bus/w1/devices"


def _read_sysfs(device_id: str) -> float | None:
    path = os.path.join(_W1_BASE, device_id, "w1_slave")

    if not os.path.exists(path):
        return None

    try:
        with open(path) as f:
            lines = f.readlines()
        if not lines[0].strip().endswith("YES"):
            return None
        temp = float(lines[1].strip().split("t=")[1]) / 1000.0
        # DS18B20 のエラー値（85.0 = 電源投入直後/通信不良、-127 = 読み取り失敗）は捨てる
        if temp in (85.0, -127.0):
            return None
        return temp
    except (IndexError, ValueError, OSError):
        # OSError: センサの抜け・通信不良で読み取り中にエラーになる場合（制御ループを落とさない）
        return None


def read_temp_sensor(sensors: list[dict]) -> list[dict]:
    """
    センサリストの温度を取得する。

    Args:
        sensors: units.py の UNITS[unit]["sensors"] の値

    Returns:
        [{"id": "28-xxx", "name": "sensor_A1", "role": "copper", "temp": 38.25}, ...]
        温度取得失敗時は temp が None になる。
    """
    return [
        {
            "id":   s["id"],
            "name": s["name"],
            "role": s["role"],
            "temp": _read_sysfs(s["id"])
        }
        for s in sensors
    ]
