"""우체국 송장 자동 출력 프로그램

두 가지 방법으로 주문을 받습니다.
  1) 붙여넣기 칸: 텔레그램에서 복사한 주문 글을 붙여넣고 [주문 읽기]
  2) 텔레그램 봇: 휴대폰에서 봇에게 주문 글을 보내면 자동으로 표에 들어옴
어느 쪽이든 같은 주문 표에 모이고, [우체국 송장 출력] 으로 한 번에 처리합니다.

AI 를 쓰지 않으므로 실행 비용(토큰)이 들지 않습니다.
"""
import configparser
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

import tkinter as tk
from tkinter import messagebox, ttk

import order_parser as op

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "config.ini"
ORDERS_FILE = HERE / "orders.json"
SAVE_DIR = HERE / "저장된주문"
FONT = ("맑은 고딕", 11) if sys.platform == "win32" else ("TkDefaultFont", 11)

FIELDS = [  # (키, 표 제목, 폭)
    ("status", "상태", 70), ("name", "받는 분", 80), ("phone", "전화", 130), ("zip", "우편번호", 70),
    ("address", "주소", 300), ("item", "상품", 110), ("qty", "수량", 45), ("memo", "메모", 140),
    ("tracking", "송장번호", 115), ("source", "들어온 곳", 75),
]
EDITABLE = ["name", "phone", "zip", "address", "item", "qty", "memo"]
LABEL = dict((k, t) for k, t, _ in FIELDS)


# ───────────────────────── 설정 ─────────────────────────
def load_config():
    if not CONFIG.exists():
        shutil.copy(HERE / "config.example.ini", CONFIG)
    raw = CONFIG.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp949", errors="replace")  # 메모장이 ANSI 로 저장한 경우
    c = configparser.ConfigParser(strict=False)
    c.read_string(text)
    g = lambda s, k, d="": c.get(s, k, fallback=d).strip()
    return {
        "token": g("telegram", "bot_token"),
        "allowed": set(re.findall(r"-?\d+", g("telegram", "allowed_chat_ids"))),
        "sender": {
            "name": g("sender", "name"), "phone": g("sender", "phone"),
            "zip": g("sender", "zip"), "address": g("sender", "address"),
            "weight_kg": g("order", "default_weight_kg", "5"),
        },
        "products": [x.strip() for x in g("order", "products").split(",") if x.strip()],
        "default_item": g("order", "default_item"),
        "url": g("epost", "url", "https://ship.epost.go.kr/ui/index.jsp"),
        "show_browser": g("epost", "show_browser", "yes").lower() != "no",
        "auto_login": g("epost", "auto_login", "no").lower() == "yes",
        "user_id": g("epost", "user_id"),
        "password": g("epost", "password"),
    }


