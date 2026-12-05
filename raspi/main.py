import RPi.GPIO as GPIO  # type: ignore
import json
import os
import socket
import threading
import time
import traceback
from datetime import datetime, timezone, timedelta
from config.units import UNITS
from config.data_config import (
    CONTROL_INTERVAL, CONFIG_POLL_INTERVAL, RECORD_INTERVAL,
    STATUS_PUSH_INTERVAL, DATA_PUSH_INTERVAL,
    DAEMON_LED_GPIO, API_LED_GPIO,
)
from tools.read_temp_sensor import read_temp_sensor
from tools.intake_estimator import IntakeEstimator
from tools.fetch_weather import get_weather
from config.data_config import AIR_TEMP_SOURCE
from tools.write_relay_module import write_relay_module
from tools.write_csv import append_csv
from tools.fetch_process_config import fetch_process_config
from tools.push_status_json import push_status_json
from tools import git_push_data as data_push

_PROCESS_CONFIG_PATH = os.path.join(os.path.dirname(__file__), "config/process_config.json")
_DATA_DIR            = os.path.join(os.path.dirname(__file__), "../data")


_applied_version: int       = 0
_pending_config:  dict | None = None
_api_led_stop:    threading.Event | None = None
_JST              = timezone(timedelta(hours=9))
_started_at:      str = datetime.now(_JST).isoformat(timespec="seconds")
_csv_last_record: str | None = None


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}")


# ---------------------------------------------------------------------------
# API LED（GPIO27）点滅制御
# ---------------------------------------------------------------------------

def _blink_worker(stop_event: threading.Event):
    """別スレッドで API_LED を 0.3秒周期で点滅させる。"""
    while not stop_event.is_set():
        GPIO.output(API_LED_GPIO, True)
        stop_event.wait(0.3)
        GPIO.output(API_LED_GPIO, False)
        stop_event.wait(0.3)
    GPIO.output(API_LED_GPIO, False)


def start_api_led():
    global _api_led_stop
    if API_LED_GPIO is None or _api_led_stop is not None:
        return
    _api_led_stop = threading.Event()
    threading.Thread(target=_blink_worker, args=(_api_led_stop,), daemon=True).start()


def stop_api_led():
    global _api_led_stop
    if _api_led_stop is None:
        return
    _api_led_stop.set()
    _api_led_stop = None


# ---------------------------------------------------------------------------
# config 適用
# ---------------------------------------------------------------------------

def _apply_units_config(config: dict, apply_manual: bool = True):
    """
    config dict の内容を UNITS に適用する。
    モード変更時はリレーを安全にOFF（Desired State → Actual State の橋渡し）。

    Args:
        config:       process_config.json の内容
        apply_manual: False の場合、手動モードでも relay を ON しない（起動時用）
    """
    global _applied_version
    for unit_name, unit in UNITS.items():
        if unit_name not in config.get("units", {}):
            continue
        cfg      = config["units"][unit_name]
        new_mode = cfg["mode"]
        old_mode = unit["mode"]

        # モードが変わるときは先にリレーをOFF
        if old_mode is not None and old_mode != new_mode:
            write_relay_module(unit["relay_gpio"], False)
            unit["relay_state"] = False
            log(f"  {UNITS[unit_name].get('csv_name') or unit_name} モード変更 ({old_mode}→{new_mode}) 強制OFF")

        unit["label"]          = cfg.get("label", unit_name)
        unit["temp_on"]        = cfg["temp_on"]
        unit["temp_off"]       = cfg["temp_off"]
        unit["mode"]           = cfg["mode"]
        unit["manual_command"] = cfg["manual_command"]
        unit["control_sensor"] = cfg.get("control_sensor", "銅管部温度")

        # 手動モード: manual_command を即時適用
        if new_mode == "manual":
            state = (cfg["manual_command"] == "ON") and apply_manual
            write_relay_module(unit["relay_gpio"], state)
            unit["relay_state"] = state
            cmd_str = "ON" if state else "OFF"
            log(f"  {UNITS[unit_name].get('csv_name') or unit_name} 手動コマンド適用: {cmd_str}")

    _applied_version = config.get("version", _applied_version)
    log(f"config v{_applied_version} 適用完了")


