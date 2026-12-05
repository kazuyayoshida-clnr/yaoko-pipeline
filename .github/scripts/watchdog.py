"""
ラズパイ稼働監視（GitHub Actions から実行。Pi の状態に依存しない外部からの見張り）

異常を見つけたら
  1. GitHub Issue を作成（記録用。ラベル pipeline-alert）
  2. メールで通知（Gmail SMTP。Secrets が設定されている場合のみ・無料）
正常に戻ったら Issue をクローズし、復旧メールを送る。
異常が続いている間のメールは 6 時間に1回まで。

環境変数（ワークフローで設定）:
  REPO            owner/repo
  SITE_NAME       メール件名に入れる現場名
  PAGE_URL        Web ページの URL
  PI_DIR          Pi 上のリポジトリのパス（対処手順の表示用）
  EXPECT_PIPE     銅管センサが付いているユニット（例 "ABCD"）
  EXPECT_INTAKE   吸気センサが付いているユニット（推定値のユニットは含めない）
  RUN_URL         この実行のログ URL
  TEST_MAIL       "true" なら異常が無くてもテストメールを送る
Secrets（未設定ならメールは送らず Issue のみ）:
  MAIL_USERNAME   送信に使う Gmail アドレス
  MAIL_PASSWORD   その Gmail のアプリパスワード（16 文字）
  MAIL_TO         送信先（省略時は MAIL_USERNAME。カンマ区切りで複数可）
"""

import base64
import json
import os
import smtplib
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText

JST = timezone(timedelta(hours=9))
REPO = os.environ["REPO"]
SITE = os.environ.get("SITE_NAME", REPO)
LABEL = "pipeline-alert"

CSV_STALE_H = 3          # CSV が GitHub に上がっていない（時間）
STATUS_STALE_M = 15      # status.json が更新されていない（分）＝ Pi 停止・通信断
RECORD_STALE_M = 15      # CSV 記録が止まっている（分）
PUSH_FAIL_N = 3          # CSV 送信の連続失敗回数
CONFIG_LAG_M = 30        # Web で変えた設定が Pi に反映されない（分）
REMIND_SEC = 6 * 3600    # 異常継続中の再通知間隔
RECHECK_SEC = 90         # センサ欠測などは一時的なことがあるので、この秒数後に再確認する


def now():
    return datetime.now(JST)


def fmt(t):
    return t.astimezone(JST).strftime("%Y-%m-%d %H:%M")


