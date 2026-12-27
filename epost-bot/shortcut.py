"""바탕화면에 '송장 출력' 바로가기를 만들고 결과를 보여 줍니다. (윈도우 전용)"""
import base64
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MADE = "2"  # 바로가기 모양이 바뀌면 올림 → 앱이 켜질 때 한 번 다시 만듦 (2: 우리 아이콘)


def make(verbose=False):
    if sys.platform != "win32":
        return False, "윈도우가 아니에요"
    exe = sys.executable
    if exe.lower().endswith("python.exe"):
        exe = exe[:-10] + "pythonw.exe"
    q = lambda x: str(x).replace("'", "''")
    ps = (
        "$ErrorActionPreference='Stop';"
        "$d=[Environment]::GetFolderPath('Desktop');"
        "$p=Join-Path $d '송장 출력.lnk';"
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($p);"
        f"$s.TargetPath='{q(exe)}';"
        f"$s.Arguments='\"{q(HERE / 'app.py')}\"';"
        f"$s.WorkingDirectory='{q(HERE)}';"
        f"$s.IconLocation='{q(HERE / 'app.ico')},0';"
        "$s.Description='우체국 송장 자동 출력';"
        "$s.Save();"
        "if(Test-Path $p){Write-Output ('OK|'+$p)}else{Write-Output ('NO|'+$p)}"
    )
    enc = base64.b64encode(ps.encode("utf-16-le")).decode()
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
                           capture_output=True, timeout=60, creationflags=0x08000000)
        raw = r.stdout or b""
        try:
            out = raw.decode("cp949")
        except UnicodeDecodeError:
            out = raw.decode("utf-8", "replace")
        err = r.stderr.decode("cp949", "replace") if r.stderr else ""
        line = next((l for l in out.splitlines() if l.startswith(("OK|", "NO|"))), "")
        if line.startswith("OK|"):
            (HERE / ".shortcut_done").write_text(MADE, encoding="utf-8")
            return True, line[3:]
        return False, (line[3:] + "\n" + err).strip() or "알 수 없는 이유"
    except Exception as e:
        return False, f"{e.__class__.__name__}: {e}"


if __name__ == "__main__":
    ok, msg = make(True)
    if ok:
        print(f"\n[O] 바로가기를 만들었어요:\n    {msg}\n")
    else:
        print(f"\n[X] 바로가기를 만들지 못했어요:\n    {msg}\n\n이 창을 캡처해서 Claude 에게 보여 주세요.\n")
