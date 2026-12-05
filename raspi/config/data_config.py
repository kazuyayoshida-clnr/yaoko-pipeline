CONTROL_INTERVAL      = 10      # センサ・制御周期（秒）         本番: 10
CONFIG_POLL_INTERVAL  = 10     # GitHub設定確認間隔（秒）        本番: 10
RECORD_INTERVAL       = 60     # CSV記録間隔（秒）               本番: 60
STATUS_PUSH_INTERVAL  = 10     # status.json GitHub更新間隔（秒）本番: 10
DATA_PUSH_INTERVAL    = 3600   # CSV git push間隔（秒）          本番: 3600

# 状態表示 LED の GPIO（None = 使わない）
# ヤオコーでは GPIO25 / GPIO27 が電磁弁（AC-07 / AC-03）のため LED は無効。
# ベイシア版の値: DAEMON_LED_GPIO = 25, API_LED_GPIO = 27
DAEMON_LED_GPIO = None
API_LED_GPIO    = None