def parse(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def gh(*args, check=True):
    for i in range(3):
        r = subprocess.run(["gh", *args], capture_output=True, text=True)
        if r.returncode == 0 or not check:
            return r.stdout.strip()
        time.sleep(5 * (i + 1))
    raise RuntimeError(f"gh {' '.join(args)}: {r.stderr.strip()}")


def get_json_file(path):
    content = gh("api", f"repos/{REPO}/contents/{path}", "--jq", ".content")
    return json.loads(base64.b64decode(content))


def last_commit(path):
    t = gh("api", f"repos/{REPO}/commits?path={path}&per_page=1",
           "--jq", ".[0].commit.committer.date // empty")
    return parse(t) if t else None


# ---------------------------------------------------------------- チェック
def check_transient(status, config):
    """センサ欠測・外気温・リレー状態。一時的な揺らぎがあるので2回連続で異常なら確定"""
    p = []
    units = status.get("units", {})
    for u in os.environ.get("EXPECT_PIPE", ""):
        if units.get(u, {}).get("temperature") is None:
            p.append(f"{label(config, u)} の銅管温度が読めていません（センサ・配線の確認）")
    for u in os.environ.get("EXPECT_INTAKE", ""):
        if units.get(u, {}).get("intake_temperature") is None:
            p.append(f"{label(config, u)} の吸気温度が読めていません（センサ・配線の確認）")
    if "air_temperature" in status and status["air_temperature"] is None:
        p.append("外気温が取得できていません")
    if status.get("device", {}).get("applied_config_version") == config.get("version"):
        for u, c in config.get("units", {}).items():
            if c.get("mode") != "manual":
                continue
            want = "ON" if c.get("manual_command") == "ON" else "OFF"
            got = units.get(u, {}).get("relay_actual")
            if got is not None and got != want:
                p.append(f"{label(config, u)} の電磁弁が設定（手動{want}）と違う状態（{got}）です")
    return p


def label(config, u):
    return config.get("units", {}).get(u, {}).get("label") or f"ユニット{u}"


def check():
    p = []
    n = now()

    # CSV の最終コミット（月初は前月ファイルも見る）
    month = n.strftime("%Y_%m")
    prev = (n.replace(day=1) - timedelta(days=1)).strftime("%Y_%m")
    t = last_commit(f"data/{month}.csv") or last_commit(f"data/{prev}.csv")
    if t is None:
        p.append(f"CSV（data/{month}.csv）が GitHub にありません")
    elif (n - t).total_seconds() >= CSV_STALE_H * 3600:
        p.append(f"CSV が {int((n - t).total_seconds() // 3600)} 時間 GitHub に送信されていません（最終 {fmt(t)}）")

    status = get_json_file("data/status.json")
    config = get_json_file("raspi/config/process_config.json")
    dev = status.get("device", {})

    upd = parse(status["updated_at"])
    if (n - upd).total_seconds() >= STATUS_STALE_M * 60:
        p.append(f"ラズパイからの状態更新が {int((n - upd).total_seconds() // 60)} 分止まっています"
                 f"（Pi 停止・電源・ネット回線の可能性。最終 {fmt(upd)}）")
        return p   # Pi が止まっているなら他の項目は判定できない

    dp = dev.get("data_push", {})
    if (dp.get("consecutive_failures") or 0) >= PUSH_FAIL_N:
        p.append(f"CSV の GitHub 送信が {dp['consecutive_failures']} 回連続で失敗しています: {dp.get('last_error') or ''}")

    rec = dev.get("csv_last_record_at")
    if "csv_last_record_at" in dev:
        if rec is None:
            p.append("CSV への記録が始まっていません")
        elif (n - parse(rec)).total_seconds() >= RECORD_STALE_M * 60:
            p.append(f"CSV への記録が {int((n - parse(rec)).total_seconds() // 60)} 分止まっています（最終 {fmt(parse(rec))}）")

    applied, latest = dev.get("applied_config_version"), config.get("version")
    if applied is not None and applied != latest:
        ct = last_commit("raspi/config/process_config.json")
        if ct and (n - ct).total_seconds() >= CONFIG_LAG_M * 60:
            p.append(f"Web で変更した設定（v{latest}）がラズパイに反映されていません（現在 v{applied}）")

    transient = check_transient(status, config)
    if transient:
        time.sleep(RECHECK_SEC)
        again = set(check_transient(get_json_file("data/status.json"),
                                    get_json_file("raspi/config/process_config.json")))
        p += [x for x in transient if x in again]
    return p


# ---------------------------------------------------------------- 通知
def send_mail(subject, body):
    user, pw = os.environ.get("MAIL_USERNAME"), os.environ.get("MAIL_PASSWORD")
    if not user or not pw:
        print("::warning::MAIL_USERNAME / MAIL_PASSWORD が未設定のためメールは送りません")
        return
    to = [a.strip() for a in (os.environ.get("MAIL_TO") or user).split(",") if a.strip()]
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = subject
    msg["From"] = user
    msg["To"] = ", ".join(to)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
        s.login(user, pw.replace(" ", ""))
        s.send_message(msg)
    print(f"mail sent: {subject}")


def footer():
    pi_dir = os.environ.get("PI_DIR", "~")
    return (f"\n\n確認日時: {fmt(now())} JST\n"
            f"Web ページ: {os.environ.get('PAGE_URL', '')}\n"
            f"監視ログ: {os.environ.get('RUN_URL', '')}\n\n"
            "【確認手順】\n"
            "1. Web ページで各ユニットの温度・状態表示を確認\n"
            "2. Tailscale で Pi に SSH し、以下を確認\n"
            "   systemctl status iris_pipeline\n"
            "   journalctl -u iris_pipeline --since \"3 hours ago\" | tail -50\n"
            f"   git -C {pi_dir} status\n"
            "3. 状態更新が止まっている場合は、Pi の電源・ネット回線（ルーター）を確認")


def issue_last_activity(num):
    t = gh("api", f"repos/{REPO}/issues/{num}/comments?per_page=100", "--jq", ".[-1].created_at // empty")
    return parse(t or gh("api", f"repos/{REPO}/issues/{num}", "--jq", ".created_at"))


def main():
    problems = check()
    gh("label", "create", LABEL, "-R", REPO, "--color", "d73a4a",
       "--description", "Pi 稼働監視の自動アラート", check=False)
    open_issue = gh("issue", "list", "-R", REPO, "--label", LABEL, "--state", "open",
                    "--json", "number", "--jq", ".[0].number // empty")

    if os.environ.get("TEST_MAIL") == "true":
        state = "異常あり:\n" + "\n".join(f"・{x}" for x in problems) if problems else "現在、異常はありません。"
        send_mail(f"【{SITE}】監視メールのテスト送信",
                  f"{SITE} のラズパイ監視からのテストメールです。\n"
                  f"異常があるとこのアドレスにメールが届きます。\n\n{state}{footer()}")

    if problems:
        text = "\n".join(f"・{x}" for x in problems)
        print(text)
        if not open_issue:
            gh("issue", "create", "-R", REPO, "--label", LABEL,
               "--title", "【要確認】ラズパイに異常があります", "--body", text + footer())
            send_mail(f"【{SITE}】ラズパイに異常があります", f"{SITE} のラズパイで異常を検知しました。\n\n{text}{footer()}")
        elif (now() - issue_last_activity(open_issue)).total_seconds() >= REMIND_SEC:
            gh("issue", "comment", open_issue, "-R", REPO, "--body", "まだ解消していません。\n\n" + text + footer())
            send_mail(f"【{SITE}】ラズパイの異常が続いています", f"{SITE} のラズパイの異常がまだ解消していません。\n\n{text}{footer()}")
        sys.exit(1)
    if open_issue:
        gh("issue", "close", open_issue, "-R", REPO, "--comment", f"正常に戻りました（{fmt(now())} JST）")
        send_mail(f"【{SITE}】ラズパイは正常に戻りました",
                  f"{SITE} のラズパイは正常に戻りました（{fmt(now())} JST）。\n"
                  f"Web ページ: {os.environ.get('PAGE_URL', '')}")
    print("OK")


if __name__ == "__main__":
    main()
