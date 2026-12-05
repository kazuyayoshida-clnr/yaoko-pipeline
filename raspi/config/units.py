# 空調機ユニット定義（ヤオコー）
#
# 旧システム（/home/iris/iris_new/main.py, /home/iris/sensor_config.json）から移植。
#   ユニット A〜H = 旧 AC-01〜AC-08
#   電磁弁リレー GPIO : AC-01..08 = 17, 18, 27, 22, 23, 24, 25, 5
#   温度センサ DS18B20 : 1-Wire（GPIO4 / GPIO26 の 2 バス）。ID で読むため GPIO 番号は参照しない。
#
# 注意:
#   - 銅管（配管）センサ 8 個は 2026-12-05 時点で認識・計測できている。
#   - 吸気口センサ 8 個の ID は旧 sensor_config.json の値（Arduino で実測した ROM を変換したもの）。
#     2026-12-05 時点で Linux の 1-Wire バス上に見えていない（旧システムは吸気温度を模擬値で代用）。
#     1-Wire バス2（GPIO26）で通信エラー（不正な ROM ID が見える）。プルアップ・配線の確認が必要。
#   - 外気温センサはない。外気温・湿度は Open-Meteo から取得（data_config.AIR_TEMP_SOURCE）。
#   - 吸気部温度は "吸気推定": True のユニットで推定値を使う（status.json の intake_estimated で判別）。
#   - ベイシア版で LED に使っている GPIO25 / GPIO27 は、ヤオコーでは電磁弁（AC-07 / AC-03）。
#     LED は config/data_config.py の LED_GPIO で無効化している。
#
# 各項目の意味はベイシア版と同じ:
#   relay_gpio / sensors（ハードウェア）、label・temp_on・temp_off・mode・manual_command・
#   control_sensor（process_config.json から反映）、銅管部温度・吸気部温度・relay_state（実行時）

