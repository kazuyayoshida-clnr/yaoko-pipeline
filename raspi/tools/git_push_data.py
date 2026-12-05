"""
data フォルダの CSV を GitHub にプッシュするモジュール。

設計方針（2026-11-01 〜 12-05 の「rebase 停止によるプッシュ停止」事故の再発防止）:
  - Pi ローカルの CSV を「正」とし、git の作業状態には一切依存しない。
  - pull / rebase / merge / stash は使わない。
      毎回 fetch → `reset --mixed origin/main` で HEAD と index をリモートに合わせ、
      作業ツリーの CSV だけを add → commit → push する。
      作業ツリーの CSV には触れないため、記録中の行が巻き戻ることがない。
  - 失敗しても状態を残さない。次回は毎回ゼロから同じ手順を行うので自己回復する。
  - 開始時に過去の中断状態（rebase/merge 途中・古い index.lock）を自動で掃除する。
  - 全 git コマンドにタイムアウトを付ける。
  - トークンは URL として各コマンドに直接渡し、remote 設定（.git/config）は書き換えない。
  - 結果は last_result に保存し、status.json 経由で Web アプリに表示する（失敗の可視化）。

status.json は Contents API で別途更新されるため、ここでは扱わない（リモート版に揃えるだけ）。
"""

import glob
import json
import os
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone, timedelta

_CONFIG_PATH = os.path.join(os.path.dirname(__file__), "../config/config.json")
_REPO_ROOT   = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../"))
_OWNER       = "kazuyayoshida-clnr"
_REPO        = "yaoko-pipeline"
_BRANCH      = "main"
_JST         = timezone(timedelta(hours=9))

FETCH_TIMEOUT  = 900   # 長期停止後は大量のコミットを取得するため長めに取る（別スレッドで実行）
PUSH_TIMEOUT   = 300
LOCAL_TIMEOUT  = 120
PUSH_RETRIES   = 3     # status.json 更新との競合で push が拒否されたときの再試行回数

_lock = threading.Lock()

# 直近の結果（status.json に載せて Web アプリに表示する）
last_result: dict = {
    "last_attempt_at":      None,
    "last_success_at":      None,
    "last_error":           None,
    "consecutive_failures": 0,
}


class GitError(Exception):
    pass


def _now() -> str:
    return datetime.now(_JST).isoformat(timespec="seconds")


def _load_token() -> str | None:
    try:
        with open(_CONFIG_PATH) as f:
            return json.load(f).get("github_token")
    except Exception:
        return None


def _auth_url(token: str) -> str:
    return f"https://{token}@github.com/{_OWNER}/{_REPO}.git"


