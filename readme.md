# iris pipeline v1　ヤオコー
空調設備管理デバイス
各空調機（エアコン）の温度を計測し、空調設備の電力効率向上を目的として、必要に応じてミストを噴射し、銅管温度を低下させるデバイスです。
温度センサから取得した測定値をもとに電磁弁を自動制御し、設定された温度条件に応じてミストの噴射・停止を行います。

※温度センサについて
各空調機に2台のセンサを使用する。
銅管と空気の吸気部分の2か所に配置して温度を測定する。
電磁弁の制御に使用する値はwebアプリ側で切り替えれるようにする。

# 配線（ヤオコー）
旧システム（Cloudflare 版 `/home/iris/iris_new/main.py`）から移植。ユニット A〜H = 旧 AC-01〜AC-08。

## 温度センサ(DS18B20)
1-Wire バス 2 本（`dtoverlay=w1-gpio,gpiopin=4` / `gpiopin=26`）。センサは ID で識別する（[units.py](raspi/config/units.py)）。
- 銅管（配管）センサ 8 個：認識済み
- 吸気口センサ 8 個：ID は登録済みだが 2026-12-05 時点で未認識（旧システムは模擬値で代用していた）
- 外気温センサ：なし

## 電磁弁リレー
| ユニット | 旧ID | GPIO |
|---|---|---|
| A | AC-01 | 17 |
| B | AC-02 | 18 |
| C | AC-03 | 27 |
| D | AC-04 | 22 |
| E | AC-05 | 23 |
| F | AC-06 | 24 |
| G | AC-07 | 25 |
| H | AC-08 | 5 |

HIGH = 開（ミスト噴射）。

## LED / リセット SW
なし。ベイシア版で LED に使う GPIO25 / 27 はヤオコーでは電磁弁のため、
[data_config.py](raspi/config/data_config.py) の `DAEMON_LED_GPIO` / `API_LED_GPIO` を `None` にしている。
**`iris_system.service`（GPIO14 LED / GPIO15 リセット SW）はヤオコーでは登録しないこと。**

# webアプリ
githubPagesをもちいて、ラズパイ側のッデータの受け取りや設定の書き換えなどを行う。APIを使用してユーザーが任意のタイミングでリクエストができるようにする。常時通信は行わない。

# コード
## main
tools,systemを使用して制御を行う。


## tools
・read_temp_sensor.py
read_temp_sensor(GPIO)->list(float)
任意のGPIOの温度センサーの値を取得可能できる数取得し返す。
・write_relay_module.py
write_relay_module(GPIO,bool)->bool()
リレーモジュールのGPIOのHIGH/LOWを切り替える
・write_temp_date.py
write_temp_date()->xlsx
指定の形式で温度データを渡すことでエクセルファイル追加保存する。また、エクセルファイルの新規作成などの関数もある。
・write_log.py
write_log()->txt
各、処理のログなどをすべて時間とともに保存する。
最大1000行までのログを記載し、超える場合は古い記録と入れ替える。

## api
未定

## system
・read_network.py
ネットワーク接続状態を確認する。
・read_api.py
外部アプリからの接続や編集を管理
・read_reset_switch.py
デーモンを終了し、システムを再起動
・read_system.py
OSの状態を管理

## config
・attach_pin.json
各GPIOのピン設定などを名前付けして定義づける。main.pyは起動時にこのファイルから読み込んだPINを使用して制御を行う。また、温度センサーの識別IDも記載。
・date_config.json
データの読み取り間隔などデータの記録に関する定義を保存するファイル。
・process_config.json
各電磁弁の開閉温度の設定、各空調機の制御で銅管温度と吸気温度のどちらを設定しているのかを保存しているファイル。
・config
　githubなどのアカウント関係に紐づく値を管理

# raspi
cd ~/yaoko-pipeline/raspi
git pull
source .venv/bin/activate
pip install -r requirements.txt

## git
cd ~/yaoko-pipeline
git add .
git commit -m "update raspi code"
git push

## デーモン（systemd）

### 初回登録
```bash
sudo cp ~/yaoko-pipeline/raspi/iris_pipeline.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable iris_pipeline
sudo systemctl start iris_pipeline
```

### 状態確認
```bash
sudo systemctl status iris_pipeline
```

### ログ確認
```bash
journalctl -u iris_pipeline -f
```

### 停止 / 起動 / 再起動
```bash
sudo systemctl stop iris_pipeline
sudo systemctl start iris_pipeline
sudo systemctl restart iris_pipeline
```

### 自動起動の無効化
```bash
sudo systemctl disable iris_pipeline
```

### コード更新後の反映手順
```bash
cd ~/yaoko-pipeline
git pull
sudo systemctl restart iris_pipeline
```

## システム監視デーモン（iris_system）

ネットワーク状態 LED と リセット SW を管理する独立デーモン。

### sudo reboot の許可設定（初回のみ）
```bash
sudo visudo
```
以下の行を末尾に追加して保存：
```
iris ALL=(ALL) NOPASSWD: /sbin/reboot
```

### 初回登録
```bash
sudo cp ~/yaoko-pipeline/raspi/iris_system.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable iris_system
sudo systemctl start iris_system
```

### 状態確認 / ログ
```bash
sudo systemctl status iris_system
journalctl -u iris_system -f
```

### 停止 / 起動 / 再起動
```bash
sudo systemctl stop iris_system
sudo systemctl start iris_system
sudo systemctl restart iris_system
```

### コード更新後の反映手順
```bash
cd ~/yaoko-pipeline
git pull
sudo systemctl restart iris_system
```

# webapp
https://kazuyayoshida-clnr.github.io/yaoko-pipeline/

# Tailscale
IPの確認
tailscale ip -4
