# -*- coding: utf-8 -*-
"""
1단계: 마그마 플러스 데이터 위치 찾기
- 회사 데스크탑(마그마가 설치된 PC)에서 한 번 실행합니다.
- 아무것도 바꾸지 않고, 읽기만 합니다.
- 결과는 바탕화면의 '마그마_탐색결과.txt' 파일로 저장됩니다.
- 파이썬 기본 기능만 사용합니다 (추가 설치 필요 없음).
"""
import os
import sqlite3
import string
import subprocess
import sys
import time
from datetime import datetime

KEYWORDS = ("magma", "마그마")
DATA_EXT = {".mdb", ".accdb", ".db", ".sqlite", ".sqlite3", ".mdf", ".ldf",
            ".csv", ".txt", ".log", ".dat", ".xls", ".xlsx", ".ini", ".cfg",
            ".xml", ".json", ".frm", ".ibd", ".myd"}
TEXT_EXT = {".csv", ".txt", ".log", ".ini", ".cfg", ".xml", ".json", ".dat"}
MAX_DEPTH = 4
MAX_FILES_PER_DIR = 60

out_lines = []


def log(s=""):
    print(s)
    out_lines.append(s)


def run(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30,
                           encoding="cp949", errors="replace", shell=True)
        return r.stdout or ""
    except Exception as e:
        return f"(실행 실패: {e})"


def drives():
    if os.name != "nt":
        return ["/"]
    return [f"{d}:\\" for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")]


def has_kw(name):
    n = name.lower()
    return any(k in n for k in KEYWORDS)


def find_magma_dirs():
    found = set()
    roots = []
    for d in drives():
        roots.append(d)
        for sub in ("Program Files", "Program Files (x86)", "ProgramData"):
            p = os.path.join(d, sub)
            if os.path.isdir(p):
                roots.append(p)
    home = os.path.expanduser("~")
    for sub in ("Desktop", "Documents", "바탕 화면", "문서", "AppData\\Local", "AppData\\Roaming"):
        p = os.path.join(home, sub)
        if os.path.isdir(p):
            roots.append(p)
    for root in roots:
        try:
            for name in os.listdir(root):
                p = os.path.join(root, name)
                if os.path.isdir(p) and has_kw(name):
                    found.add(os.path.normpath(p))
        except Exception:
            pass
    return sorted(found)


def running_magma_paths():
    paths = set()
    if os.name != "nt":
        return paths
    out = run('powershell -NoProfile -Command "Get-Process | Where-Object {$_.Path} | Select-Object -ExpandProperty Path"')
    for line in out.splitlines():
        line = line.strip()
        if line and has_kw(line):
            paths.add(line)
    return paths


def head_safe(path, n=5):
    res = []
    for enc in ("utf-8", "cp949", "utf-16"):
        try:
            res = []
            with open(path, "r", encoding=enc) as f:
                for i, line in enumerate(f):
                    if i >= n:
                        break
                    res.append(line.rstrip("\r\n")[:200])
            return res
        except Exception:
            continue
    return ["(읽을 수 없음)"]


def show_sqlite(path):
    try:
        uri = "file:" + path.replace("\\", "/") + "?mode=ro"
        con = sqlite3.connect(uri, uri=True, timeout=2)
        tables = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]
        log(f"      SQLite 테이블: {', '.join(tables) if tables else '(없음)'}")
        for t in tables[:15]:
            cols = [r[1] for r in con.execute(f'pragma table_info("{t}")')]
            log(f"        - {t}: {', '.join(cols)[:300]}")
        con.close()
    except Exception as e:
        log(f"      (SQLite로 열 수 없음: {e})")


def scan_dir(base):
    log(f"\n[폴더] {base}")
    cutoff = time.time() - 3 * 86400
    for cur, dirs, files in os.walk(base):
        depth = cur[len(base):].count(os.sep)
        if depth >= MAX_DEPTH:
            dirs[:] = []
        shown = 0
        for fn in sorted(files):
            ext = os.path.splitext(fn)[1].lower()
            if ext not in DATA_EXT:
                continue
            p = os.path.join(cur, fn)
            try:
                st = os.stat(p)
            except Exception:
                continue
            shown += 1
            if shown > MAX_FILES_PER_DIR:
                log(f"   ... (이 폴더에 파일이 더 있음)")
                break
            recent = " ★최근수정" if st.st_mtime >= cutoff else ""
            mt = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
            log(f"   {p}  ({st.st_size:,} bytes, {mt}){recent}")
            if recent and ext in TEXT_EXT:
                for l in head_safe(p):
                    log(f"      | {l}")
            if ext in (".db", ".sqlite", ".sqlite3"):
                show_sqlite(p)


def check_db_servers():
    log("\n=== 데이터베이스 서버 확인 ===")
    if os.name != "nt":
        log("(윈도우가 아님)")
        return
    svc = run("sc query state= all")
    names = [l.split(":", 1)[1].strip() for l in svc.splitlines()
             if l.strip().startswith("SERVICE_NAME")]
    hits = [n for n in names if any(k in n.lower() for k in
            ("sql", "mysql", "maria", "postgres", "firebird", "magma"))]
    log("관련 서비스: " + (", ".join(hits) if hits else "(없음)"))
    net = run("netstat -ano")
    ports = {"1433": "MS SQL Server", "3306": "MySQL/MariaDB", "5432": "PostgreSQL", "3050": "Firebird"}
    for port, name in ports.items():
        if any(f":{port} " in l and "LISTEN" in l.upper() for l in net.splitlines()):
            log(f"열린 포트 {port} → {name} 사용 중일 가능성")


def main():
    log("마그마 플러스 데이터 위치 탐색 결과")
    log(f"실행 시각: {datetime.now():%Y-%m-%d %H:%M:%S}")
    log(f"파이썬: {sys.version.split()[0]}")

    log("\n=== 실행 중인 마그마 프로그램 ===")
    exe_paths = running_magma_paths()
    for p in sorted(exe_paths):
        log(f"   {p}")
    if not exe_paths:
        log("   (찾지 못함 - 마그마가 켜져 있는지 확인하세요)")

    dirs = set(find_magma_dirs())
    for p in exe_paths:
        dirs.add(os.path.dirname(p))
    log("\n=== 마그마 관련 폴더 ===")
    for d in sorted(dirs):
        log(f"   {d}")
    if not dirs:
        log("   (찾지 못함)")

    log("\n=== 폴더 안의 데이터 파일 ===")
    for d in sorted(dirs):
        scan_dir(d)

    check_db_servers()

    desk = os.path.join(os.path.expanduser("~"), "Desktop")
    if not os.path.isdir(desk):
        desk = os.path.expanduser("~")
    out = os.path.join(desk, "마그마_탐색결과.txt")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(out_lines))
    print("\n" + "=" * 50)
    print(f"완료! 결과 파일: {out}")
    print("이 파일을 Claude에게 보내주세요.")
    print("=" * 50)
    input("엔터를 누르면 창이 닫힙니다...")


if __name__ == "__main__":
    main()