def load_process_config():
    """
    起動時: 設定を読み込み、手動コマンドも含めて適用する。

    以前は起動時に手動コマンドを適用せず常にOFFにしていたが、config の version が
    変わらない限り再適用されないため、停電・再起動後に「Web上は手動ON / 実機はOFF」の
    食い違いが続いた（2026-11-12 停電後〜12-05）。
    GitHub 上の最新 config を優先し、取得できなければローカルの process_config.json を使う。
    """
    config = fetch_process_config()
    source = "GitHub"
    if config is None:
        with open(_PROCESS_CONFIG_PATH, encoding="utf-8") as f:
            config = json.load(f)
        source = "ローカル"
    log(f"起動時 config ({source}) v{config.get('version')} を適用")
    _apply_units_config(config, apply_manual=True)


def check_and_apply_config():
    """GitHub から設定を取得し、バージョンが新しければ pending_config にセットする。"""
    global _pending_config
    new_config = fetch_process_config()
    if new_config is None:
        return
    if new_config.get("version", 0) > _applied_version:
        _pending_config = new_config
        log(f"新しいconfig検知 v{new_config['version']} → 次の制御サイクルで適用")


# ---------------------------------------------------------------------------
# GPIO
# ---------------------------------------------------------------------------

def cleanup():
    stop_api_led()
    for pin in (DAEMON_LED_GPIO, API_LED_GPIO):
        if pin is None:
            continue
        try:
            GPIO.output(pin, False)
        except RuntimeError:
            pass
    GPIO.cleanup()
    log("GPIO クリーンアップ完了")


def setup():
    cleanup()
    GPIO.setmode(GPIO.BCM)
    if API_LED_GPIO is not None:
        GPIO.setup(API_LED_GPIO, GPIO.OUT, initial=GPIO.LOW)
    if DAEMON_LED_GPIO is not None:
        GPIO.setup(DAEMON_LED_GPIO, GPIO.OUT, initial=GPIO.LOW)
        GPIO.output(DAEMON_LED_GPIO, True)
    # 全リレーを OFF で初期化してから設定を適用する
    # （自動モードのユニットは閾値を超えるまで書き込まれず、起動直後のピン状態が不定になるため）
    for unit in UNITS.values():
        write_relay_module(unit["relay_gpio"], False)
        unit["relay_state"] = False
    log("GPIO セットアップ完了（全リレー OFF）")
    load_process_config()


# ---------------------------------------------------------------------------
# センサ・制御
# ---------------------------------------------------------------------------

_estimators = {name: IntakeEstimator(name) for name, u in UNITS.items() if u.get("吸気推定")}


def temp_sensor() -> list[dict]:
    log("----温度センサ----")
    results = []
    t_out, rh = (get_weather() if AIR_TEMP_SOURCE == "open-meteo" or _estimators
                 else (None, None))
    if AIR_TEMP_SOURCE == "open-meteo":
        UNITS["G"]["気温"] = t_out   # CSV / status.json は G の "気温" を外気温として扱う
    for unit_name, unit in UNITS.items():
        for r in read_temp_sensor(unit["sensors"]):
            if r["role"] == "吸気部温度" and unit_name in _estimators:
                continue
            if r["role"] == "気温" and AIR_TEMP_SOURCE == "open-meteo":
                continue
            unit[r["role"]] = r["temp"]
            temp_str = f"{r['temp']:.3f} C" if r["temp"] is not None else "読み取り失敗"
            log(f"  {UNITS[unit_name].get('csv_name') or unit_name}  {r['name']:12s}  {r['role']}  {temp_str}")
            results.append(r)
        if unit_name in _estimators:
            unit["吸気部温度"] = _estimators[unit_name].update(
                unit.get("銅管部温度"), t_out, rh, unit["relay_state"], time.time())
    return results


def control_units():
    """自動モードは温度閾値で制御。手動モードは pending_config 適用時に処理済みのためスキップ。"""
    log("----電磁弁 制御----")
    for unit_name, unit in UNITS.items():
        if unit["mode"] != "auto":
            log(f"  {UNITS[unit_name].get('csv_name') or unit_name} 手動操作")
            continue

        sensor = unit.get("control_sensor", "銅管部温度")
        # "気温" は sensor_G1 が計測した外気温。ユニット G の値を全ユニットで共有する。
        temp   = UNITS["G"].get("気温") if sensor == "気温" else unit.get(sensor)
        temp_on  = unit["temp_on"]
        temp_off = unit["temp_off"]

        if temp is None or temp_on is None or temp_off is None:
            log(f"  {UNITS[unit_name].get('csv_name') or unit_name} データ不足のためスキップ")
            continue

        if temp >= temp_on and not unit["relay_state"]:
            if write_relay_module(unit["relay_gpio"], True):
                unit["relay_state"] = True
            log(f"  {UNITS[unit_name].get('csv_name') or unit_name} ON  ({sensor} {temp:.3f}C >= {temp_on}C)")
        elif temp <= temp_off and unit["relay_state"]:
            if write_relay_module(unit["relay_gpio"], False):
                unit["relay_state"] = False
            log(f"  {UNITS[unit_name].get('csv_name') or unit_name} OFF ({sensor} {temp:.3f}C <= {temp_off}C)")
        else:
            log(f"  {UNITS[unit_name].get('csv_name') or unit_name} 保持 ({sensor} {temp:.3f}C, relay={'ON' if unit['relay_state'] else 'OFF'})")