# ───────────────────────── 텔레그램 ─────────────────────────
class Telegram(threading.Thread):
    """텔레그램 봇. 받은 글을 ui_q 로 넘기고, 알림을 보냅니다."""

    def __init__(self, cfg, ui_q):
        super().__init__(daemon=True)
        self.token, self.allowed, self.ui_q, self.cfg = cfg["token"], cfg["allowed"], ui_q, cfg
        self.api = f"https://api.telegram.org/bot{self.token}/"
        self.offset = None

    def call(self, method, **params):
        import requests
        r = requests.post(self.api + method, data=params, timeout=40)
        return r.json()

    def send(self, chat_id, text):
        try:
            self.call("sendMessage", chat_id=chat_id, text=text[:4000])
        except Exception:
            pass

    def notify_all(self, text):
        for cid in self.allowed:
            self.send(cid, text)

    def run(self):
        self.ui_q.put(("tg", "텔레그램 연결 중…"))
        try:
            me = self.call("getMe")
            if not me.get("ok"):
                self.ui_q.put(("tg", "❌ 텔레그램 봇 토큰이 올바르지 않아요"))
                return
            self.ui_q.put(("tg", f"🟢 텔레그램 연결됨 (@{me['result']['username']})"))
        except Exception:
            self.ui_q.put(("tg", "❌ 텔레그램에 연결하지 못했어요 (인터넷 확인)"))
        while True:
            try:
                params = {"timeout": 30, "allowed_updates": json.dumps(["message"])}
                if self.offset:
                    params["offset"] = self.offset
                res = self.call("getUpdates", **params)
                for u in res.get("result", []):
                    self.offset = u["update_id"] + 1
                    self.handle(u.get("message") or {})
            except Exception:
                time.sleep(5)

    def handle(self, msg):
        text = (msg.get("text") or "").strip()
        chat = msg.get("chat") or {}
        cid = str(chat.get("id", ""))
        group = chat.get("type") in ("group", "supergroup")
        if not cid or not text:
            return
        if cid not in self.allowed:
            if cid not in getattr(self, "_told", set()):  # 같은 방에 한 번만 안내
                self._told = getattr(self, "_told", set()) | {cid}
                where = "이 단체방" if group else "이 대화"
                self.send(cid, f"{where}의 번호는 {cid} 예요.\n컴퓨터의 config.ini 파일 allowed_chat_ids 에 이 번호를 "
                               "(- 기호까지 그대로) 넣고 프로그램을 다시 켜면 주문을 받을 수 있어요.")
            return
        cmd = text.split("@")[0] if text.startswith("/") else text  # 단체방 명령: /print@봇이름
        cmd = cmd.replace(" ", "").lower()
        if cmd in ("/start", "/help", "도움말"):
            self.send(cid, "주문 글을 그대로 보내 주세요. 여러 건은 빈 줄로 구분해요.\n"
                           "· 출력 또는 /print : 대기 중인 주문 송장 출력\n· 현황 또는 /status : 대기 건수 보기")
        elif cmd in ("/print", "출력", "/출력", "송장출력"):
            self.ui_q.put(("print", cid))
        elif cmd in ("/status", "현황", "/현황"):
            self.ui_q.put(("status_req", cid))
        else:
            orders = op.parse(text, self.cfg["products"], self.cfg["default_item"])
            if group:  # 단체방에서는 전화번호나 주소가 있는 글만 주문으로 봅니다 (잡담은 무시)
                orders = [o for o in orders if o["phone"] or o["address"]]
                if not orders:
                    return
            if not orders:
                self.send(cid, "주문 내용을 찾지 못했어요.")
                return
            self.ui_q.put(("add", orders, "텔레그램"))
            lines = [f"📦 주문 {len(orders)}건 받았어요.\n"]
            for i, o in enumerate(orders, 1):
                lines.append(op.describe(o, i))
                miss = op.missing(o)
                if miss:
                    lines.append("⚠️ 빠진 항목: " + ", ".join(miss) + " (컴퓨터에서 고쳐 주세요)")
                lines.append("")
            lines.append("출력하려면 '출력' 이라고 보내 주세요.")
            self.send(cid, "\n".join(lines))


# ───────────────────────── 우체국 작업자 ─────────────────────────
class Worker(threading.Thread):
    """우체국 크롬 조작은 이 작업자 하나만 합니다(동시에 두 번 누르지 않도록)."""

    def __init__(self, cfg, ui_q):
        super().__init__(daemon=True)
        self.cfg, self.ui_q, self.jobs = cfg, ui_q, queue.Queue()
        self.ep = None

    def run(self):
        from epost import Epost, NotReady
        while True:
            orders = self.jobs.get()
            note = lambda t: self.ui_q.put(("notify", t))
            ids = [o["id"] for o in orders]
            try:
                if self.ep is None:
                    c = self.cfg
                    self.ep = Epost(c["url"], c["show_browser"], c["user_id"], c["password"], c["auto_login"])
                nums = self.ep.issue(orders, self.cfg["sender"], note) or []
                self.ui_q.put(("done", ids, nums))
            except NotReady:
                path = save_excel(orders, "출력대기")
                self.ui_q.put(("not_ready", ids, path))
            except Exception as e:
                traceback.print_exc()
                self.ui_q.put(("error", ids, str(e) or e.__class__.__name__))


