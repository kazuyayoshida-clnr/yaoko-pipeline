"""
tools/git_push_data.py の動作テスト（ラズパイ不要・GPIO 不要）。
一時ディレクトリにリモート（bare）と Pi の clone を作り、以下を確認する:
  1. 通常の CSV push で status.json を巻き戻さない
  2. 変更なし
  3. 2026-11 の事故の再現（rebase がコンフリクトで停止）からの自動復旧
  4. status.json 更新との push 競合 → 再試行
  5. 失敗の記録と次回の自己回復
  6. 非同期実行の二重起動防止

実行: python raspi/test/test_git_push_data.py
"""
import os, sys, subprocess, shutil, importlib.util, tempfile
TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools")
W = tempfile.mkdtemp(prefix="gp_test_")
def sh(cmd, cwd):
    r = subprocess.run(cmd, cwd=cwd, shell=True, capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()
REM = os.path.join(W, "remote.git"); PI = os.path.join(W, "pi"); OT = os.path.join(W, "other")
sh(f'git init -q --bare -b main "{REM}"', W)
os.makedirs(OT); sh("git init -q -b main", OT)
os.makedirs(os.path.join(OT, "data")); os.makedirs(os.path.join(OT, "raspi"))
open(os.path.join(OT, ".gitattributes"), "w").write("* text=auto\n")
open(os.path.join(OT, "data/status.json"), "w").write('{"v":0}\n')
open(os.path.join(OT, "data/2026_11.csv"), "w", newline="").write("timestamp,x\r\n2026-11-01 00:00:00,1\r\n")
open(os.path.join(OT, "raspi/code.py"), "w").write("v=1\n")
for c in ["git add -A", 'git -c user.name=t -c user.email=t@t commit -qm init', f'git remote add origin "{REM}"', "git push -q origin main"]:
    sh(c, OT)
sh(f'git clone -q "{REM}" pi', W)
# Pi (Linux) と同じく改行変換なし → CRLF 警告が stderr に出る状態で検証する
for c in ["git config user.name pi", "git config user.email pi@x", "git config core.autocrlf false"]: sh(c, PI)

def remote_status(n):  # API での status.json 更新を模擬
    sh("git fetch -q origin && git reset -q --hard origin/main", OT)
    open(os.path.join(OT, "data/status.json"), "w").write('{"v":%d}\n' % n)
    sh(f'git -c user.name=t -c user.email=t@t commit -qam "status: auto update" && git push -q origin main', OT)
def append(row):
    with open(os.path.join(PI, "data/2026_11.csv"), "a", newline="") as f: f.write(row + "\r\n")

spec = importlib.util.spec_from_file_location("gp", os.path.join(TOOLS, "git_push_data.py"))
gp = importlib.util.module_from_spec(spec); spec.loader.exec_module(gp)
gp._REPO_ROOT = PI; gp._load_token = lambda: "TOKEN"; gp._auth_url = lambda t: REM

# 0. _run は stdout のみ返す（stderr の CRLF 警告をファイル名と誤解釈した 2026-12-05 のバグ）
_orig_sp_run = gp.subprocess.run
gp.subprocess.run = lambda *a, **k: subprocess.CompletedProcess(a, 0, "data/x.csv\n",
    "warning: in the working copy of 'data/x.csv', CRLF will be replaced by LF")
_r = gp._run(["diff", "--name-only"])
gp.subprocess.run = _orig_sp_run
print(("PASS " if _r == "data/x.csv" else "FAIL ") + "0 _runはstdoutのみ返す")
_stdout_ok = _r == "data/x.csv"

def remote_csv(): return sh("git show main:data/2026_11.csv", REM)[1]
def remote_status_v(): return sh("git show main:data/status.json", REM)[1]
ok = _stdout_ok
def check(name, cond):
    global ok; ok &= bool(cond); print(("PASS " if cond else "FAIL ") + name)

# 1. 通常: リモートで status 更新 + ローカルで CSV 追記
remote_status(1); append("2026-11-01 00:01:00,2")
check("1 push成功", gp.git_push_data())
check("1 CSV反映", "00:01:00" in remote_csv())
check("1 statusを巻き戻さない", remote_status_v() == '{"v":1}')

# 2. 変更なし
check("2 変更なしでもTrue", gp.git_push_data())

# 3. 今回の事故の再現: status.json がローカル差分としてコミットされ、rebase がコンフリクトで停止
append("2026-11-01 00:02:00,3")
open(os.path.join(PI, "data/status.json"), "w").write('{"v":"local"}\n')
sh("git add data/status.json && git commit -qm \"data: auto push csv\"", PI)
remote_status(2)
append("2026-11-01 00:03:00,4")
rc, out = sh("git pull --rebase --autostash", PI)
check("3 事故状態を再現できた(rebase停止)", os.path.isdir(os.path.join(PI, ".git/rebase-merge")))
append("2026-11-01 00:04:00,5")   # 停止中もデーモンは追記を続ける
check("3 自動復旧してpush成功", gp.git_push_data())
check("3 rebase状態が解消", not os.path.isdir(os.path.join(PI, ".git/rebase-merge")))
check("3 ブランチに復帰", sh("git symbolic-ref HEAD", PI)[1] == "refs/heads/main")
check("3 autostashをstashに保存", "stuck rebase" in sh("git stash list", PI)[1])
check("3 停止中の追記行がpushされた", "00:04:00" in remote_csv())
check("3 statusはリモート版のまま", remote_status_v() == '{"v":2}')
check("3 作業ツリーがクリーン", sh("git status --porcelain", PI)[1] == "")

# 4. push 競合: fetch 後・push 前にリモートが進む → 再試行で成功
append("2026-11-01 00:05:00,6")
orig = gp._run; state = {"n": 0}
def racing(cmd, *a, **k):
    if cmd[0] == "push" and state["n"] == 0:
        state["n"] += 1; remote_status(3)
    return orig(cmd, *a, **k)
gp._run = racing
check("4 競合後リトライで成功", gp.git_push_data())
gp._run = orig
check("4 CSV反映", "00:05:00" in remote_csv())
check("4 status v3を保持", remote_status_v() == '{"v":3}')

# 5. 失敗の記録（リモート不達）
gp._auth_url = lambda t: os.path.join(W, "nope.git")
append("2026-11-01 00:06:00,7")
check("5 失敗はFalse", not gp.git_push_data())
check("5 失敗回数を記録", gp.last_result["consecutive_failures"] == 1 and gp.last_result["last_error"])
gp._auth_url = lambda t: REM
check("5 次回で自己回復", gp.git_push_data() and gp.last_result["consecutive_failures"] == 0)
check("5 CSV反映", "00:06:00" in remote_csv())

# 6. 非同期: 二重起動しない
import time
check("6 async起動", gp.git_push_data_async())
check("6 実行中は二重起動しない", not gp.git_push_data_async())
time.sleep(5)
print("ALL PASS" if ok else "SOME FAILED")
shutil.rmtree(W, ignore_errors=True)
sys.exit(0 if ok else 1)
