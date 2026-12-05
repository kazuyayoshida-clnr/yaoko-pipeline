"""
稼働監視（GitHub Actions の pipeline-watchdog）を起動する。cron で 15 分ごとに実行。

GitHub の schedule 実行は当てにならない（2026-12 時点、このリポジトリでは一度も起動しなかった）ため、
ラズパイから repository_dispatch で起動する。自分の現場だけでなく相手の現場も起動するので、
片方の Pi が止まっても、もう片方の Pi が監視を回し、止まった方の異常がメールで届く。

  トークン: config/config.json の "watchdog_token"（両リポジトリに Contents: write が必要）
            無ければ "github_token"（自分のリポジトリのみ起動できる）
  crontab : */15 * * * * cd <repo>/raspi && <repo>/.venv/bin/python tools/trigger_watchdog.py
"""

import json
import os
import urllib.request

OWNER = "kazuyayoshida-clnr"
REPOS = ["beisia-pipeline", "yaoko-pipeline"]
_CONFIG_PATH = os.path.join(os.path.dirname(__file__), "../config/config.json")


def main():
    with open(_CONFIG_PATH) as f:
        cfg = json.load(f)
    token = cfg.get("watchdog_token") or cfg.get("github_token")
    for repo in REPOS:
        req = urllib.request.Request(
            f"https://api.github.com/repos/{OWNER}/{repo}/dispatches",
            data=json.dumps({"event_type": "watchdog"}).encode(),
            method="POST",
            headers={"Authorization": f"Bearer {token}",
                     "Accept": "application/vnd.github+json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as res:
                print(f"{repo}: {res.status}")
        except Exception as e:
            print(f"{repo}: 失敗 {e}")


if __name__ == "__main__":
    main()