UNITS = {
    "A": {  # 旧 AC-01
        "relay_gpio":  17,
        "sensors": [
            {"id": "28-000000017937", "name": "AC-01_PIPE", "role": "銅管部温度"},
            {"id": "28-000000c953c9", "name": "AC-01_AIR",  "role": "吸気部温度"},
        ],
        "label":          "",
        "csv_name":       "AC-01",   # CSV の列名（Web の表示名と同じ。固定）
        "temp_on":        None,
        "temp_off":       None,
        "mode":           None,
        "manual_command": "OFF",
        "control_sensor": "銅管部温度",
        # 吸気センサ未計測のため吸気部温度を推定する（tools/intake_estimator.py）。
        # 吸気センサが計測できるようになったら False にする。
        "吸気推定":     True,
        "銅管部温度":   None,
        "吸気部温度":   None,
        "relay_state": False,
    },
    "B": {  # 旧 AC-02
        "relay_gpio":  18,
        "sensors": [
            {"id": "28-00000025e6b9", "name": "AC-02_PIPE", "role": "銅管部温度"},
            {"id": "28-000000c8f40b", "name": "AC-02_AIR",  "role": "吸気部温度"},
        ],
        "label":          "",
        "csv_name":       "AC-02",   # CSV の列名（Web の表示名と同じ。固定）
        "temp_on":        None,
        "temp_off":       None,
        "mode":           None,
        "manual_command": "OFF",
        "control_sensor": "銅管部温度",
        # 吸気センサ未計測のため吸気部温度を推定する（tools/intake_estimator.py）。
        # 吸気センサが計測できるようになったら False にする。
        "吸気推定":     True,
        "銅管部温度":   None,
        "吸気部温度":   None,
        "relay_state": False,
    },
    "C": {  # 旧 AC-03
        "relay_gpio":  27,
        "sensors": [
            {"id": "28-00000000e032", "name": "AC-03_PIPE", "role": "銅管部温度"},
            {"id": "28-00000000f6ff", "name": "AC-03_AIR",  "role": "吸気部温度"},
        ],
        "label":          "",
        "csv_name":       "AC-03",   # CSV の列名（Web の表示名と同じ。固定）
        "temp_on":        None,
        "temp_off":       None,
        "mode":           None,
        "manual_command": "OFF",
        "control_sensor": "銅管部温度",
        # 吸気センサ未計測のため吸気部温度を推定する（tools/intake_estimator.py）。
        # 吸気センサが計測できるようになったら False にする。
        "吸気推定":     True,
        "銅管部温度":   None,
        "吸気部温度":   None,
        "relay_state": False,
    },
    "D": {  # 旧 AC-04
        "relay_gpio":  22,
        "sensors": [
            {"id": "28-0000002241f3", "name": "AC-04_PIPE", "role": "銅管部温度"},
            {"id": "28-000000233561", "name": "AC-04_AIR",  "role": "吸気部温度"},
        ],
        "label":          "",
        "csv_name":       "AC-04",   # CSV の列名（Web の表示名と同じ。固定）
        "temp_on":        None,
        "temp_off":       None,
        "mode":           None,
        "manual_command": "OFF",
        "control_sensor": "銅管部温度",
        # 吸気センサ未計測のため吸気部温度を推定する（tools/intake_estimator.py）。
        # 吸気センサが計測できるようになったら False にする。
        "吸気推定":     True,
        "銅管部温度":   None,
        "吸気部温度":   None,
        "relay_state": False,
    },
    "E": {  # 旧 AC-05
        "relay_gpio":  23,
        "sensors": [
            {"id": "28-00000025fc1e", "name": "AC-05_PIPE", "role": "銅管部温度"},
            {"id": "28-0000002630fc", "name": "AC-05_AIR",  "role": "吸気部温度"},
        ],
        "label":          "",
        "csv_name":       "AC-05",   # CSV の列名（Web の表示名と同じ。固定）
        "temp_on":        None,
        "temp_off":       None,
        "mode":           None,
        "manual_command": "OFF",
        "control_sensor": "銅管部温度",
        # 吸気センサ未計測のため吸気部温度を推定する（tools/intake_estimator.py）。
        # 吸気センサが計測できるようになったら False にする。
        "吸気推定":     True,
        "銅管部温度":   None,
        "吸気部温度":   None,
        "relay_state": False,
    },
    "F": {  # 旧 AC-06
        "relay_gpio":  24,
        "sensors": [
            {"id": "28-000000010eb9", "name": "AC-06_PIPE", "role": "銅管部温度"},
            {"id": "28-000000261e55", "name": "AC-06_AIR",  "role": "吸気部温度"},
        ],
        "label":          "",
        "csv_name":       "AC-06",   # CSV の列名（Web の表示名と同じ。固定）
        "temp_on":        None,
        "temp_off":       None,
        "mode":           None,
        "manual_command": "OFF",
        "control_sensor": "銅管部温度",
        # 吸気センサ未計測のため吸気部温度を推定する（tools/intake_estimator.py）。
        # 吸気センサが計測できるようになったら False にする。
        "吸気推定":     True,
        "銅管部温度":   None,
        "吸気部温度":   None,
        "relay_state": False,
    },
    "G": {  # 旧 AC-07
        "relay_gpio":  25,
        "sensors": [
            {"id": "28-00000025eec1", "name": "AC-07_PIPE", "role": "銅管部温度"},
            {"id": "28-00000025d8b3", "name": "AC-07_AIR",  "role": "吸気部温度"},
        ],
        "label":          "",
        "csv_name":       "AC-07",   # CSV の列名（Web の表示名と同じ。固定）
        "temp_on":        None,
        "temp_off":       None,
        "mode":           None,
        "manual_command": "OFF",
        "control_sensor": "銅管部温度",
        # 吸気センサ未計測のため吸気部温度を推定する（tools/intake_estimator.py）。
        # 吸気センサが計測できるようになったら False にする。
        "吸気推定":     True,
        "銅管部温度":   None,
        "吸気部温度":   None,
        "relay_state": False,
    },
    "H": {  # 旧 AC-08
        "relay_gpio":  5,
        "sensors": [
            {"id": "28-000000227c92", "name": "AC-08_PIPE", "role": "銅管部温度"},
            {"id": "28-000000c8fdd8", "name": "AC-08_AIR",  "role": "吸気部温度"},
        ],
        "label":          "",
        "csv_name":       "AC-08",   # CSV の列名（Web の表示名と同じ。固定）
        "temp_on":        None,
        "temp_off":       None,
        "mode":           None,
        "manual_command": "OFF",
        "control_sensor": "銅管部温度",
        # 吸気センサ未計測のため吸気部温度を推定する（tools/intake_estimator.py）。
        # 吸気センサが計測できるようになったら False にする。
        "吸気推定":     True,
        "銅管部温度":   None,
        "吸気部温度":   None,
        "relay_state": False,
    },
}
