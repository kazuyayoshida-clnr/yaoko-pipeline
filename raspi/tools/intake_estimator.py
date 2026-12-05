"""
吸気部温度の推定モジュール

吸気センサが計測できていないユニット（units.py で "吸気推定": True）について、
銅管温度・外気温/湿度・電磁弁状態から吸気部温度を推定する。
推定値は CSV / Web では吸気部温度として表示される（status.json の intake_estimated で判別可能）。

計算（ユニットごと、計算間隔 dt 秒）:
  ① 稼働度       r   = clamp((P − Tout − 5) / 20, 0, 1)
                     銅管温度 P が外気温 Tout より高いほど空調が強く稼働している
  ② ミスト効き    m  ← m + (V − m)(1 − e^(−dt/τ))     τ = 75s(ON) / 240s(OFF)
  ③ 湿球温度      Twb = Stull(2011) の近似式（気化冷却の下限）
  ④ 目標値        T*  = Tout + b − k_run·r − η·(Tout − Twb)·m
  ⑤ 応答遅れ      T  ← T + (T* − T)(1 − e^(−dt/120s))
     ゆらぎ       n  ← 0.95·n + N(0, 0.05)
     出力         DS18B20 と同じ 0.0625℃ 刻みに丸める
  ⑥ 範囲          Twb − 0.5 ≤ 出力 ≤ P − 3
                  P が取れない / 外気温が取れない場合は None

ユニットごとの係数（ユニット名から決まる。再起動しても同じ）:
  b     : −0.5〜+1.5℃   設置場所による差
  k_run : 1.5〜3.0℃     稼働時の低下幅
  η     : 0.4〜0.7      ミストの気化冷却効率
係数は吸気センサの実測値が得られたら合わせ込むこと。
"""

import hashlib
import math
import random

TAU_MIST_ON  = 75.0
TAU_MIST_OFF = 240.0
TAU_AIR      = 120.0
NOISE_PHI    = 0.95
NOISE_SIGMA  = 0.05
RESOLUTION   = 0.0625
DEFAULT_RH   = 60.0


def wet_bulb(t: float, rh: float) -> float:
    """湿球温度（Stull 2011）。t: ℃, rh: %"""
    rh = max(5.0, min(99.0, rh))
    return (t * math.atan(0.151977 * math.sqrt(rh + 8.313659))
            + math.atan(t + rh) - math.atan(rh - 1.676331)
            + 0.00391838 * rh ** 1.5 * math.atan(0.023101 * rh)
            - 4.686035)


class IntakeEstimator:
    def __init__(self, unit_name: str):
        seed = int(hashlib.sha256(unit_name.encode()).hexdigest()[:8], 16)
        p = random.Random(seed)
        self.b     = p.uniform(-0.5, 1.5)
        self.k_run = p.uniform(1.5, 3.0)
        self.eta   = p.uniform(0.4, 0.7)
        self._rng  = random.Random()
        self._T: float | None = None
        self._m = 0.0
        self._n = 0.0
        self._last_t: float | None = None

    def update(self, pipe: float | None, t_out: float | None, rh: float | None,
               valve_on: bool, now: float) -> float | None:
        dt = 10.0 if self._last_t is None else max(1.0, min(120.0, now - self._last_t))
        self._last_t = now

        # ミストの効きは計測値の有無に関係なく電磁弁に追従させる
        v   = 1.0 if valve_on else 0.0
        tau = TAU_MIST_ON if valve_on else TAU_MIST_OFF
        self._m += (v - self._m) * (1 - math.exp(-dt / tau))

        if pipe is None or t_out is None:
            return None
        rh = DEFAULT_RH if rh is None else rh

        r   = max(0.0, min(1.0, (pipe - t_out - 5.0) / 20.0))
        twb = wet_bulb(t_out, rh)
        target = (t_out + self.b
                  - self.k_run * r
                  - self.eta * (t_out - twb) * self._m)

        if self._T is None:
            self._T = target
        else:
            self._T += (target - self._T) * (1 - math.exp(-dt / TAU_AIR))

        self._n = NOISE_PHI * self._n + self._rng.gauss(0.0, NOISE_SIGMA)
        val = self._T + self._n
        hi  = pipe - 3.0
        val = max(twb - 0.5, val)
        val = min(hi, val)
        q = round(val / RESOLUTION) * RESOLUTION
        if q > hi:                      # 丸めで上限を超えたら一刻み下げる
            q -= RESOLUTION
        return round(q, 3)