def save_excel(orders, tag="주문"):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    SAVE_DIR.mkdir(exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "주문"
    keys = ["name", "phone", "zip", "address", "item", "qty", "memo", "tracking"]
    ws.append([LABEL[k] for k in keys])
    for c in ws[1]:
        c.font = Font(bold=True)
    for o in orders:
        ws.append([o.get(k, "") for k in keys])
    for col, w in zip("ABCDEFGH", (10, 15, 9, 50, 16, 6, 24, 16)):
        ws.column_dimensions[col].width = w
    path = SAVE_DIR / f"{tag}_{datetime.now():%Y%m%d_%H%M%S}.xlsx"
    wb.save(path)
    return path


def open_path(p):
    try:
        if sys.platform == "win32":
            os.startfile(p)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(p)])
    except Exception:
        pass


# ───────────────────────── 화면 ─────────────────────────
class App:
    def __init__(self, root):
        self.root = root
        self.cfg = load_config()
        self.ui_q = queue.Queue()
        self.orders = self.load_orders()
        root.title("우체국 송장 자동 출력")
        root.geometry("1280x800")
        root.option_add("*Font", FONT)
        st = ttk.Style()
        st.configure("Treeview", rowheight=28, font=FONT)
        st.configure("Treeview.Heading", font=(FONT[0], 11, "bold"))
        st.configure("Big.TButton", font=(FONT[0], 13, "bold"), padding=8)

        top = ttk.Frame(root, padding=10)
        top.pack(fill="x")
        ttk.Label(top, text="① 텔레그램에서 복사한 주문을 아래에 붙여넣기 (Ctrl+V) — 여러 건 한꺼번에 가능",
                  font=(FONT[0], 12, "bold")).pack(anchor="w")
        self.paste = tk.Text(top, height=9, wrap="word", font=FONT, undo=True)
        self.paste.pack(fill="x", pady=6)
        self.paste.bind("<Control-Return>", lambda e: (self.read_paste(), "break")[1])
        row = ttk.Frame(top)
        row.pack(fill="x")
        ttk.Button(row, text="주문 읽기 (Ctrl+Enter)", style="Big.TButton", command=self.read_paste).pack(side="left")
        ttk.Button(row, text="붙여넣기 칸 비우기", command=lambda: self.paste.delete("1.0", "end")).pack(side="left", padx=8)
        self.tg_label = ttk.Label(row, text="텔레그램: 사용 안 함 (config.ini 에 봇 토큰을 넣으면 켜져요)")
        self.tg_label.pack(side="right")

        mid = ttk.Frame(root, padding=(10, 0))
        mid.pack(fill="both", expand=True)
        self.count = ttk.Label(mid, text="", font=(FONT[0], 12, "bold"))
        self.count.pack(anchor="w", pady=(6, 4))
        tf = ttk.Frame(mid)
        tf.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tf, columns=[k for k, _, _ in FIELDS], show="headings", selectmode="extended")
        for k, t, w in FIELDS:
            self.tree.heading(k, text=t)
            self.tree.column(k, width=w, stretch=(k == "address"))
        sb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.tag_configure("bad", background="#ffe1e1")
        self.tree.tag_configure("done", foreground="#888888")
        self.tree.tag_configure("busy", background="#fff4cc")
        self.tree.bind("<Double-1>", lambda e: self.edit_selected())
        self.tree.bind("<Delete>", lambda e: self.delete_selected())

        bot = ttk.Frame(root, padding=10)
        bot.pack(fill="x")
        ttk.Button(bot, text="② 우체국 송장 출력 (대기 주문 전부)", style="Big.TButton", command=self.print_waiting).pack(side="left")
        ttk.Button(bot, text="선택 주문 고치기", command=self.edit_selected).pack(side="left", padx=(12, 4))
        ttk.Button(bot, text="선택 주문 삭제", command=self.delete_selected).pack(side="left", padx=4)
        ttk.Button(bot, text="다시 대기로", command=self.reset_selected).pack(side="left", padx=4)
        ttk.Button(bot, text="완료 주문 정리", command=self.clear_done).pack(side="left", padx=4)
        ttk.Button(bot, text="설정 열기", command=lambda: open_path(CONFIG)).pack(side="right")
        self.up_btn = ttk.Button(bot, text="업데이트", command=self.do_update)
        self.up_btn.pack(side="right", padx=8)
        ttk.Button(bot, text="엑셀로 저장", command=self.export).pack(side="right", padx=8)
        self.status = ttk.Label(root, text="준비됐어요.", padding=(10, 4), relief="sunken", anchor="w")
        self.status.pack(fill="x", side="bottom")

        self.worker = Worker(self.cfg, self.ui_q)
        self.worker.start()
        self.tg = None
        if self.cfg["token"]:
            self.tg = Telegram(self.cfg, self.ui_q)
            self.tg.start()
        self.refresh()
        self.root.after(200, self.poll)
        threading.Thread(target=self.check_update, daemon=True).start()
        threading.Thread(target=make_shortcut, daemon=True).start()
        self.paste.focus_set()

    # 저장/불러오기
    def load_orders(self):
        try:
            data = json.loads(ORDERS_FILE.read_text(encoding="utf-8"))
            for o in data:
                if o.get("status") == "처리중":
                    o["status"] = "대기"
            return data
        except Exception:
            return []

    def save_orders(self):
        try:
            ORDERS_FILE.write_text(json.dumps(self.orders, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass

    # 주문 추가
    def add_orders(self, orders, source):
        now = datetime.now().strftime("%m/%d %H:%M")
        for o in orders:
            o.update(id=f"{time.time_ns()}{len(self.orders)}", status="대기", tracking="", source=source, at=now)
            self.orders.append(o)
        self.save_orders()
        self.refresh()

    def read_paste(self):
        text = self.paste.get("1.0", "end").strip()
        if not text:
            self.say("붙여넣기 칸이 비어 있어요.")
            return
        orders = op.parse(text, self.cfg["products"], self.cfg["default_item"])
        if not orders:
            self.say("주문을 찾지 못했어요.")
            return
        self.add_orders(orders, "붙여넣기")
        self.paste.delete("1.0", "end")
        bad = sum(1 for o in orders if op.missing(o))
        self.say(f"주문 {len(orders)}건을 표에 넣었어요." + (f" 빨간 줄 {bad}건은 빠진 항목이 있어요. 두 번 눌러 고쳐 주세요." if bad else ""))

    # 표
    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for o in self.orders:
            tag = "done" if o["status"] == "완료" else "busy" if o["status"] == "처리중" else "bad" if op.missing(o) else ""
            self.tree.insert("", "end", iid=o["id"], values=[o.get(k, "") for k, _, _ in FIELDS], tags=(tag,))
        w = sum(o["status"] == "대기" for o in self.orders)
        d = sum(o["status"] == "완료" for o in self.orders)
        self.count.config(text=f"주문 표 — 출력 대기 {w}건 · 완료 {d}건 · 전체 {len(self.orders)}건   (두 번 누르면 고치기)")

    def selected(self):
        ids = set(self.tree.selection())
        return [o for o in self.orders if o["id"] in ids]

    def delete_selected(self):
        sel = self.selected()
        if not sel or not messagebox.askyesno("삭제", f"선택한 주문 {len(sel)}건을 지울까요?"):
            return
        ids = {o["id"] for o in sel}
        self.orders = [o for o in self.orders if o["id"] not in ids]
        self.save_orders()
        self.refresh()

    def reset_selected(self):
        for o in self.selected():
            o["status"] = "대기"
        self.save_orders()
        self.refresh()

    def clear_done(self):
        n = sum(o["status"] == "완료" for o in self.orders)
        if n and messagebox.askyesno("정리", f"완료된 주문 {n}건을 표에서 뺄까요?"):
            self.orders = [o for o in self.orders if o["status"] != "완료"]
            self.save_orders()
            self.refresh()

    def edit_selected(self):
        sel = self.selected()
        if not sel:
            return
        o = sel[0]
        win = tk.Toplevel(self.root)
        win.title("주문 고치기")
        win.transient(self.root)
        win.grab_set()
        ents = {}
        for r, k in enumerate(EDITABLE):
            ttk.Label(win, text=LABEL[k]).grid(row=r, column=0, sticky="e", padx=8, pady=4)
            e = ttk.Entry(win, width=60)
            e.insert(0, o.get(k, ""))
            e.grid(row=r, column=1, padx=8, pady=4)
            ents[k] = e

        def ok(*_):
            for k, e in ents.items():
                o[k] = e.get().strip()
            self.save_orders()
            self.refresh()
            win.destroy()

        ttk.Button(win, text="저장", command=ok).grid(row=len(EDITABLE), column=1, sticky="e", padx=8, pady=8)
        win.bind("<Return>", ok)
        ents["name"].focus_set()

    # 업데이트
    def check_update(self):
        try:
            import updater
            cur, new, note, _ = updater.check()
            if new > cur:
                self.ui_q.put(("upd_avail", note))
        except Exception:
            pass

    def do_update(self):
        self.up_btn.config(state="disabled", text="받는 중…")
        self.say("새 버전을 확인하는 중…")

        def work():
            try:
                import updater
                n, note = updater.update()
                self.ui_q.put(("upd_done", n, note))
            except Exception as e:
                self.ui_q.put(("upd_fail", str(e) or e.__class__.__name__))
        threading.Thread(target=work, daemon=True).start()

    def restart(self):
        global LOCK
        try:
            if LOCK:
                LOCK.close()
        except Exception:
            pass
        exe = sys.executable
        if sys.platform == "win32" and exe.lower().endswith("python.exe"):
            exe = exe[:-10] + "pythonw.exe"
        subprocess.Popen([exe, str(HERE / "app.py")], cwd=str(HERE))
        self.root.destroy()

    # 출력
    def print_waiting(self, chat_id=None):
        waiting = [o for o in self.orders if o["status"] == "대기"]
        if not waiting:
            self.say("출력할 대기 주문이 없어요.")
            if chat_id and self.tg:
                self.tg.send(chat_id, "출력할 대기 주문이 없어요.")
            return
        bad = [o for o in waiting if op.missing(o)]
        if bad:
            msg = f"빠진 항목이 있는 주문 {len(bad)}건은 빼고 출력해요. (빨간 줄)"
            self.say(msg)
            if chat_id and self.tg:
                self.tg.send(chat_id, msg)
            waiting = [o for o in waiting if not op.missing(o)]
            if not waiting:
                return
        for o in waiting:
            o["status"] = "처리중"
        self.save_orders()
        self.refresh()
        self.say(f"우체국에 {len(waiting)}건 보내는 중…")
        self.worker.jobs.put([dict(o) for o in waiting])

    def export(self):
        if not self.orders:
            self.say("저장할 주문이 없어요.")
            return
        p = save_excel(self.orders)
        self.say(f"엑셀로 저장했어요: {p.name}")
        open_path(SAVE_DIR)

    def say(self, text):
        self.status.config(text=f"[{datetime.now():%H:%M}] {text}")

    def tg_all(self, text):
        if self.tg:
            self.tg.notify_all(text)

    # 다른 일꾼(텔레그램, 우체국)이 보낸 소식 처리
    def poll(self):
        try:
            while True:
                m = self.ui_q.get_nowait()
                kind = m[0]
                if kind == "upd_avail":
                    self.up_btn.config(text="★ 새 버전 업데이트")
                    self.say(f"새 버전이 있어요. 오른쪽 아래 [★ 새 버전 업데이트] 를 눌러 주세요. {m[1]}")
                elif kind == "upd_done":
                    self.up_btn.config(state="normal", text="업데이트")
                    if m[1]:
                        if messagebox.askyesno("업데이트 완료", f"새 버전으로 바꿨어요. ({m[2]})\n\n지금 프로그램을 다시 켤까요?"):
                            self.restart()
                            return
                        self.say("업데이트 완료. 프로그램을 다시 켜면 적용돼요.")
                    else:
                        self.say("이미 최신 버전이에요.")
                elif kind == "upd_fail":
                    self.up_btn.config(state="normal", text="업데이트")
                    self.say(f"업데이트를 받지 못했어요 (인터넷 확인): {m[1]}")
                elif kind == "tg":
                    self.tg_label.config(text=m[1])
                elif kind == "add":
                    self.add_orders(m[1], m[2])
                    self.say(f"텔레그램으로 주문 {len(m[1])}건이 들어왔어요.")
                    self.root.bell()
                elif kind == "print":
                    self.print_waiting(chat_id=m[1])
                elif kind == "status_req" and self.tg:
                    w = sum(o["status"] == "대기" for o in self.orders)
                    d = sum(o["status"] == "완료" for o in self.orders)
                    self.tg.send(m[1], f"출력 대기 {w}건 · 완료 {d}건")
                elif kind == "notify":
                    self.say(m[1])
                    self.tg_all(m[1])
                elif kind in ("done", "not_ready", "error"):
                    ids = m[1]
                    byid = {o["id"]: o for o in self.orders}
                    if kind == "done":
                        nums = list(m[2]) + [""] * len(ids)
                        for i, oid in enumerate(ids):
                            if oid in byid:
                                byid[oid].update(status="완료", tracking=nums[i])
                        msg = f"✅ 송장 {len(ids)}건 출력 완료"
                    elif kind == "not_ready":
                        for oid in ids:
                            if oid in byid:
                                byid[oid]["status"] = "대기"
                        msg = (f"📄 우체국 자동 입력은 아직 준비 중이에요. 주문 {len(ids)}건을 엑셀로 저장했어요: {m[2].name}")
                        open_path(SAVE_DIR)
                    else:
                        for oid in ids:
                            if oid in byid:
                                byid[oid]["status"] = "대기"
                        msg = f"❌ 출력 중 문제가 생겼어요: {m[2]} — 주문은 다시 대기로 돌려놨어요."
                    self.save_orders()
                    self.refresh()
                    self.say(msg)
                    self.tg_all(msg)
        except queue.Empty:
            pass
        self.root.after(300, self.poll)


def make_shortcut():
    """처음 한 번, 바탕화면에 '송장 출력' 바로가기를 만듭니다. (윈도우 전용)"""
    mark = HERE / ".shortcut_done"
    if sys.platform != "win32" or mark.exists():
        return
    exe = sys.executable
    if exe.lower().endswith("python.exe"):
        exe = exe[:-10] + "pythonw.exe"
    q = lambda x: str(x).replace("'", "''")
    ps = (
        "$d=[Environment]::GetFolderPath('Desktop');"
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d '송장 출력.lnk'));"
        f"$s.TargetPath='{q(exe)}';"
        f"$s.Arguments='\"{q(HERE / 'app.py')}\"';"
        f"$s.WorkingDirectory='{q(HERE)}';"
        "$s.Description='우체국 송장 자동 출력';"
        "$s.Save()"
    )
    try:
        import base64
        enc = base64.b64encode(ps.encode("utf-16-le")).decode()
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
                           capture_output=True, creationflags=0x08000000, timeout=30)
        if r.returncode == 0:
            mark.write_text("ok", encoding="utf-8")
    except Exception:
        pass


def single_instance():
    """프로그램이 두 개 켜지지 않도록 막습니다. 이미 켜져 있으면 None."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 47651))
        s.listen(1)
        return s
    except OSError:
        s.close()
        return None


LOCK = None


def main():
    global LOCK
    lock = LOCK = single_instance()
    if lock is None:
        r = tk.Tk()
        r.withdraw()
        messagebox.showinfo("이미 켜져 있어요", "송장 프로그램이 이미 켜져 있어요.\n작업 표시줄에서 열려 있는 창을 찾아 주세요.")
        r.destroy()
        return
    root = tk.Tk()
    try:
        App(root)
    except Exception as e:
        (HERE / "오류기록.txt").write_text(traceback.format_exc(), encoding="utf-8")
        root.withdraw()
        messagebox.showerror("시작 오류", f"프로그램을 시작하지 못했어요.\n\n{e}\n\n'점검하기' 를 실행하거나 오류기록.txt 를 Claude 에게 보여 주세요.")
        root.destroy()
        return
    root.mainloop()


if __name__ == "__main__":
    main()