def record_csv():
    global _csv_last_record
    try:
        now = append_csv(UNITS, _DATA_DIR)
        _csv_last_record = now.astimezone(_JST).isoformat(timespec="seconds")
        log("CSV 記録完了")
    except Exception as e:
        # CSV 書き込み失敗で制御ループごと落ちないようにする（status.json で検知可能）
        log(f"CSV 記録失敗: {e}")


def _device_info() -> dict:
    """status.json に載せる稼働状況（Web アプリでの異常表示に使う）。"""
    return {
        "started_at":         _started_at,
        "csv_last_record_at": _csv_last_record,
        "data_push":          dict(data_push.last_result),
    }


# ---------------------------------------------------------------------------
# systemd ウォッチドッグ
#   iris_pipeline.service の WatchdogSec 以内に WATCHDOG=1 が届かないと systemd が再起動する。
#   制御サイクル（センサ読取・電磁弁制御）が完了するたびに通知するので、
#   プログラムが固まった・制御が失敗し続ける場合は自動で再起動される。
# ---------------------------------------------------------------------------

def _sd_notify(msg: str):
    addr = os.environ.get("NOTIFY_SOCKET")
    if not addr:
        return
    if addr.startswith("@"):
        addr = "\0" + addr[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.sendto(msg.encode(), addr)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# メインループ
# ---------------------------------------------------------------------------

def main():
    global _pending_config
    setup()

    last_control     = 0.0
    last_config_poll = 0.0
    last_record      = 0.0
    last_status_push = 0.0
    last_data_push   = 0.0

    try:
        while True:
          try:
            now = time.time()

            # ① センサ・制御（CONTROL_INTERVAL）
            if now - last_control >= CONTROL_INTERVAL:
                last_control = now
                temp_sensor()
                control_units()
                # 制御サイクル完了後に pending config を安全に適用
                if _pending_config is not None:
                    _apply_units_config(_pending_config)
                    _pending_config = None
                _sd_notify("WATCHDOG=1")

            # ② GitHub 設定確認（CONFIG_POLL_INTERVAL）
            if now - last_config_poll >= CONFIG_POLL_INTERVAL:
                last_config_poll = now
                start_api_led()
                try:
                    check_and_apply_config()
                finally:
                    stop_api_led()

            # ③ CSV 記録（RECORD_INTERVAL）
            if now - last_record >= RECORD_INTERVAL:
                last_record = now
                record_csv()

            # ④ status.json 更新（STATUS_PUSH_INTERVAL）
            if now - last_status_push >= STATUS_PUSH_INTERVAL and data_push.is_running():
                pass  # CSV push 中は見送る（リモートが進むと push が拒否されるため）
            elif now - last_status_push >= STATUS_PUSH_INTERVAL:
                last_status_push = now
                log("----status push----")
                start_api_led()
                try:
                    push_status_json(UNITS, _applied_version, _device_info())
                finally:
                    stop_api_led()

            # ⑤ CSV git push（DATA_PUSH_INTERVAL）
            #    fetch に時間がかかっても制御を止めないよう別スレッドで実行する
            if now - last_data_push >= DATA_PUSH_INTERVAL:
                last_data_push = now
                log("----git push (background)----")
                data_push.git_push_data_async()

            time.sleep(0.1)
          except KeyboardInterrupt:
            raise
          except Exception:
            # 1回の失敗でプログラムごと落ちない（再起動のたびに電磁弁が OFF になるのを防ぐ）。
            # 制御サイクルが失敗し続けると WATCHDOG 通知が止まり、systemd が再起動する。
            log("メインループでエラー:\n" + traceback.format_exc())
            time.sleep(1)

    except KeyboardInterrupt:
        log("停止しました")
    finally:
        cleanup()


if __name__ == "__main__":
    main()