def _run(cmd: list[str], timeout: int = LOCAL_TIMEOUT, check: bool = True,
         secret: str | None = None) -> str:
    """git コマンドを実行する。失敗・タイムアウト時は GitError（トークンは伏せる）。"""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}  # 認証プロンプトで固まらないように
    try:
        r = subprocess.run(["git"] + cmd, cwd=_REPO_ROOT, capture_output=True,
                           text=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        raise GitError(f"git {cmd[0]} タイムアウト({timeout}s)")
    out, err = r.stdout.strip(), r.stderr.strip()
    if secret:
        out, err = out.replace(secret, "***"), err.replace(secret, "***")
    if check and r.returncode != 0:
        raise GitError(f"git {cmd[0]} 失敗: {(out + chr(10) + err).strip()[-500:]}")
    # 戻り値は stdout のみ。stderr には CRLF 警告などが出るため、
    # 混ぜるとファイル名として誤解釈する（2026-12-05 デプロイ直後に発生）
    return out


def _cleanup_stale_state():
    """過去の中断で残った rebase / merge / ロックを掃除する。"""
    git_dir = os.path.join(_REPO_ROOT, ".git")

    for d in ("rebase-merge", "rebase-apply"):
        if os.path.isdir(os.path.join(git_dir, d)):
            print(f"[git_push] 中断中の rebase を検出 → 中止します ({d})")
            # autostash には未コミットの CSV 行が入っていることがある（2026-11 事故）。
            # 失わないよう stash 一覧に保存しておく（手動で `git stash show -p` で確認可能）。
            autostash = os.path.join(git_dir, d, "autostash")
            if os.path.exists(autostash):
                with open(autostash) as f:
                    sha = f.read().strip()
                _run(["stash", "store", "-m", f"autostash from stuck rebase {_now()}", sha],
                     check=False)
                print(f"[git_push] autostash {sha[:10]} を stash に保存しました")
            # rebase --abort は autostash を作業ツリーに戻し CSV を巻き戻すので使わない。
            # HEAD/index は直後の reset で揃えるため、ディレクトリを消すだけでよい。
            shutil.rmtree(os.path.join(git_dir, d), ignore_errors=True)

    if os.path.exists(os.path.join(git_dir, "MERGE_HEAD")):
        print("[git_push] 中断中の merge を検出 → 中止します")
        _run(["merge", "--quit"], check=False)

    lock = os.path.join(git_dir, "index.lock")
    if os.path.exists(lock) and time.time() - os.path.getmtime(lock) > 600:
        print("[git_push] 古い index.lock を削除")
        os.remove(lock)

    # rebase 途中は detached HEAD になる。ブランチに戻す（作業ツリーは変更しない）
    head = _run(["symbolic-ref", "-q", "HEAD"], check=False)
    if head != f"refs/heads/{_BRANCH}":
        print(f"[git_push] HEAD がブランチ外 ({head or 'detached'}) → {_BRANCH} に戻します")
        _run(["symbolic-ref", "HEAD", f"refs/heads/{_BRANCH}"])


def _sync_and_commit(auth_url: str, token: str) -> bool:
    """
    リモート最新に HEAD/index を合わせ、CSV だけをコミットする。
    Returns: コミットした場合 True、CSV に差分がなければ False
    """
    _run(["fetch", "--no-tags", auth_url, f"+{_BRANCH}:refs/remotes/origin/{_BRANCH}"],
         timeout=FETCH_TIMEOUT, secret=token)

    # HEAD と index をリモートに合わせる（作業ツリーは触らない → ローカル CSV は保持）
    _run(["reset", "-q", "--mixed", f"origin/{_BRANCH}"])

    # CSV 以外で作業ツリーがリモートと異なるファイル（status.json、コード等）はリモート版に揃える
    changed = _run(["diff", "--name-only"]).splitlines()
    others  = [p for p in changed if not (p.startswith("data/") and p.endswith(".csv"))]
    if others:
        _run(["checkout", "--"] + others)

    csv_files = sorted(glob.glob(os.path.join(_REPO_ROOT, "data", "*.csv")))
    csv_files = [f for f in csv_files if not f.endswith("_old.csv")]
    if not csv_files:
        return False
    _run(["add", "--"] + csv_files)

    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=_REPO_ROOT,
                      timeout=LOCAL_TIMEOUT).returncode == 0:
        return False

    _run(["commit", "-q", "-m", "data: auto push csv"])
    return True


def git_push_data() -> bool:
    """
    data/*.csv の変更をコミット・プッシュする。
    状態を残さない設計のため、途中で失敗しても次回の呼び出しで自動的に回復する。

    Returns:
        成功（または変更なし）時 True、失敗時 False
    """
    if not _lock.acquire(blocking=False):
        print("[git_push] 前回の push が実行中のためスキップ")
        return False
    try:
        last_result["last_attempt_at"] = _now()
        token = _load_token()
        if not token:
            raise GitError("トークンなし (raspi/config/config.json)")
        auth_url = _auth_url(token)

        _cleanup_stale_state()

        pushed = False
        for attempt in range(1, PUSH_RETRIES + 1):
            if not _sync_and_commit(auth_url, token):
                print("[git_push] CSVに変更なし")
                break
            try:
                _run(["push", "-q", auth_url, f"HEAD:{_BRANCH}"],
                     timeout=PUSH_TIMEOUT, secret=token)
                pushed = True
                break
            except GitError as e:
                # status.json の更新と競合して拒否された場合などは取り直して再試行
                print(f"[git_push] push 拒否 ({attempt}/{PUSH_RETRIES}): {e}")
                if attempt == PUSH_RETRIES:
                    raise

        if pushed:
            print("[git_push] CSVプッシュ完了")
        last_result["last_success_at"]      = _now()
        last_result["last_error"]           = None
        last_result["consecutive_failures"] = 0
        return True

    except Exception as e:
        last_result["last_error"] = str(e)[-300:]
        last_result["consecutive_failures"] += 1
        print(f"[git_push] 失敗 (連続{last_result['consecutive_failures']}回): {e}")
        return False
    finally:
        _lock.release()


def is_running() -> bool:
    """CSV push 実行中か。実行中に status.json を更新するとリモートが進み push が拒否されるため、
    main.py はこの間 status push を見送る（2026-12-05 ヤオコー過去データ復旧時に発生）。"""
    return _lock.locked()


def git_push_data_async() -> bool:
    """
    別スレッドで git_push_data を実行する。
    fetch に時間がかかっても制御ループ（センサ・電磁弁）を止めないため。

    Returns:
        スレッドを起動した場合 True、前回が実行中の場合 False
    """
    if _lock.locked():
        print("[git_push] 前回の push が実行中のためスキップ")
        return False
    threading.Thread(target=git_push_data, name="git_push", daemon=True).start()
    return True
