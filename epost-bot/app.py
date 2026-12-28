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

import address_fix as af
import daylist
import epost_auto
import direct
import personal
import epost_list
import sellers
import evening
import order_parser as op

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "config.ini"
LOGO = HERE / "logo.png"  # 농장 로고 (이 컴퓨터에만 둠, 인터넷에 안 올림)
ORDERS_FILE = HERE / "orders.json"
SAVE_DIR = HERE / "저장된주문"
FONT = ("맑은 고딕", 11) if sys.platform == "win32" else ("TkDefaultFont", 11)

FIELDS = [  # (키, 표 제목, 폭)
    ("status", "상태", 82), ("name", "받는 분", 62), ("phone", "전화", 104), ("zip", "우편번호", 66),
    ("address", "주소", 380), ("item", "상품", 70), ("qty", "수량", 36), ("weight", "중량", 42), ("memo", "메모", 150),
    ("tracking", "송장번호", 100), ("source", "들어온 곳", 100),
]
EDITABLE = ["name", "phone", "zip", "address", "item", "qty", "weight", "memo"]
LABEL = dict((k, t) for k, t, _ in FIELDS)

# 색 (따뜻한 흰 바탕 · 먹색 · 토마토색 포인트)
BG, BAR = "#f6f5f1", "#efede7"
CARD, CARD2, ROW2, LINE = "#ffffff", "#f3f2ee", "#faf9f6", "#e4e1d9"
TEXT, MUTE, DIM = "#1b1b1d", "#77746d", "#b3b0a8"
INK, INK_HI, INK_DN = "#1c1c1e", "#333336", "#000000"
ACCENT, ACCENT_TX = "#157f41", "#ffffff"   # 농장 로고 초록
ACCENT_HI, ACCENT_DN = "#1b9150", "#0f6633"
OK_DOT = "#157f41"
SEL_BG, SEL_FG = "#dcefe2", "#1b1b1d"
# 줄 색 (배경, 글자, 설명칸 색 네모) — 서로 확실히 다르게
BAD_BG, BAD_FG, BAD_SW = "#fbd9d6", "#a3150b", "#e03123"      # 빨강: 확인 필요
FIX_BG, FIX_FG, FIX_SW = "#ffe3bf", "#8f4500", "#f59200"      # 주황: 주소 자동 수정
BUSY_BG, BUSY_FG, BUSY_SW = "#dbe8fb", "#16489a", "#2f6fd6"   # 파랑: 우체국 입력 중
DONE_BG, DONE_FG, DONE_SW = "#ecebe7", "#9a978f", "#a8a59d"   # 회색: 완료


# ───────────────────────── 설정 ─────────────────────────
def _minutes(text, default=3.0):
    try:
        return max(0.0, float(text))
    except ValueError:
        return default


def load_config():
    if not CONFIG.exists():
        shutil.copy(HERE / "config.example.ini", CONFIG)
    raw = CONFIG.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp949", errors="replace")  # 메모장이 ANSI 로 저장한 경우
    if "[address]" in text and "naver_client_id" not in text:  # 네이버 칸 덧붙임
        add = ("\n; (선택) 카카오로 못 찾을 때 네이버 지도 주소 검색으로도 찾기. 사용설명서의 '네이버 키 받기' 참고.\n"
               "naver_client_id =\nnaver_client_secret =\n")
        try:
            lines = text.splitlines()
            i = next(k for k, ln in enumerate(lines) if ln.strip().lower() == "[address]")
            j = next((k for k in range(i + 1, len(lines)) if lines[k].strip().startswith("[")), len(lines))
            lines[j:j] = add.strip("\n").split("\n") + [""]
            text = "\n".join(lines) + "\n"
            CONFIG.write_text(text, encoding="utf-8")
        except Exception:
            pass
    if "[address]" in text and "juso_key" not in text:  # 도로명주소 칸 덧붙임
        try:
            lines = text.splitlines()
            i = next(k for k, ln in enumerate(lines) if ln.strip().lower() == "[address]")
            lines[i + 1:i + 1] = ["; (선택, 무료) 카카오로 못 찾을 때 정부 도로명주소에서도 찾기. juso.go.kr 검색API 승인키를 = 뒤에 넣으세요.", "juso_key ="]
            text = "\n".join(lines) + "\n"
            CONFIG.write_text(text, encoding="utf-8")
        except Exception:
            pass
    if "[address]" not in text:  # 새 기능 설정 칸을 기존 config.ini 에 덧붙임
        add = ("\n[address]\n; 주소 오타 확인·우편번호 찾기 (카카오 지도, 무료). 사용설명서의 '카카오 키 받기' 참고.\n"
               "kakao_rest_key =\n; (선택, 무료) 정부 도로명주소 검색API 승인키\njuso_key =\n")
        try:
            with open(CONFIG, "a", encoding="utf-8") as f:
                f.write(add)
            text += add
        except Exception:
            pass
    c = configparser.ConfigParser(strict=False, interpolation=None)  # 비번에 % 가 있어도 되게
    c.read_string(text)
    g = lambda s, k, d="": c.get(s, k, fallback=d).strip()
    return {
        "token": g("telegram", "bot_token"),
        # 마지막 주문 뒤 몇 분 조용하면 주문 표를 보낼지 (config.ini [telegram] list_wait_min = 3)
        "list_wait": _minutes(g("telegram", "list_wait_min", "3")) * 60,
        # 단체방에는 앱이 스스로 글을 올리지 않음 (주문만 올리는 방). "리스트" 처럼 물으면 그때만 답함
        "group_quiet": g("telegram", "group_quiet", "yes").lower() != "no",
        "ask_address": g("telegram", "ask_address", "no").lower() == "yes",
        "allowed": set(re.findall(r"-?\d+", g("telegram", "allowed_chat_ids"))),
        "sender": {
            "name": g("sender", "name"), "phone": g("sender", "phone"),
            "zip": g("sender", "zip"), "address": g("sender", "address"),
            "weight_kg": g("order", "default_weight_kg", "5"),
            "receipt": g("epost", "receipt_loc", "오지안"),
            "personal_receipt": g("epost", "personal_receipt_loc"),  # 개인 택배의 주문접수처 (처음 등록할 때 앱이 물어봄)
            "auto_print": g("epost", "auto_print", "no").lower() == "yes",
        },
        "products": [x.strip() for x in g("order", "products").split(",") if x.strip()],
        # 중량 고르기 단추에 보일 무게들 (config.ini [order] weights = 3,5,10,15,20,25,30)
        # 한 상자 최대 무게 (config.ini [order] box_max = 10). 20kg 주문 → 10kg 송장 2장. 0 이면 나누지 않음
        "box_max": float(g("order", "box_max", "10") or 0),
        "weights": [x.strip() for x in g("order", "weights", "3,5,10,15,20,25,30").split(",") if x.strip()],
        "default_item": g("order", "default_item"),
        "url": g("epost", "url", "https://ship.epost.go.kr/ui/index.jsp"),
        "show_browser": g("epost", "show_browser", "yes").lower() != "no",
        "auto_login": g("epost", "auto_login", "no").lower() == "yes",
        "user_id": g("epost", "user_id"),
        "password": g("epost", "password"),
        "confirm": g("epost", "confirm_before_register", "yes").lower() != "no",
        "show_who": g("app", "show_who"),  # 텔레그램 주문표에서 볼 사람 (빈칸 = 지안 주문, * = 모두)
        "auto_update": g("app", "auto_update", "yes").lower() != "no",
        "naver": (g("address", "naver_client_id"), g("address", "naver_client_secret")),
        "juso": g("address", "juso_key"),
        "obsidian": g("obsidian", "vault_folder"),
        "obsidian_folder": g("obsidian", "note_folder", "송장") or "송장",
        "kakao": g("address", "kakao_rest_key") or next(
            (c.get(sec, "kakao_rest_key").strip() for sec in c.sections()
             if c.get(sec, "kakao_rest_key", fallback="").strip()), ""),  # 다른 칸에 넣어도 찾음
    }


def _version():
    """화면에 보일 버전: '97 · 2026.12.25 업데이트' (번호 + 올린 날짜)"""
    try:
        v = json.loads((HERE / "version.json").read_text(encoding="utf-8"))
        return f"{v['version']}" + (f" · {v['date']} 업데이트" if v.get("date") else "")
    except Exception:
        return "?"


# ───────────────────────── 텔레그램 ─────────────────────────
class Telegram(threading.Thread):
    """텔레그램 봇. 받은 글을 ui_q 로 넘기고, 알림을 보냅니다."""

    def __init__(self, cfg, ui_q):
        super().__init__(daemon=True)
        self.token, self.allowed, self.ui_q, self.cfg = cfg["token"], cfg["allowed"], ui_q, cfg
        self.api = f"https://api.telegram.org/bot{self.token}/"
        self.offset = None
        self.pending = {}   # 채팅방별로 모아 둔 주문 (여러 건을 한 번에 목록으로 보냄)
        self.last_in = {}

    def quiet(self, cid):
        """앱이 먼저 말을 걸지 않는 방인지 (단체방 번호는 - 로 시작)"""
        return str(cid).startswith("-") and self.cfg.get("group_quiet", True)

    def flush(self, force=False):
        """마지막 주문 뒤 정해 둔 시간(기본 3분) 동안 새 주문이 없으면 표를 한 번 보냅니다 (복사·붙여넣기 하는 동안은 기다림)."""
        wait = self.cfg.get("list_wait", 180)
        for cid in list(self.pending):
            lst = self.pending[cid]
            if self.quiet(cid):
                self.pending[cid] = []
                continue
            if lst and (force or time.time() - self.last_in.get(cid, 0) >= wait):
                self.pending[cid] = []
                for day in sorted({o["day"] for o in lst}):  # 보통 오늘 하루 (자정을 넘기면 날짜별로)
                    self.send_list(cid, day, sum(o["day"] == day for o in lst))
                for o in lst:
                    # 주소 고르기 단추는 주문마다 글이 올라와서 기본은 끔 (앱에서 두 번 눌러 고침)
                    if self.cfg.get("ask_address") and o.get("addr_cands") and not o.get("addr_ok"):
                        self.ask_address(cid, o)

    def call(self, method, **params):
        import requests
        r = requests.post(self.api + method, data=params, timeout=40)
        return r.json()

    def send(self, chat_id, text):
        try:
            return bool(self.call("sendMessage", chat_id=chat_id, text=text[:4000]).get("ok"))
        except Exception:
            return False

    def send_list(self, cid, day=None, new=0):
        """그날 받은 주문 표를 그림으로 보냅니다 (그림이 안 되면 글로). new = 방금 들어온 건수"""
        day = day or daylist.today()
        try:
            rows = daylist.get(cid, day)
        except Exception as e:
            self.send(cid, f"주문 목록을 읽지 못했어요: {e}")
            return
        if not rows:
            if day == daylist.today():
                self.send(cid, "오늘 받은 주문이 아직 없어요.")
                return
            try:  # 받은 글 기록이 없는 날은 우체국 접수 기록으로
                import history
                rows = daylist.from_labels([r for r in history.load() if r.get("date") == day])
            except Exception:
                rows = []
            if not rows:
                self.send(cid, f"{int(day[5:7])}월 {int(day[8:])}일 주문 기록이 없어요.")
                return
            self.send_rows(cid, rows, day, name="송장 목록")
            return
        self.send_rows(cid, rows, day, len(rows) - new if new else None)

    def send_rows(self, cid, rows, day, new_from=None, name="주문 목록"):
        """표를 그림으로 보냄 (안 되면 글로). 보냈으면 True"""
        cap = "📋 " + daylist.title(rows, day, name)
        sent = 0
        try:
            pics = daylist.as_images(rows, day, new_from, name)
            for i in range(0, len(pics), 10):  # 텔레그램 그림 묶음은 한 번에 10장까지
                self.send_photos(cid, pics[i:i + 10], cap)
                sent += 1
        except Exception:
            traceback.print_exc()
            if not sent:
                text, ok = daylist.as_text(rows, day, name), True
                while text:  # 텔레그램 글자 수 제한(4096)에 맞춰 줄 단위로 나눔
                    cut = len(text) if len(text) <= 3900 else (text.rfind("\n", 1, 3900) if "\n" in text[1:3900] else 3900)
                    ok = self.send(cid, text[:cut]) and ok
                    text = text[cut:].lstrip("\n")
                return ok
            return False  # 여러 장 중 일부만 감
        return True

    def send_photos(self, cid, pics, caption):
        import requests
        if len(pics) == 1:
            url, data = "sendPhoto", {"chat_id": cid, "caption": caption}
            files = {"photo": ("list.png", pics[0], "image/png")}
        else:
            media = [{"type": "photo", "media": f"attach://p{k}"} for k in range(len(pics))]
            media[0]["caption"] = caption
            url, data = "sendMediaGroup", {"chat_id": cid, "media": json.dumps(media)}
            files = {f"p{k}": (f"list{k}.png", pic, "image/png") for k, pic in enumerate(pics)}
        r = requests.post(self.api + url, data=data, files=files, timeout=90).json()
        if not r.get("ok"):
            raise RuntimeError(r.get("description", ""))

    def notify_all(self, text):
        for cid in self.allowed:
            if not self.quiet(cid):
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
                self.flush()
                wait = 10 if any(self.pending.values()) else 30
                params = {"timeout": wait, "allowed_updates": json.dumps(["message", "callback_query"])}
                if self.offset:
                    params["offset"] = self.offset
                res = self.call("getUpdates", **params)
                for u in res.get("result", []):
                    self.offset = u["update_id"] + 1
                    self.busy = True  # 이 글을 다 처리할 때까지 자동 업데이트를 미룸
                    try:
                        if u.get("callback_query"):
                            self.handle_button(u["callback_query"])
                        else:
                            self.handle(u.get("message") or {})
                    except Exception as e:  # 이 글 하나 때문에 다음 주문까지 못 받는 일이 없게. 무엇이 빠졌는지는 꼭 알림
                        traceback.print_exc()
                        text = ((u.get("message") or {}).get("text") or "").strip()
                        if text:
                            self.ui_q.put(("notify", f"❌ 텔레그램 글을 처리하지 못했어요. 표에 없으면 붙여넣기로 넣어 주세요: {text[:200]} ({e.__class__.__name__})"))
                self.busy = False
            except Exception:
                self.busy = False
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
                           "· 출력 또는 /print : 대기 중인 주문 송장 출력\n· 현황 또는 /status : 대기 건수 보기\n"
                           "· 목록 또는 /list : 오늘 받은 주문 전체를 번호 붙인 표로 보기\n"
                           "· 어제 목록, 12/23 목록 : 그날 주문 표 보기")
        elif cmd in ("/version", "버전", "버젼"):
            self.send(cid, f"버전 {_version()}")
        elif cmd in ("/print", "출력", "/출력", "송장출력"):
            self.flush(force=True)  # 모아 둔 목록 먼저 보내고 출력
            self.ui_q.put(("print", cid))
        elif daylist.asked_day(cmd):  # 목록·리스트·어제 리스트·12/23 목록
            day = daylist.asked_day(cmd)
            if day != daylist.today():
                self.send_list(cid, day)
            elif self.pending.get(cid) and not self.quiet(cid):
                self.last_in[cid] = 0
                self.flush()
            else:
                self.send_list(cid)
        elif cmd in ("/status", "현황", "/현황"):
            self.ui_q.put(("status_req", cid))
        else:
            who = msg.get("from") or {}
            me, sent_at = (cid, who.get("id")), msg.get("date") or time.time()
            titles = self.__dict__.setdefault("titles", {})  # '오프라인 판매' 만 먼저 보낸 사람: (그 글, 보낸 때)
            title, at = titles.get(me, ("", 0))
            if personal.title_only(text):  # '개인 택배' 만 먼저 보냄 → 바로 다음 주문 하나가 개인 택배
                titles[me] = (personal.NAME, sent_at)
                return
            if title == personal.NAME:
                if direct.PHONE.search(text) or direct.START.match(text) or not 0 <= sent_at - at <= personal.WAIT:
                    titles.pop(me, None)
                if personal.follows(text) and 0 <= sent_at - at <= personal.WAIT:
                    text = title + "\n" + text
                title = ""
            if direct.title_only(text):
                titles[me] = (text, sent_at)
                return
            if title and not personal.START.match(text) and 0 <= sent_at - at <= 600 and direct.follows(text) and not direct.START.match(text) \
                    and not any(o["phone"] or o["address"] for o in op.parse(text, self.cfg["products"], self.cfg["default_item"])):
                titles[me] = (title, sent_at)  # 10분 안에 이어서 보내는 것도 모두
                text = title + "\n" + text
            else:
                titles.pop(me, None) if direct.PHONE.search(text) or direct.START.match(text) else None
            text, mine = personal.split(text)  # '개인 택배' 로 시작하는 주문
            text, own = direct.split(text)  # '오프라인 판매 / 받는 곳 / 5번 20kg' = 택배 없이 보낸 것
            if own:
                name = (who.get("first_name", "") + " " + who.get("last_name", "")).strip() or who.get("username", "")
                day = datetime.fromtimestamp(msg["date"]).date() if msg.get("date") else None  # 앱이 꺼져 있던 동안 온 글도 보낸 날로
                self.ui_q.put(("direct", own, name, f"{cid}.{msg.get('message_id', time.time_ns())}", day))
            text = "\n\n".join(x for x in (text, mine and personal.NAME + "\n" + mine) if x)
            if not text:
                return
            orders = personal.parse(text, self.cfg["products"], self.cfg["default_item"])
            if group:  # 단체방에서는 전화번호나 주소가 있는 글만 주문으로 봅니다 (잡담은 무시)
                orders = [o for o in orders if o["phone"] or o["address"]]
                if not orders:
                    return
            if not orders:
                self.send(cid, "주문 내용을 찾지 못했어요.")
                return
            for o in orders:
                o["id"] = f"{time.time_ns()}"
                time.sleep(0.001)
            asis = [dict(o) for o in orders]  # 주소를 고치거나 상자로 나누기 전, 보낸 내용 그대로
            af.check_all(orders, self.cfg.get("kakao"))
            who = msg.get("from") or {}
            name = (who.get("first_name", "") + " " + who.get("last_name", "")).strip() or who.get("username", "")
            self.ui_q.put(("add", orders, f"텔레그램·{name}" if group and name else "텔레그램"))
            day = daylist.today()
            try:
                daylist.add(cid, [daylist.row(o, name, text) for o in asis], day)
            except Exception:
                traceback.print_exc()
            self.pending.setdefault(cid, []).extend(dict(o, day=day) for o in orders)  # 바로 답하지 않고 모았다가 목록으로
            self.last_in[cid] = time.time()
            self.flush()

    def ask_address(self, cid, o):
        """주소 후보를 버튼으로 보여 줍니다."""
        rows = [[{"text": f"{a}  ({z})" if z else a, "callback_data": f"a|{o['id']}|{i}"}]
                for i, (a, z) in enumerate(o["addr_cands"])]
        rows.append([{"text": "❌ 모두 아님 (컴퓨터에서 고칠게요)", "callback_data": f"a|{o['id']}|-1"}])
        try:
            self.call("sendMessage", chat_id=cid,
                      text=f"📍 {o['name']} 님 주소를 골라 주세요\n입력된 주소: {o.get('addr_orig') or o['address']}",
                      reply_markup=json.dumps({"inline_keyboard": rows}))
        except Exception:
            pass

    def handle_button(self, cq):
        data = cq.get("data") or ""
        msg = cq.get("message") or {}
        cid = str((msg.get("chat") or {}).get("id", ""))
        try:
            self.call("answerCallbackQuery", callback_query_id=cq.get("id"))
        except Exception:
            pass
        if cid not in self.allowed or not data.startswith("a|"):
            return
        _, oid, idx = data.split("|")
        self.ui_q.put(("pick", oid, int(idx), cid, msg.get("message_id")))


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
            if orders is None:  # 다시 켜기 전에 크롬을 제대로 닫음 (다음에 크롬이 안 열리는 일이 없게)
                try:
                    if self.ep:
                        self.ep.close()
                except Exception:
                    traceback.print_exc()
                self.ep = None
                self.ui_q.put(("closed",))
                continue
            if isinstance(orders, tuple):  # 우체국에서 지안 택배 찾기 (시작일, 끝일)
                self.find(Epost, *orders)
                continue
            note = lambda t: self.ui_q.put(("notify", t))
            ids = [o["id"] for o in orders]
            try:
                if self.ep is None:
                    c = self.cfg
                    self.ep = Epost(c["url"], c["show_browser"], c["user_id"], c["password"], c["auto_login"], c["confirm"])
                if self.cfg.get("kakao"):  # 우체국 검색용 지번 주소를 카카오맵에서 미리 확인
                    for o in orders:
                        if not o.get("jibun"):
                            o["jibun"] = af.lookup_jibun(o.get("address", ""), self.cfg["kakao"])
                        if o.get("jibun") and not o.get("verified"):
                            o["verified"] = [o["jibun"]]
                # 한 건 등록될 때마다 바로 저장 → 중간에 꺼져도 같은 주문을 두 번 접수하지 않음
                sender = dict(self.cfg["sender"], tell=lambda what, o: self.ui_q.put(("step", what, o.get("id"))))
                if any(o.get("personal") for o in orders):  # 개인 택배끼리만 한 번에 보냄 (print_waiting)
                    sender["receipt"] = sender["personal_receipt"]
                nums = self.ep.issue(orders, sender, note) or []
                self.ui_q.put(("done", ids, nums))
            except NotReady:
                path = save_excel(orders, "출력대기")
                self.ui_q.put(("not_ready", ids, path))
            except Exception as e:
                traceback.print_exc()
                try:
                    if self.ep:
                        self.ep.close()  # 크롬이 꼬였을 수 있으니 다음엔 새로 엽니다
                except Exception:
                    pass
                self.ep = None
                self.ui_q.put(("error", ids, str(e) or e.__class__.__name__))


    def find(self, Epost, start, end, quiet=False):
        """크롬을 새로 열어 찾고 닫음 → 등록할 때의 화면과 섞이지 않게"""
        c = self.cfg
        try:
            if self.ep:
                self.ep.close()
            self.ep = Epost(c["url"], c["show_browser"], c["user_id"], c["password"], c["auto_login"], c["confirm"], quiet=quiet)
            text = self.ep.find(start, end, "오지안", lambda t: self.ui_q.put(("find_note", t)))
            news = ("found", text)
        except Exception as e:
            traceback.print_exc()
            news = ("find_fail", str(e) or e.__class__.__name__)
        try:
            if self.ep:
                self.ep.close()
        except Exception:
            traceback.print_exc()
        self.ep = None
        self.ui_q.put(news)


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


def _resample(line, n):
    """한 줄의 색 값들을 n 개로 부드럽게 줄입니다 (면적 평균 → 글자·선이 깨지지 않음)."""
    L = len(line)
    if n >= L:
        return line[:]
    step = L / n
    out = []
    for i in range(n):
        a, b = i * step, (i + 1) * step
        acc = [0.0, 0.0, 0.0]
        j = int(a)
        while j < b and j < L:
            wgt = min(b, j + 1) - max(a, j)
            c = line[j]
            acc[0] += c[0] * wgt
            acc[1] += c[1] * wgt
            acc[2] += c[2] * wgt
            j += 1
        out.append((acc[0] / step, acc[1] / step, acc[2] / step))
    return out


def _scaled_logo(root, path, height):
    """로고를 선명하게 줄인 그림 (한 번 만들면 logo_view.png 로 저장해 다음부터 빠르게)."""
    cache = Path(path).with_name("logo_view.png")
    try:
        if cache.exists() and cache.stat().st_mtime >= Path(path).stat().st_mtime:
            img = tk.PhotoImage(master=root, file=str(cache))
            if img.height() == height:
                return img
    except Exception:
        pass
    try:  # Pillow 가 있으면 그걸로
        from PIL import Image
        im = Image.open(path).convert("RGB")
        m = 3 if min(im.size) > 40 else 0
        im = im.crop((m, m, im.width - m, im.height - m))
        im = im.resize((max(1, round(im.width * height / im.height)), height), Image.LANCZOS)
        im.save(cache)
        return tk.PhotoImage(master=root, file=str(cache))
    except Exception:
        pass
    src = tk.PhotoImage(master=root, file=str(path))
    w, h = src.width(), src.height()
    m = 3 if min(w, h) > 40 else 0
    raw = root.tk.splitlist(root.tk.call(src, "data"))
    rows = []
    for r in raw[m:h - m]:
        px = root.tk.splitlist(r)[m:w - m]
        rows.append([(int(p[1:3], 16), int(p[3:5], 16), int(p[5:7], 16)) for p in px])
    H = min(height, len(rows))
    W = max(1, round(len(rows[0]) * H / len(rows)))
    rows = [_resample(r, W) for r in rows]  # 가로로 줄이고
    cols = [_resample([r[x] for r in rows], H) for x in range(W)]  # 세로로 줄임
    out = tk.PhotoImage(master=root, width=W, height=H)
    data = " ".join("{" + " ".join("#%02x%02x%02x" % tuple(int(round(v)) for v in cols[x][y]) for x in range(W)) + "}"
                    for y in range(H))
    out.put(data, to=(0, 0))
    try:
        out.write(str(cache), format="png")
    except Exception:
        pass
    return out


def set_config(section, values):
    """config.ini 의 [section] 칸에서 주어진 줄만 바꿔 씁니다 (다른 줄은 그대로, 없으면 추가)."""
    raw = CONFIG.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp949", errors="replace")
    lines = text.splitlines()
    want = {k.lower(): v for k, v in values.items()}
    sec, start, end = None, None, len(lines)
    for i, ln in enumerate(lines):
        m = re.match(r"\s*\[(.+?)\]", ln)
        if m:
            if sec == section and end == len(lines):
                end = i
            sec = m.group(1).strip().lower()
            if sec == section and start is None:
                start = i
    if start is None:
        lines += ["", f"[{section}]"]
        start, end = len(lines) - 1, len(lines)
    done = set()
    for i in range(start + 1, end):
        m = re.match(r"\s*([A-Za-z_]+)\s*[=:]", lines[i])
        if m and m.group(1).lower() in want:
            k = m.group(1).lower()
            lines[i] = "" if k in done else f"{k} = {want[k]}"
            done.add(k)
    lines[end:end] = [f"{k} = {v}" for k, v in want.items() if k not in done]
    CONFIG.write_text("\n".join(lines) + "\n", encoding="utf-8")


def save_login(user_id, password, auto):
    """config.ini 의 [epost] 칸에 아이디/비번/자동 로그인 줄만 바꿔 씁니다."""
    set_config("epost", {"auto_login": "yes" if auto else "no", "user_id": user_id, "password": password})

def make_logo(root, path, height):
    """로고 그림을 선명하게 줄이고, 가장자리와 이어진 바탕(회색/흰색)을 투명하게 만듭니다."""
    out = _scaled_logo(root, path, height)
    W, H = out.width(), out.height()

    def px(x, y):
        v = out.get(x, y)
        return tuple(int(c) for c in (v.split() if isinstance(v, str) else v))[:3]
    corners = [px(0, 0), px(W - 1, 0), px(0, H - 1), px(W - 1, H - 1)]
    bg = tuple(sorted(c[i] for c in corners)[1] for i in range(3))

    def is_bg(c):  # 바탕색과 비슷하고 색이 거의 없는(회색·흰색) 점
        return sum(abs(c[i] - bg[i]) for i in range(3)) < 45 and max(c) - min(c) < 24
    seen = set()
    stack = [(x, y) for x in range(W) for y in (0, H - 1)] + [(x, y) for y in range(H) for x in (0, W - 1)]
    while stack:
        x, y = stack.pop()
        if (x, y) in seen or not (0 <= x < W and 0 <= y < H):
            continue
        seen.add((x, y))
        if not is_bg(px(x, y)):
            continue
        out.transparency_set(x, y, True)
        stack += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
    return out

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
        self.problems = []  # 이번 등록에서 생긴 문제들
        self.printed = False  # 이번 등록에서 라벨 [인쇄] 까지 눌렀는지
        self.root = root
        self.cfg = load_config()
        af.NAVER = self.cfg.get("naver") or ("", "")
        af.JUSO = self.cfg.get("juso") or ""
        self.ui_q = queue.Queue()
        self.orders = self.load_orders()
        try:  # 오늘 이미 받은 텔레그램 주문도 '오늘 목록' 에 (처음 한 번, 단체방 우선)
            daylist.import_today(self.orders, min(self.cfg["allowed"], key=int, default=""))
        except Exception:
            traceback.print_exc()
        self.undo_guessed()
        self._fix_old = self.reparse_missing_address()  # 예전에 주소가 메모로 간 주문 다시 읽기
        ver = _version()
        root.title(f"송장 자동 출력  (버전 {ver})")
        self.version = ver
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{min(1400, sw - 40)}x{min(900, sh - 80)}")
        root.minsize(min(1180, sw - 40), 640)  # 아래 단추가 모두 보이는 너비
        root.configure(bg=BG)
        root.option_add("*Font", FONT)
        self.style_setup()

        # ── 머리 ──
        head = tk.Frame(root, bg=BG)
        head.pack(fill="x", padx=36, pady=(12, 8))
        self.logo_lbl = tk.Label(head, bg=BG, cursor="hand2")
        self.logo_lbl.pack(side="left", padx=(0, 20))
        self.logo_lbl.bind("<Button-1>", lambda e: self.choose_logo())
        self.logo_bar = tk.Frame(head, bg=LINE, width=1, height=44)
        self.load_logo()
        left = tk.Frame(head, bg=BG)
        left.pack(side="left")
        tk.Label(left, text="송장 자동 출력", bg=BG, fg=TEXT, font=(FONT[0], 17, "bold")).pack(anchor="w")
        tk.Label(left, text=f"버전 {self.version}", bg=BG, fg=MUTE, font=(FONT[0], 11)).pack(anchor="w", pady=(2, 0))
        right = tk.Frame(head, bg=BG)
        right.pack(side="right")
        self.stats = {}
        for key, label in (("wait", "출력 대기"), ("done", "오늘 완료"), ("all", "표 전체")):
            box = tk.Frame(right, bg=BG)
            box.pack(side="left", padx=(0, 30))
            num = tk.Label(box, text="0", bg=BG, fg=ACCENT if key == "wait" else TEXT, font=(FONT[0], 17, "bold"))
            num.pack(anchor="e")
            tk.Label(box, text=label, bg=BG, fg=MUTE, font=(FONT[0], 9)).pack(anchor="e")
            self.stats[key] = num
        tg_box = tk.Frame(right, bg=BG)
        tg_box.pack(side="left", padx=(6, 0))
        self.tg_label = tk.Label(tg_box, text="○  텔레그램 꺼짐", bg=CARD, fg=MUTE, font=(FONT[0], 10),
                                 padx=16, pady=8, highlightbackground=LINE, highlightthickness=1)
        self.tg_label.pack(anchor="e")
        link = tk.Label(tg_box, text="📋 텔레그램 주문표 보기", bg=BG, fg=ACCENT, cursor="hand2", font=(FONT[0], 10, "underline"))
        link.pack(anchor="e", pady=(3, 0))  # 옆에 두면 창이 좁을 때 잘려서 아래에
        link.bind("<Button-1>", lambda e: self.daylist_window())
        self.count = tk.Label(root)  # (예전 코드 호환용, 화면에는 안 보임)
        tk.Frame(root, bg=LINE, height=1).pack(fill="x", padx=36)

        # ── 붙여넣기 카드 ──
        card = tk.Frame(root, bg=CARD, highlightbackground=LINE, highlightcolor=LINE, highlightthickness=1)
        card.pack(fill="x", padx=36, pady=(10, 0))
        top = tk.Frame(card, bg=CARD)
        top.pack(fill="x", padx=16, pady=(8, 0))
        tk.Label(top, text="주문 붙여넣기", bg=CARD, fg=TEXT, font=(FONT[0], 10, "bold")).pack(side="left")
        tk.Label(top, text="   붙여넣고 Ctrl+Enter · 여러 건은 빈 줄로 나눠요",
                 bg=CARD, fg=MUTE, font=(FONT[0], 9)).pack(side="left")
        row = tk.Frame(card, bg=CARD)
        row.pack(fill="x", padx=16, pady=(4, 10))
        self.paste = tk.Text(row, height=2, wrap="word", font=(FONT[0], 10), undo=True, bg=CARD2, fg=TEXT,
                             insertbackground=ACCENT, relief="flat", padx=8, pady=4,
                             highlightthickness=1, highlightbackground=LINE, highlightcolor=INK,
                             selectbackground=SEL_BG, selectforeground=TEXT)
        self.paste.bind("<Control-Return>", lambda e: (self.read_paste(), "break")[1])
        ttk.Button(row, text="비우기", style="Small.TButton",
                   command=lambda: self.paste.delete("1.0", "end")).pack(side="right", padx=(8, 0))
        ttk.Button(row, text="주문 읽기", style="Ink.TButton", command=self.read_paste).pack(side="right", padx=(8, 0))
        self.paste.pack(side="left", fill="x", expand=True)

        # ── 주문 표 카드 ──
        tcard = tk.Frame(root, bg=CARD, highlightbackground=LINE, highlightcolor=LINE, highlightthickness=1)
        tcard.pack(fill="both", expand=True, padx=36, pady=10)
        th = tk.Frame(tcard, bg=CARD)
        th.pack(fill="x", padx=16, pady=(10, 6))
        tk.Label(th, text="주문 목록", bg=CARD, fg=TEXT, font=(FONT[0], 12, "bold")).pack(side="left")
        tk.Label(th, text="   ☐ 눌러 체크 · 두 번 눌러 고치기 · Delete 로 지우기", bg=CARD, fg=MUTE, font=(FONT[0], 10)).pack(side="left", pady=(3, 0))
        self.kg_btn = ttk.Button(th, text="중량 ▾", style="Small.TButton", command=self.weight_menu)
        self.kg_btn.pack(side="right", padx=(6, 0))
        for txt, cmd in (("완료 정리", self.clear_done), ("다시 대기로", self.reset_selected),
                         ("삭제", self.delete_selected), ("고치기", self.edit_selected)):
            ttk.Button(th, text=txt, style="Small.TButton", command=cmd).pack(side="right", padx=(6, 0))
        # 색깔 설명 줄
        lg = tk.Frame(tcard, bg=CARD)
        lg.pack(fill="x", padx=16, pady=(0, 6))
        tk.Label(lg, text="색깔 설명", bg=CARD, fg=MUTE, font=(FONT[0], 9, "bold")).pack(side="left", padx=(0, 10))
        for sw_c, fg, txt in ((BAD_SW, BAD_FG, "빨강  확인 필요 (주소 못 찾음·빠진 항목, 등록 안 됨)"),
                              (FIX_SW, FIX_FG, "주황  주소 자동 수정 (맞는지 꼭 확인)"),
                              (BUSY_SW, BUSY_FG, "파랑  우체국 입력 중"),
                              (DONE_SW, DONE_FG, "회색  완료"),
                              (CARD, TEXT, "흰색  출력 대기")):
            sw = tk.Frame(lg, bg=sw_c, width=16, height=16, highlightbackground=sw_c if sw_c != CARD else "#8a877f",
                          highlightthickness=1)
            sw.pack(side="left", padx=(0, 6))
            sw.pack_propagate(False)
            tk.Label(lg, text=txt, bg=CARD, fg=fg, font=(FONT[0], 9, "bold")).pack(side="left", padx=(0, 16))
        tf = tk.Frame(tcard, bg=CARD)
        tf.pack(fill="both", expand=True, padx=16, pady=(0, 10))
        self.checked = set()  # 체크한 주문 id
        self.tree = ttk.Treeview(tf, columns=["chk"] + [k for k, _, _ in FIELDS], show="headings", selectmode="extended")
        self.tree.heading("chk", text="☐ 전체", anchor="center", command=self.toggle_all)
        self.tree.column("chk", width=54, stretch=False, anchor="center")
        for k, t, w in FIELDS:
            self.tree.heading(k, text=t, anchor="w")
            self.tree.column(k, width=w, stretch=(k == "memo"), anchor="w")
        sb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.tag_configure("bad", background=BAD_BG, foreground=BAD_FG)
        self.tree.tag_configure("done", background=DONE_BG, foreground=DONE_FG)
        self.tree.tag_configure("fixed", background=FIX_BG, foreground=FIX_FG)
        self.tree.tag_configure("busy", background=BUSY_BG, foreground=BUSY_FG)
        self.tree.tag_configure("odd", background=CARD)
        self.tree.tag_configure("even", background=ROW2)
        self.tree.bind("<Double-1>", self.on_double)
        self.tree.bind("<Delete>", lambda e: self.delete_selected())
        self.tree.bind("<Button-1>", self.on_click, add="+")
        self.tree.bind("<Control-a>", lambda e: (self.toggle_all(True), "break")[1])
        self.tree.bind("<space>", lambda e: (self.toggle_rows(self.tree.selection()), "break")[1])

        # ── 아래 실행 줄 ──
        bot = tk.Frame(root, bg=BG)
        opts = tk.Frame(root, bg=BG)  # 자동 누르기 체크 칸 줄 (버튼 줄 위)
        self.go_btn = ttk.Button(bot, text="우체국 등록 시작   →", style="Big.Accent.TButton", command=self.print_waiting)
        self.go_btn.pack(side="left")
        # [등록]·[라벨인쇄] 를 프로그램이 직접 누를지 (config.ini [epost] confirm_before_register)
        self.auto_var = tk.BooleanVar(value=not self.cfg["confirm"])
        tk.Checkbutton(opts, text="[등록]·[라벨인쇄] 자동으로 누르기", variable=self.auto_var, command=self.set_auto,
                       bg=BG, fg=TEXT, activebackground=BG, selectcolor=CARD, font=(FONT[0], 10),
                       bd=0, highlightthickness=0).pack(side="left")
        # 운송장출력 창의 [인쇄] 까지 누를지 (config.ini [epost] auto_print)
        self.print_var = tk.BooleanVar(value=self.cfg["sender"].get("auto_print", False))
        tk.Checkbutton(opts, text="운송장 [인쇄] 도 자동으로", variable=self.print_var, command=self.set_auto_print,
                       bg=BG, fg=TEXT, activebackground=BG, selectcolor=CARD, font=(FONT[0], 10),
                       bd=0, highlightthickness=0).pack(side="left", padx=(24, 0))
        self.upd_var = tk.BooleanVar(value=self.cfg.get("auto_update", True))
        tk.Checkbutton(opts, text="새 버전 자동으로 받기", variable=self.upd_var, command=self.set_auto_update,
                       bg=BG, fg=TEXT, activebackground=BG, selectcolor=CARD, font=(FONT[0], 10),
                       bd=0, highlightthickness=0).pack(side="left", padx=(24, 0))
        self.eve_btn = ttk.Button(opts, text="", style="Small.TButton", command=self.evening_window)
        self.eve_btn.pack(side="right")
        self.show_evening()
        ttk.Button(bot, text="설정", style="Ghost.TButton", command=lambda: open_path(CONFIG)).pack(side="right")
        ttk.Button(bot, text="점검하기", style="Ghost.TButton",
                   command=lambda: open_path(HERE / "점검하기.bat")).pack(side="right", padx=(0, 8))
        ttk.Button(bot, text="우체국 로그인", style="Ghost.TButton", command=self.login_window).pack(side="right", padx=(0, 8))
        ttk.Button(bot, text="옵시디언", style="Ghost.TButton", command=self.obsidian_window).pack(side="right", padx=(0, 8))
        self.up_btn = ttk.Button(bot, text="업데이트", style="Ghost.TButton", command=self.do_update)
        self.up_btn.pack(side="right", padx=8)
        ttk.Button(bot, text="엑셀 저장", style="Ghost.TButton", command=self.export).pack(side="right")
        ttk.Button(bot, text="접수 목록", style="Ghost.TButton", command=self.history_window).pack(side="right", padx=(0, 8))
        ttk.Button(bot, text="지안 택배", style="Ghost.TButton", command=lambda: self.history_window(jian_all=True)).pack(side="right", padx=(0, 8))
        for b in bot.winfo_children():  # 창이 작아도 버튼이 모두 보이게 글자 길이만큼만
            if b is not self.go_btn:
                b.config(width=-4)
        self.status = tk.Label(root, text="준비됐어요.", bg=BAR, fg=MUTE, anchor="w", padx=36, pady=9, font=(FONT[0], 10))
        # 창이 작아져도 아래 버튼 줄이 항상 보이도록, 표보다 먼저 자리를 잡아 둡니다
        self.status.pack(fill="x", side="bottom", before=tcard)
        bot.pack(fill="x", side="bottom", padx=36, pady=(0, 18), before=tcard)
        opts.pack(fill="x", side="bottom", padx=36, pady=(0, 8), before=tcard)

        self.worker = Worker(self.cfg, self.ui_q)
        self.worker.start()
        self.tg = None
        if self.cfg["token"]:
            self.tg = Telegram(self.cfg, self.ui_q)
            self.tg.start()
        try:  # 전에 끝난 주문이 표에 남아 있으면 지움
            if self.drop_done():
                self.save_orders()
        except Exception:
            traceback.print_exc()
        self.refresh()
        try:
            self.after_stop()
        except Exception:
            traceback.print_exc()
        self.root.after(200, self.poll)
        self.root.after(20000, self.evening_tick)
        self.root.after(60000, self.find_tick)
        self.new_data = None        # 받아서 시험까지 마친 새 버전 (쉬는 시간에 바꿈)
        self.last_act = time.time()  # 마지막으로 앱을 만지거나 주문·결과가 들어온 때
        for ev in ("<Key>", "<Button>"):
            root.bind_all(ev, self.touch, add="+")
        threading.Thread(target=self.check_update, daemon=True).start()
        self.root.after(30000, self.auto_update)
        threading.Thread(target=make_shortcut, daemon=True).start()
        self.paste.focus_set()

    def style_setup(self):
        st = ttk.Style()
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure(".", background=BG, foreground=TEXT, font=FONT)
        st.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=TEXT,
                     bordercolor=CARD, borderwidth=0, rowheight=24, font=(FONT[0], 9))
        st.map("Treeview", background=[("selected", SEL_BG)], foreground=[("selected", SEL_FG)])
        st.configure("Treeview.Heading", background=CARD, foreground=MUTE, relief="flat",
                     font=(FONT[0], 9, "bold"), padding=(6, 4), borderwidth=0,
                     bordercolor=LINE, lightcolor=CARD, darkcolor=LINE)
        st.map("Treeview.Heading", background=[("active", CARD2)])
        st.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        st.configure("Vertical.TScrollbar", background=LINE, troughcolor=CARD, bordercolor=CARD,
                     arrowcolor=MUTE, lightcolor=LINE, darkcolor=LINE, gripcount=0, arrowsize=12)
        base = dict(relief="flat", borderwidth=1, focusthickness=0, focuscolor=CARD)
        def btn(name, bg, fg, hi, dn, size, pad, border=None, bold=True):
            st.configure(name, background=bg, foreground=fg, font=(FONT[0], size, "bold" if bold else "normal"),
                         padding=pad, bordercolor=border or bg, lightcolor=border or bg, darkcolor=border or bg, **base)
            st.map(name, background=[("pressed", dn), ("active", hi)],
                   bordercolor=[("active", border or hi)], foreground=[("disabled", DIM)])
        btn("Big.Accent.TButton", ACCENT, ACCENT_TX, ACCENT_HI, ACCENT_DN, 13, (30, 13))
        btn("Ink.TButton", INK, "#ffffff", INK_HI, INK_DN, 11, (24, 10))
        btn("Ghost.TButton", CARD, TEXT, CARD2, LINE, 10, (18, 10), border=LINE)
        btn("Small.TButton", CARD2, TEXT, LINE, DIM, 10, (14, 6), bold=False)
        btn("Accent.TButton", INK, "#ffffff", INK_HI, INK_DN, 11, (22, 10))
        st.configure("TLabel", background=BG, foreground=TEXT)
        st.configure("TEntry", fieldbackground=CARD, foreground=TEXT, insertcolor=TEXT,
                     bordercolor=LINE, lightcolor=LINE, darkcolor=LINE, padding=8)

    # 저장/불러오기
    def load_orders(self):
        for f in (ORDERS_FILE, ORDERS_FILE.with_name(ORDERS_FILE.name + ".bak")):  # 파일이 깨졌으면 바로 앞 저장본으로
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                for o in data:
                    self.settle(o)
                return data
            except Exception:
                continue
        return []

    @staticmethod
    def settle(o):
        """등록하다 멈춘 주문의 상태를 정합니다. 이미 등록된 것은 완료, 알 수 없으면 확인할 때까지 등록하지 않음."""
        if o.get("status") != "처리중":
            return
        step = o.pop("step", "")
        o["status"] = "완료" if step == "registered" else "대기"
        if step == "registered":
            o["late"] = True  # 접수 목록에 아직 안 적음
        if step == "clicking":  # [등록] 을 누르는 중에 멈춤 → 등록됐을 수도 있음
            o["maybe"] = True

    def save_orders(self):
        try:  # 다 쓴 뒤 바꿔치기 → 쓰다가 꺼져도 주문이 사라지지 않음
            tmp = ORDERS_FILE.with_name(ORDERS_FILE.name + ".tmp")
            tmp.write_text(json.dumps(self.orders, ensure_ascii=False, indent=1), encoding="utf-8")
            if ORDERS_FILE.exists():
                shutil.copyfile(ORDERS_FILE, ORDERS_FILE.with_name(ORDERS_FILE.name + ".bak"))
            os.replace(tmp, ORDERS_FILE)
        except Exception as e:
            traceback.print_exc()
            if hasattr(self, "status"):
                self.say(f"⚠️ 주문을 저장하지 못했어요 (디스크·백신 확인): {e}")
        self.sync_obsidian()

    def sync_obsidian(self):
        """옵시디언 보관함이 설정돼 있으면 오늘 송장 기록 노트를 갱신합니다."""
        vault = self.cfg.get("obsidian")
        if not vault:
            return
        try:
            import obsidian_log
            obsidian_log.sync(self.orders, vault, self.cfg.get("obsidian_folder") or "송장")
            self._obs_err = ""
        except Exception as e:
            if getattr(self, "_obs_err", "") != str(e):
                self._obs_err = str(e)
                try:
                    self.say(f"옵시디언 기록을 못 썼어요: {e}")
                except Exception:
                    pass

    def daylist_window(self):
        """텔레그램으로 받은 주문을 보낸 내용 그대로 보여 주는 창 (텔레그램에 보내는 표와 같은 모양). 새 주문이 오면 저절로 바뀝니다."""
        old = getattr(self, "day_win", None)
        if old is not None and old.winfo_exists():
            old.lift()
            old.focus_force()
            return old
        win = self.day_win = tk.Toplevel(self.root)
        win.title("텔레그램 주문표")
        win.configure(bg=CARD)
        win.geometry(f"{min(1000, win.winfo_screenwidth() - 60)}x{min(760, win.winfo_screenheight() - 110)}")
        top = tk.Frame(win, bg=CARD, padx=24)
        top.pack(fill="x", pady=(18, 8))
        head = tk.Label(top, text="", bg=CARD, fg=TEXT, font=(FONT[0], 16, "bold"))
        head.pack(side="left")
        ttk.Button(top, text="닫기", style="Small.TButton", command=win.destroy).pack(side="right")

        def excel():
            try:
                p = daylist.save_excel(SAVE_DIR, chosen())
            except Exception as e:
                messagebox.showerror("텔레그램 주문표", f"엑셀로 저장하지 못했어요: {e}", parent=win)
                return
            self.say(f"텔레그램 주문 기록을 엑셀로 저장했어요: {p.name}")
            open_path(p)
        ttk.Button(top, text="기록 엑셀", style="Small.TButton", command=excel).pack(side="right", padx=(0, 8))
        pick = ttk.Combobox(top, state="readonly", width=12, font=(FONT[0], 10))
        pick.pack(side="right", padx=(8, 12))
        tk.Label(top, text="날짜", bg=CARD, fg=MUTE, font=(FONT[0], 10)).pack(side="right")
        ALL, NONAME = "모두", "(이름 없음)"
        whos = ttk.Combobox(top, state="readonly", width=14, font=(FONT[0], 10))
        whos.pack(side="right", padx=(8, 12))
        tk.Label(top, text="올린 사람", bg=CARD, fg=MUTE, font=(FONT[0], 10)).pack(side="right")

        def chosen():
            """고른 사람 (모두면 None)"""
            w = whos.get()
            return None if w in ("", ALL) else "" if w == NONAME else w

        def fill_people():
            names = daylist.people()
            jian = bool(daylist.days(daylist.JIAN))
            whos.configure(values=[ALL] + [daylist.JIAN] * jian + [n or NONAME for n in names])
            want = self.cfg.get("show_who") or ""
            if not whos.get():
                if want in ("", daylist.JIAN):
                    whos.set(daylist.JIAN if jian else ALL)
                else:
                    whos.set(want if want in names or want == NONAME else ALL)

        def on_who(*_):
            self.cfg["show_who"] = w = "*" if whos.get() == ALL else whos.get()
            state["stamp"] = None  # 다시 읽어 그림
            read()
            try:
                set_config("app", {"show_who": w})
            except Exception:
                traceback.print_exc()  # 다음에 켤 때 기억 못 할 뿐
        sums = tk.Label(win, text="", bg=CARD, fg=TEXT, justify="left", anchor="w", wraplength=930, font=(FONT[0], 11))
        sums.pack(fill="x", padx=24, pady=(0, 10))
        area = tk.Frame(win, bg=CARD)
        area.pack(fill="both", expand=True, padx=(24, 8), pady=(0, 18))
        cv = tk.Canvas(area, bg=CARD, highlightthickness=0)
        sb = ttk.Scrollbar(area, orient="vertical", command=cv.yview)
        cv.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        cv.pack(side="left", fill="both", expand=True)
        body = tk.Frame(cv, bg=LINE)
        item = cv.create_window(0, 0, window=body, anchor="nw")
        addr = []  # 창 너비에 맞춰 주소 줄바꿈

        def fit(e=None):
            w = max(cv.winfo_width(), 700)
            cv.itemconfigure(item, width=w)
            for lb in addr:
                lb.configure(wraplength=max(160, w - 580))
        cv.bind("<Configure>", fit)
        body.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))

        def wheel(e):
            if body.winfo_height() > cv.winfo_height():
                cv.yview_scroll(-1 if e.delta > 0 else 1, "units")
        cv.configure(yscrollincrement=40)
        win.bind("<MouseWheel>", wheel)
        RED, GREEN, KIND = "#c0281c", "#176b3a", "#a8321f"
        state = {"stamp": None, "days": []}

        def draw():
            for c in body.winfo_children():
                c.destroy()
            addr.clear()
            day = pick.get()
            rows = dict(state["days"]).get(day, [])
            if not rows:
                head.config(text="텔레그램 주문표")
                sums.config(text="아직 받은 주문이 없어요. 텔레그램에 주문이 올라오면 여기에 나와요.")
                body.configure(height=1)
                return
            head.config(text=daylist.title(rows, day))
            sums.config(text=daylist._sums(rows))

            def cell(r, c, lines, bg, center=False):
                f = tk.Frame(body, bg=bg, padx=10, pady=8)
                f.grid(row=r, column=c, sticky="nsew", pady=(0, 1))
                for text, fg, size, bold in lines:
                    lb = tk.Label(f, text=text, bg=bg, fg=fg, justify="left", font=(FONT[0], size, "bold" if bold else "normal"))
                    lb.pack(anchor="center" if center else "w")
                    if c == 2 and r:
                        addr.append(lb)
            for c, (t, w) in enumerate((("번호", 60), ("받는 분", 190), ("주소", 200), ("토마토 종류", 170), ("무게", 90))):
                body.columnconfigure(c, minsize=w, weight=1 if c == 2 else 0)
                cell(0, c, [(t, "#ffffff", 10, True)], GREEN)
            for i, r in enumerate(rows):
                k = daylist.kind(r)
                cell(i + 1, 0, [(str(i + 1), TEXT, 13, True)], CARD, True)
                cell(i + 1, 1, [(r["name"] or "이름 없음", TEXT if r["name"] else RED, 12, True),
                                (r["phone"] or "전화번호 없음", MUTE if r["phone"] else RED, 10, not r["phone"])], CARD)
                cell(i + 1, 2, [(r["address"] or "주소 없음", TEXT if r["address"] else RED, 12, False)]
                     + [(t, RED if red else MUTE, 10, red) for t, red in daylist.notes_of(rows, i)], CARD)
                cell(i + 1, 3, [(k, RED if k == daylist.NO_KIND else KIND, 13, True)], CARD)
                cell(i + 1, 4, [(r["weight"] + "kg" if r["weight"] else "없음", TEXT if r["weight"] else RED, 13, True)], CARD)
            fit()

        def read():
            """기록이 바뀌었을 때만 다시 그림"""
            try:
                stamp = daylist.DATA.stat().st_mtime_ns if daylist.DATA.exists() else 0
                if stamp != state["stamp"]:
                    newest = state["days"][0][0] if state["days"] else ""
                    fill_people()
                    state["days"] = daylist.days(chosen())
                    state["stamp"] = stamp
                    names = [d for d, _ in state["days"]]
                    follow = not pick.get() or pick.get() == newest  # 최근 날짜를 보고 있었으면 새 날짜로 따라감
                    pick.configure(values=names)
                    if follow or pick.get() not in names:
                        pick.set(names[0] if names else "")
                    draw()
            except Exception as e:
                sums.config(text=f"주문표를 읽지 못했어요: {e}")

        def load():
            if win.winfo_exists():
                read()
                win.after(3000, load)
        whos.bind("<<ComboboxSelected>>", on_who)
        pick.bind("<<ComboboxSelected>>", lambda e: (draw(), cv.yview_moveto(0)))
        load()
        return win

    def history_window(self, jian_all=False):
        """우체국에 실제로 접수된 주문을 날짜별로 보고 엑셀로 저장하는 창. jian_all: 지안 택배를 모든 날짜 한 번에"""
        import history
        try:
            history.import_old(self.orders)
            app_rows = history.fill_original(history.load(), self.orders)
            every = epost_list.combined(app_rows, every=True)  # 앱 기록 + 우체국 목록에서 찾아온 것
        except Exception as e:
            messagebox.showerror("접수 목록", f"접수 기록을 읽지 못했어요: {e}")
            return
        win = tk.Toplevel(self.root)
        days = []
        win.title("지안 택배" if jian_all else "접수 목록")
        win.configure(bg=CARD, padx=24, pady=20)
        wide = min(1640, win.winfo_screenwidth() - 40)  # 주소가 잘리지 않게 화면에 맞춰 넓게
        high = min(760, win.winfo_screenheight() - 120)
        win.geometry(f"{wide}x{high}+{(win.winfo_screenwidth() - wide) // 2}+30")
        win.transient(self.root)
        tk.Label(win, text="지안 택배 모두 보기" if jian_all else "우체국에 접수된 주문 (날짜별)", bg=CARD, fg=TEXT, font=(FONT[0], 13, "bold")).pack(anchor="w")
        info = tk.Label(win, text="", bg=CARD, fg=MUTE, font=(FONT[0], 9))
        info.pack(anchor="w", pady=(4, 8))
        sbar = tk.Frame(win, bg=CARD)
        sbar.pack(fill="x", pady=(0, 10))
        tk.Label(sbar, text="찾기", bg=CARD, fg=TEXT, font=(FONT[0], 10, "bold")).pack(side="left", padx=(0, 8))
        find = ttk.Entry(sbar, width=28)
        find.pack(side="left")
        ttk.Button(sbar, text="지우기", style="Small.TButton",
                   command=lambda: (find.delete(0, "end"), on_find(), find.focus_set())).pack(side="left", padx=8)
        jian = tk.BooleanVar(win, value=jian_all)
        tk.Checkbutton(sbar, text="지안 주문만", variable=jian, command=lambda: fill(), bg=CARD, fg=TEXT, activebackground=CARD,
                       selectcolor=CARD, font=(FONT[0], 10), bd=0, highlightthickness=0).pack(side="right")
        tk.Label(sbar, text="이름, 전화번호(뒤 4자리도 돼요), 주소, K번호로 모든 날짜에서 찾아요.", bg=CARD, fg=MUTE, font=(FONT[0], 9)).pack(side="left")
        bar = tk.Frame(win, bg=CARD)
        bar.pack(side="bottom", fill="x", pady=(14, 0))
        whole_row = tk.Label(win, text="", bg=CARD2, fg=TEXT, anchor="w", justify="left", padx=12, pady=8, font=(FONT[0], 11))
        whole_row.pack(side="bottom", fill="x", pady=(10, 0))
        whole_row.bind("<Configure>", lambda e: whole_row.config(wraplength=max(200, e.width - 24)))
        body = tk.Frame(win, bg=CARD)
        body.pack(fill="both", expand=True)

        def table(parent, cols, mode):
            box = tk.Frame(parent, bg=CARD)
            t = ttk.Treeview(box, columns=[c[0] for c in cols], show="headings", selectmode=mode)
            for k, label, w in cols:
                t.heading(k, text=label)
                t.column(k, width=w, minwidth=40, stretch=k == "address", anchor="w")
            sb = ttk.Scrollbar(box, orient="vertical", command=t.yview)
            t.configure(yscrollcommand=sb.set)
            sb.pack(side="right", fill="y")
            t.pack(side="left", fill="both", expand=True)
            return box, t
        lbox, left = table(body, (("date", "접수일", 100), ("n", "송장", 50), ("kg", "무게", 70)), "extended")
        rbox, right = table(body, (("no", "번호", 42), ("date", "접수일", 84), ("name", "받는 분", 100), ("phone", "전화번호", 110), ("address", "주소 (보낸 그대로)", 220),
                                   ("kind", "토마토 종류", 90), ("weight", "주문 무게", 65), ("labels", "송장", 45), ("memo", "메모", 110),
                                   ("printed", "상태", 72), ("tracking", "송장번호", 108)), "browse")
        right.tag_configure("yet", foreground=BAD_FG)
        right.tag_configure("only", foreground=FIX_FG)
        lbox.pack(side="left", fill="y", padx=(0, 14))
        rbox.pack(side="left", fill="both", expand=True)

        def fill(whole=False):
            """왼쪽 날짜들을 다시 채움. 고른 날짜는 그대로, whole 이면 모든 날짜"""
            keep = set(left.selection())
            days[:] = history.by_day([r for r in every if daylist.is_jian(r)] if jian.get() else every)
            left.delete(*left.get_children())
            for d, rs in days:
                left.insert("", "end", iid=d, values=(d, f"{len(epost_list.sent(rs))}장", f"{history.kg(epost_list.sent(rs))}kg"))
            want = [d for d, _ in days if whole or d in keep] or [d for d, _ in days[:1]]
            if not query():
                left.selection_set(want)
            show()

        def reload():
            nonlocal every
            every = epost_list.combined(app_rows, every=True)
            fill(jian_all)

        def query():
            return find.get().strip()

        def on_day(*_):
            if left.selection() and query():  # 날짜를 누르면 찾기를 끝냄
                find.delete(0, "end")
            show()

        def on_find(*_):
            if query():
                left.selection_set(())
            elif days and not left.selection():
                left.selection_set([d for d, _ in days] if jian_all else days[0][0])
            show()

        def picked():
            """찾는 중이면 찾은 것, 아니면 고른 날짜의 것"""
            if query():
                rows = history.find([r for _, rs in days for r in rs], query())
            else:
                sel = set(left.selection())
                rows = [r for d, rs in days if d in sel for r in rs]
            return rows

        def show(*_):
            right.delete(*right.get_children())
            rows = picked()
            orders = history.orders_of(rows)
            made = epost_list.sent(rows)  # 실제로 보낸 것만 셈
            yet = "".join(f" · {word} {n}장" for k, word in ((epost_list.NOT_YET, "미출력"), ("출력만", "출력만 하고 안 보낸 것"))
                          for n in [sum(epost_list.one(r) == k for r in rows)] if n)
            whole = len(days) > 1 and len(left.selection()) == len(days)
            if query() or whole:
                orders.reverse()  # 최근 주문부터
            for i, r in enumerate(orders, 1):
                state = epost_list.state(r["recs"])
                right.insert("", "end", tags=("yet",) if epost_list.NOT_YET in state else ("only",) if "출력만" in state else (), values=(i, r["date"], r["name"], r["phone"], r["address"], r["kind"], f"{r['weight']}kg" if r["weight"] else "",
                                                f"{r['labels']}장", daylist._extra(r), state,
                                                ", ".join(x["tracking"] for x in r["recs"] if x.get("tracking"))))
            old = " · 예전 주문은 '주문 들어온 날짜'로 넣었어요" if any(r.get("note") == history.OLD for r in rows) else ""
            if query():
                info.config(text=f"'{query()}' 찾음: 주문 {len(orders)}건 · 송장 {len(made)}장 · {history.kg(made)}kg{yet} · 마지막 접수 {orders[0]['date']}{old}"
                            if orders else f"'{query()}' (으)로 접수된 주문이 없어요. 이름 일부나 전화번호 뒤 4자리로도 찾아보세요.")
                return
            info.config(text=f"{'모든 날짜' if whole else '고른 날'}: 주문 {len(orders)}건 · 송장 {len(made)}장 · {history.kg(made)}kg{yet}{old}" if days else
                        "아직 지안 택배 기록이 없어요. 아래 [우체국에서 찾아오기] 를 눌러 주세요." if jian.get() else
                        "아직 기록이 없어요. 지금부터 우체국에 등록되는 주문이 날짜별로 쌓여요.")

        def excel(rows, tag):
            rows = epost_list.sent(rows)
            if not rows:
                messagebox.showinfo("접수 목록", "저장할 주문이 없어요.", parent=win)
                return
            try:
                p = history.save_excel(rows, SAVE_DIR, tag)
            except Exception as e:
                messagebox.showerror("접수 목록", f"엑셀로 저장하지 못했어요: {e}", parent=win)
                return
            self.say(f"접수 목록을 엑셀로 저장했어요: {p.name}")
            open_path(p)
        def to_telegram():
            sel = left.selection()
            if len(sel) != 1:
                messagebox.showinfo("텔레그램", "올릴 날짜를 하나만 골라 주세요.", parent=win)
                return
            if not self.tg or not self.cfg["allowed"]:
                messagebox.showinfo("텔레그램", "텔레그램이 연결돼 있지 않아요.", parent=win)
                return
            day, rows = sel[0], daylist.from_labels([r for r in picked() if r.get("source") != epost_list.LISTED])
            if not rows:
                return messagebox.showinfo("텔레그램", "이 날은 앱으로 등록한 주문이 없어요.", parent=win)
            if not messagebox.askyesno("텔레그램", f"{daylist.title(rows, day, '송장 목록')}\n\n이 표를 텔레그램 방에 올릴까요?", parent=win):
                return
            tg_btn.config(state="disabled")
            self.say("텔레그램에 표를 올리는 중…")
            cid = min(self.cfg["allowed"], key=int)  # 단체방(- 번호)이 있으면 단체방에

            def work():
                ok = self.tg.send_rows(cid, rows, day, name="송장 목록")
                self.ui_q.put(("tg_sent", ok, tg_btn))
            threading.Thread(target=work, daemon=True).start()
        def on_row(*_):
            v = right.item(right.selection()[0], "values") if right.selection() else ()
            whole_row.config(text="   ".join(x for x in (v[2], v[3], v[4], v[8], "상태: " + v[9], v[10] and "송장번호 " + v[10]) if x) if v else "줄을 누르면 주소 전체가 여기에 보여요.")
        right.bind("<<TreeviewSelect>>", on_row)
        on_row()
        win.whole_row = whole_row
        left.bind("<<TreeviewSelect>>", on_day)
        find.bind("<KeyRelease>", on_find)
        win.find, win.jian = find, jian
        ttk.Button(bar, text="닫기", style="Small.TButton", command=win.destroy).pack(side="right")
        ttk.Button(bar, text="전체 엑셀", style="Small.TButton",
                   command=lambda: excel([r for _, rs in days for r in rs], "지안" if jian.get() else "전체")).pack(side="right", padx=(0, 4))
        ttk.Button(bar, text="보이는 것 엑셀", style="Ink.TButton",
                   command=lambda: excel(picked(), "검색" if query() else left.selection()[0] if len(left.selection()) == 1 else "고른날")
                   ).pack(side="right", padx=(0, 4))
        tg_btn = ttk.Button(bar, text="텔레그램에 올리기", style="Small.TButton", command=to_telegram)
        tg_btn.pack(side="right", padx=(0, 4))
        ttk.Button(bar, text="생산량 보기", style="Ink.TButton",
                   command=lambda: self.production_window(app_rows, win)).pack(side="right", padx=(0, 4))
        ttk.Button(bar, text="모든 날짜", style="Small.TButton",
                   command=lambda: (find.delete(0, "end"), fill(True))).pack(side="left")
        ttk.Button(bar, text="우체국에서 찾아오기", style="Small.TButton",
                   command=lambda: self.epost_list_window(app_rows, reload, win)).pack(side="left", padx=8)
        ttk.Button(bar, text="판매처별 실적", style="Small.TButton",
                   command=lambda: self.sellers_window(app_rows, win)).pack(side="left")
        win.reload, win.fill, win.info = reload, fill, info
        if jian_all:
            tk.Label(win, text=epost_auto.told() + (" · 매일 저녁 저절로 찾아와요" if epost_auto.load()["on"] else ""),
                     bg=CARD, fg=MUTE, font=(FONT[0], 9)).place(relx=1.0, y=4, anchor="ne")
        fill(jian_all)
        find.focus_set()
        return win, left, right

    def production_window(self, rows, parent=None):
        """우체국에 접수한 택배의 날짜별·종류별 생산량 (최근 달·최근 날짜가 위)"""
        import history
        win = tk.Toplevel(self.root)
        win.title("택배 생산량")
        win.configure(bg=CARD, padx=24, pady=20)
        win.geometry(f"{min(980, win.winfo_screenwidth() - 60)}x{min(600, win.winfo_screenheight() - 120)}")
        win.transient(parent or self.root)
        top = tk.Frame(win, bg=CARD)
        top.pack(fill="x")
        tk.Label(top, text="택배 생산량 (날짜별)", bg=CARD, fg=TEXT, font=(FONT[0], 14, "bold")).pack(side="left")
        app_rows, rows = rows, epost_list.combined(rows)  # 앱을 쓰기 전 택배는 우체국 목록에서
        jian = tk.BooleanVar(win, value=not rows or any(daylist.is_jian(r) for r in rows))
        tk.Checkbutton(top, text="지안 주문만", variable=jian, command=lambda: show(), bg=CARD, fg=TEXT, activebackground=CARD,
                       selectcolor=CARD, font=(FONT[0], 10), bd=0, highlightthickness=0).pack(side="right")
        tk.Label(win, text="종류와 박스는 우체국에 접수한 택배만이에요 (송장 1장 = 1박스). 오프라인 판매는 옆 칸에 따로 나와요.", bg=CARD, fg=MUTE,
                 font=(FONT[0], 10)).pack(anchor="w", pady=(2, 10))
        bar = tk.Frame(win, bg=CARD)
        bar.pack(side="bottom", fill="x", pady=(12, 0))
        area = tk.Frame(win, bg=CARD)
        area.pack(fill="both", expand=True)
        t = ttk.Treeview(area, show="headings", selectmode="browse")
        sy = ttk.Scrollbar(area, orient="vertical", command=t.yview)
        sx = ttk.Scrollbar(area, orient="horizontal", command=t.xview)
        t.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        sy.pack(side="right", fill="y")
        sx.pack(side="bottom", fill="x")
        t.pack(side="left", fill="both", expand=True)
        t.tag_configure("sum", background="#e3efe6", font=(FONT[0], 10, "bold"))

        def picked():
            return [r for r in rows if daylist.is_jian(r)] if jian.get() else rows

        def show():
            kinds, lines = history.production(history.orders_of(picked()) + direct.orders())
            t.delete(*t.get_children())
            off = any(history.DIRECT in x[1] for x in lines)
            heads = ["날짜"] + kinds + (["택배 kg", "오프라인 kg", "모두 kg"] if off else ["합계 kg"]) + (["택배 박스", "택배 주문"] if off else ["박스", "주문"])
            t.configure(columns=[str(i) for i in range(len(heads))])
            for i, h in enumerate(heads):
                t.heading(str(i), text=h, anchor="w" if i == 0 else "e")
                t.column(str(i), width=130 if i == 0 else 84, minwidth=70, stretch=False, anchor="w" if i == 0 else "e")
            for name, each, total, boxes, n, is_sum in reversed(lines):
                t.insert("", "end", tags=("sum",) if is_sum else (),
                         values=[name] + [f"{each[k]:g}" if each.get(k) else "-" for k in kinds]
                         + ([f"{total - each.get(history.DIRECT, 0):g}", f"{each.get(history.DIRECT, 0):g}"] if off else []) + [f"{total:g}", boxes, n])
            note.config(text="" if lines else "아직 접수한 지안 주문이 없어요." if jian.get() else "아직 접수한 주문이 없어요.")

        def excel():
            if not picked() and not direct.good():
                return
            try:
                p = history.save_excel(picked(), SAVE_DIR, "생산량_지안" if jian.get() else "생산량", direct.orders())
            except Exception as e:
                messagebox.showerror("택배 생산량", f"엑셀로 저장하지 못했어요: {e}", parent=win)
                return
            self.say(f"생산량을 엑셀로 저장했어요: {p.name}")
            open_path(p)
        note = tk.Label(bar, text="", bg=CARD, fg=MUTE, font=(FONT[0], 10))
        note.pack(side="left")
        ttk.Button(bar, text="닫기", style="Small.TButton", command=win.destroy).pack(side="right")
        ttk.Button(bar, text="엑셀로 저장", style="Small.TButton", command=excel).pack(side="right", padx=(0, 8))

        def reload():
            nonlocal rows
            rows = epost_list.combined(app_rows)
            show()
        ttk.Button(bar, text="우체국 목록 넣기", style="Ink.TButton",
                   command=lambda: self.epost_list_window(app_rows, reload, win)).pack(side="right", padx=(0, 8))
        ttk.Button(bar, text="오프라인 판매", style="Small.TButton", command=lambda: self.direct_window(show, win)).pack(side="right", padx=(0, 8))
        show()
        win.table, win.jian, win.show, win.excel = t, jian, show, excel
        return win

    def find_tick(self):
        """1분마다: 저절로 찾아올 때가 됐고 앱이 쉬는 중이면, 창을 띄우지 않고 지안 택배를 찾아옴"""
        try:
            if not getattr(self, "finding", False) and epost_auto.due() and self.resting():
                self.finding, self.on_found = True, self.auto_found
                self.worker.jobs.put((epost_auto.start(), datetime.now().date(), True))
        except Exception:
            self.finding = False
            traceback.print_exc()
        self.root.after(60000, self.find_tick)

    def auto_found(self, kind, text):
        if kind == "find_note":
            return
        import history
        ok = kind == "found"
        try:
            if ok:
                text = epost_list.add(text, history.load(), whole=epost_auto.start()) if text else "새로 보낸 오지안 택배가 없어요."
            epost_auto.done(ok, text)
            self.month_end()
        except Exception as e:
            traceback.print_exc()
            ok, text = False, str(e)
            epost_auto.done(False, text)
        self.say(("우체국에서 지안 택배를 찾아왔어요: " if ok else "지안 택배를 찾아오지 못했어요: ") + text.splitlines()[0])

    def month_end(self):
        """우체국에서 찾아온 바로 뒤: 끝난 달의 판매처별 집계를 엑셀로 저장"""
        import history
        s = epost_auto.load()
        if not s["ok"] or s["ok"] != s["tried"]:  # 출하 확인까지 된 것만
            return
        try:
            new = sellers.close_months(self.jian_sent(history.load()), SAVE_DIR)
        except Exception:
            return traceback.print_exc()
        if new:
            self.say(f"{', '.join(new)} 월별 집계를 저장했어요: 저장된주문 폴더의 월별집계_{new[-1]}.xlsx")

    @staticmethod
    def jian_sent(app_rows):
        return [r for r in epost_list.combined(app_rows) if daylist.is_jian(r)]

    def sellers_window(self, app_rows, parent=None):
        """판매처별(쿠팡·네이버 등) 보낸 실적: 매월 집계와 날짜별"""
        win = tk.Toplevel(self.root)
        win.title("판매처별 실적")
        win.configure(bg=CARD, padx=24, pady=20)
        win.geometry(f"{min(1180, win.winfo_screenwidth() - 60)}x{min(640, win.winfo_screenheight() - 120)}")
        win.transient(parent or self.root)
        top = tk.Frame(win, bg=CARD)
        top.pack(fill="x")
        tk.Label(top, text="판매처별 보낸 실적", bg=CARD, fg=TEXT, font=(FONT[0], 14, "bold")).pack(side="left")
        month = tk.BooleanVar(win, value=True)
        for text, v in (("날짜별", False), ("매월 집계", True)):
            tk.Radiobutton(top, text=text, variable=month, value=v, command=lambda: show(), bg=CARD, fg=TEXT, activebackground=CARD,
                           selectcolor=CARD, font=(FONT[0], 10), bd=0, highlightthickness=0).pack(side="right", padx=(8, 0))
        tk.Label(win, text="종류마다 보낸 박스 수예요. 우체국에 2kg 으로 적힌 것은 5kg (내용품정보에 2.5kg 이 있으면 2.5kg) 으로 세요.",
                 bg=CARD, fg=MUTE, font=(FONT[0], 10)).pack(anchor="w", pady=(2, 10))
        bar = tk.Frame(win, bg=CARD)
        bar.pack(side="bottom", fill="x", pady=(12, 0))
        note = tk.Label(win, text="", bg=CARD, fg=MUTE, font=(FONT[0], 9))
        note.pack(side="bottom", anchor="w", pady=(8, 0))
        area = tk.Frame(win, bg=CARD)
        area.pack(fill="both", expand=True)
        t = ttk.Treeview(area, show="headings", selectmode="browse")
        sy = ttk.Scrollbar(area, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=sy.set)
        sy.pack(side="right", fill="y")
        t.pack(side="left", fill="both", expand=True)
        t.tag_configure("sum", background="#e3efe6", font=(FONT[0], 10, "bold"))
        t.tag_configure("all", background="#d3e6d9", font=(FONT[0], 10, "bold"))

        def show():
            t.delete(*t.get_children())
            heads, lines = sellers.table(self.jian_sent(app_rows), month.get())
            t.configure(columns=[str(i) for i in range(len(heads))])
            for i, h in enumerate(heads):
                t.heading(str(i), text=h, anchor="w" if i < 2 else "e")
                t.column(str(i), width=(80, 130)[i] if i < 2 else 90, minwidth=60, stretch=i == 1, anchor="w" if i < 2 else "e")
            for v, kind in lines:
                t.insert("", "end", tags=(kind,) if kind else (), values=v[:2] + [n or "-" for n in v[2:-2]] + [v[-2], f"{v[-1]:g}"])
            note.config(text=(epost_auto.told() + " · 월말 저녁에 그 달 집계를 엑셀로 저절로 저장해요") if sellers.load() else
                        "아직 다른 판매처 택배가 없어요. [우체국에서 찾아오기] 를 누르면 채워져요.")

        def excel():
            try:
                p = sellers.save_excel(self.jian_sent(app_rows), SAVE_DIR / f"판매처별실적_{datetime.now():%Y%m%d_%H%M%S}.xlsx")
            except Exception as e:
                return messagebox.showerror("판매처별 실적", f"엑셀로 저장하지 못했어요: {e}", parent=win)
            self.say(f"판매처별 실적을 엑셀로 저장했어요: {p.name}")
            open_path(p)
        ttk.Button(bar, text="닫기", style="Small.TButton", command=win.destroy).pack(side="right")
        ttk.Button(bar, text="엑셀로 저장", style="Ink.TButton", command=excel).pack(side="right", padx=(0, 8))
        ttk.Button(bar, text="우체국에서 찾아오기", style="Small.TButton",
                   command=lambda: self.epost_list_window(app_rows, show, win)).pack(side="left")
        ttk.Button(bar, text="오프라인 판매", style="Small.TButton", command=lambda: self.direct_window(show, win)).pack(side="left", padx=8)
        show()
        win.table, win.month, win.show, win.excel, win.note = t, month, show, excel, note
        return win

    def epost_list_window(self, app_rows, done, parent):
        """우체국에서 지안 택배 목록을 찾아오거나, 복사한 목록을 붙여넣는 창"""
        win = tk.Toplevel(self.root)
        win.title("우체국 목록 넣기")
        win.configure(bg=CARD, padx=24, pady=20)
        win.transient(parent)
        tk.Label(win, text="우체국에서 지안 택배 찾아오기", bg=CARD, fg=TEXT, font=(FONT[0], 14, "bold")).pack(anchor="w")
        tk.Label(win, text="크롬이 열려 [운송장출력] 과 [우체국접수현황] 을 맞춰 보고, 끝나면 저절로 닫혀요. 인쇄는 하지 않아요.",
                 bg=CARD, fg=MUTE, justify="left", font=(FONT[0], 10)).pack(anchor="w", pady=(4, 8))
        top = tk.Frame(win, bg=CARD)
        top.pack(anchor="w", pady=(0, 8))
        since = tk.StringVar(win, value=f"{datetime.now():%Y-%m}-01")
        ttk.Entry(top, textvariable=since, width=12).pack(side="left")
        tk.Label(top, text="부터 오늘까지", bg=CARD, fg=TEXT, font=(FONT[0], 10)).pack(side="left", padx=(6, 12))
        go = ttk.Button(top, text="찾아오기", style="Ink.TButton")
        go.pack(side="left")
        auto = tk.BooleanVar(win, value=bool(epost_auto.load()["on"]))
        tk.Checkbutton(win, text="매일 저녁 6시가 지나면 저절로 찾아오기 (창이 뜨지 않아요)", variable=auto, command=lambda: epost_auto.save(on=bool(auto.get())),
                       bg=CARD, fg=TEXT, activebackground=CARD, selectcolor=CARD, font=(FONT[0], 10), bd=0, highlightthickness=0).pack(anchor="w")
        tk.Label(win, text=epost_auto.told(), bg=CARD, fg=MUTE, font=(FONT[0], 9)).pack(anchor="w", pady=(2, 16))
        tk.Label(win, text="또는 직접 붙여넣기", bg=CARD, fg=TEXT, font=(FONT[0], 12, "bold")).pack(anchor="w")
        tk.Label(win, text="주문접수처를 '오지안' 으로 조회한 엑셀에서 소포주문번호·포장박스명·초소형구분·상품명·수취인명 칸을\n제목까지 복사해 아래에 붙여넣으세요. "
                           "같은 목록을 다시 넣어도 두 번 세지 않아요.", bg=CARD, fg=MUTE, justify="left", font=(FONT[0], 10)).pack(anchor="w", pady=(4, 10))
        box = tk.Text(win, height=12, width=86, wrap="none", bg=CARD2, fg=TEXT, relief="flat", padx=8, pady=8, font=(FONT[0], 10))
        box.pack(fill="both", expand=True)
        note = tk.Label(win, text="", bg=CARD, fg=TEXT, justify="left", wraplength=640, font=(FONT[0], 10))
        note.pack(anchor="w", pady=(10, 10))

        def put():
            try:
                text = epost_list.add(box.get("1.0", "end"), app_rows)
            except Exception as e:
                note.config(text=f"넣지 못했어요: {e}")
                return
            note.config(text=text)
            done()

        asked = {}

        def copy_screen():
            """찾아오기가 안 됐을 때의 화면 기록(칸 이름만, 손님 정보 없음)을 복사 → 클로드에 붙여넣기"""
            import epost_find
            try:
                text = epost_find.SCREEN.read_text(encoding="utf-8")
            except OSError:
                return note.config(text="아직 화면 기록이 없어요. [찾아오기] 가 안 됐을 때만 생겨요.")
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            note.config(text="복사했어요. 클로드 대화창에 Ctrl+V 로 붙여넣어 주세요.")

        def news(kind, text):
            """찾아오기 소식. 창을 이미 닫았어도 찾은 것은 저장함"""
            if kind == "found":
                try:
                    text = epost_list.add(text, app_rows, whole=asked["start"]) if text else "우체국 화면에 택배가 0건으로 나왔어요. 있어야 하는 기간이면 날짜를 확인하고 다시 눌러 주세요."
                except Exception as e:
                    text = f"찾았지만 넣지 못했어요: {e}"
            elif kind == "find_fail":
                text = f"찾아오지 못했어요: {text}\n아래에 직접 붙여넣어도 돼요. [화면 기록 복사] 를 누르고 클로드에 붙여넣어 주시면 고칠 수 있어요."
            if kind != "find_note":
                epost_auto.done(kind == "found" and asked["start"] <= epost_auto.start(), text)
                self.month_end()
            if not win.winfo_exists():
                return self.say(text.replace("\n", " "))
            note.config(text=text)
            if kind != "find_note":
                go.config(state="normal")
            if kind == "found" and parent.winfo_exists():
                done()

        def fetch():
            try:
                start = datetime.strptime(re.sub(r"\D", "", since.get()), "%Y%m%d").date()
            except ValueError:
                return note.config(text="날짜를 2026-12-01 처럼 적어 주세요.")
            today = datetime.now().date()
            if not 0 <= (today - start).days <= 366:
                return note.config(text="시작 날짜는 오늘부터 1년 안쪽으로 적어 주세요.")
            if getattr(self, "finding", False) or self.worker.jobs.qsize() or any(o.get("status") == "처리중" for o in self.orders):
                return note.config(text="지금 우체국 작업 중이에요. 끝난 뒤에 눌러 주세요.")
            if self.worker.ep and not messagebox.askyesno("찾아오기", "열려 있는 우체국 크롬 창을 닫고 새로 열어요.\n인쇄가 아직이면 [아니요] 를 누르고 인쇄부터 해 주세요.\n\n지금 찾아올까요?", parent=win):
                return
            asked["start"] = start
            self.finding, self.on_found = True, news
            go.config(state="disabled")
            note.config(text="우체국을 여는 중이에요. 크롬 창은 만지지 말고 기다려 주세요.")
            self.worker.jobs.put((start, today))
        go.config(command=fetch)
        if getattr(self, "finding", False):
            go.config(state="disabled")
            note.config(text="이미 찾는 중이에요.")

        def clear():
            if messagebox.askyesno("우체국 목록", "지금까지 넣은 우체국 목록을 모두 지울까요?\n앱의 접수 기록은 지워지지 않아요.", parent=win):
                try:
                    epost_list.clear()
                except OSError as e:
                    note.config(text=f"지우지 못했어요: {e}")
                    return
                note.config(text="넣은 목록을 지웠어요.")
                done()
        bar = tk.Frame(win, bg=CARD)
        bar.pack(fill="x")
        ttk.Button(bar, text="넣기", style="Ink.TButton", command=put).pack(side="left")
        ttk.Button(bar, text="넣은 목록 모두 지우기", style="Small.TButton", command=clear).pack(side="left", padx=8)
        ttk.Button(bar, text="화면 기록 복사", style="Small.TButton", command=copy_screen).pack(side="left")
        ttk.Button(bar, text="닫기", style="Small.TButton", command=win.destroy).pack(side="right")
        box.focus_set()
        win.box, win.note, win.put, win.clear, win.since, win.fetch, win.copy = box, note, put, clear, since, fetch, copy_screen
        return win

    # ── 저녁 저장 (지안 주문 엑셀 → 고른 폴더) ──
    def show_evening(self):
        s = evening.load()
        self.eve_btn.config(text=f"저녁 저장: 매일 {s['at']}" if s["on"] else "저녁 저장: 꺼짐", width=-4)

    def evening_write(self):
        if getattr(self, "eve_busy", False):
            return
        self.eve_busy = True

        def work():
            try:
                self.ui_q.put(("evening", True, evening.write()))
            except Exception as e:
                self.ui_q.put(("evening", False, str(e) or e.__class__.__name__))
        threading.Thread(target=work, daemon=True).start()

    def evening_tick(self):
        """1분마다: 정한 시각이 지났으면 저장. 안 되면 5분 뒤 다시"""
        try:
            if time.time() >= getattr(self, "eve_retry", 0) and evening.due(evening.load()):
                self.evening_write()
        except Exception:
            traceback.print_exc()
        self.root.after(60000, self.evening_tick)

    def evening_window(self):
        """매일 저녁 지안 주문 엑셀을 저장할 폴더와 시각을 고르는 창"""
        from tkinter import filedialog
        old = getattr(self, "eve_win", None)
        if old is not None and old.winfo_exists():
            old.lift()
            return old
        s, drives = evening.load(), evening.clouds()
        win = self.eve_win = tk.Toplevel(self.root)
        win.title("저녁 저장")
        win.configure(bg=CARD, padx=28, pady=22)
        win.transient(self.root)
        def line(text, color=MUTE, **pad):
            lb = tk.Label(win, text=text, bg=CARD, fg=color, justify="left", wraplength=600, font=(FONT[0], 10))
            lb.pack(anchor="w", **pad)
            return lb
        tk.Label(win, text="매일 저녁 지안 주문 엑셀 저장", bg=CARD, fg=TEXT, font=(FONT[0], 14, "bold")).pack(anchor="w")
        line("지금까지 모은 지안 주문(K번호) 전체를 엑셀 하나로 저장해요. 날마다 같은 파일이 새것으로 바뀌어요. "
             "컴퓨터가 꺼져 있었으면 다음에 켤 때 저장해요.", pady=(4, 14))
        folder = tk.StringVar(win, value=s["folder"] or str(Path.home() / evening.FOLDER))
        f = tk.Frame(win, bg=CARD)
        f.pack(fill="x")
        tk.Label(f, text="폴더", bg=CARD, fg=TEXT, font=(FONT[0], 11, "bold")).grid(row=0, column=0, sticky="w", pady=6)
        tk.Label(f, textvariable=folder, bg=CARD2, fg=TEXT, anchor="w", width=52, padx=8, pady=5, font=(FONT[0], 10)).grid(row=0, column=1, sticky="w", padx=(16, 8))

        def choose():
            p = filedialog.askdirectory(parent=win, title="엑셀을 저장할 폴더를 골라 주세요", initialdir=str(Path.home()))
            if p:
                folder.set(str(Path(p)))  # 고른 폴더에 그대로 저장
                about()
        ttk.Button(f, text="폴더 고르기", style="Small.TButton", command=choose).grid(row=0, column=2)
        tk.Label(f, text="시각", bg=CARD, fg=TEXT, font=(FONT[0], 11, "bold")).grid(row=1, column=0, sticky="w", pady=6)
        at = ttk.Combobox(f, state="readonly", width=8, font=(FONT[0], 11), values=[f"{h}:{m}" for h in range(17, 24) for m in ("00", "30")])
        at.set(s["at"])
        at.grid(row=1, column=1, sticky="w", padx=(16, 0))
        acc = line("", TEXT, pady=(8, 0))

        def about():
            """고른 폴더가 어느 드라이브인지"""
            mine = next(((d, m) for d, m in drives if Path(d) in (Path(folder.get() or "."), *Path(folder.get() or ".").parents)), None)
            if mine:
                acc.config(fg="#c0281c", text=f"{mine[1]} 폴더예요. 저장하면 인터넷에도 올라가요.\n손님 정보가 들어가니 누구의 계정인지 확인해 주세요.")
            else:
                acc.config(fg=TEXT, text="이 컴퓨터 안의 폴더예요. 인터넷에는 올라가지 않아요.\n다른 프로그램(그록봇 등)이 가져가게 하려면 이 폴더를 알려 주세요.")
        about()
        note = line(f"마지막으로 저장한 때: {s['saved'][:16]}" if s["saved"] else "아직 저장한 적이 없어요.", TEXT, pady=(8, 14))

        def on():
            if not folder.get():
                note.config(text="폴더를 먼저 골라 주세요.")
                return
            try:
                evening.save(on=True, folder=folder.get(), at=at.get())
            except Exception as e:
                note.config(text=f"설정을 저장하지 못했어요: {e}")
                return
            self.show_evening()
            note.config(text="저장하는 중…")
            self.evening_write()  # 켜자마자 한 번 저장해서 바로 확인할 수 있게

        def off():
            try:
                evening.save(on=False)
            except Exception as e:
                note.config(text=f"설정을 저장하지 못했어요: {e}")
                return
            self.show_evening()
            note.config(text="껐어요. 저녁에 저장하지 않아요. (이미 저장한 파일은 그대로 있어요)")
        bar = tk.Frame(win, bg=CARD)
        bar.pack(fill="x")
        ttk.Button(bar, text="켜고 지금 한 번 저장", style="Ink.TButton", command=on).pack(side="left")
        ttk.Button(bar, text="폴더 열기", style="Small.TButton",
                   command=lambda: open_path(folder.get()) if folder.get() and os.path.isdir(folder.get()) else note.config(text="아직 폴더가 없어요. 먼저 켜 주세요.")).pack(side="left", padx=8)
        ttk.Button(bar, text="끄기", style="Small.TButton", command=off).pack(side="left")
        ttk.Button(bar, text="닫기", style="Small.TButton", command=win.destroy).pack(side="right", padx=(8, 0))
        win.note, win.folder, win.at, win.acc, win.bar = note, folder, at, acc, bar
        return win

    def obsidian_window(self):
        """옵시디언 보관함 폴더를 고르고, 오늘 기록 노트를 열 수 있는 창."""
        from tkinter import filedialog
        import obsidian_log
        win = tk.Toplevel(self.root)
        win.title("옵시디언 기록")
        win.configure(bg=CARD, padx=28, pady=24)
        win.resizable(False, False)
        win.transient(self.root)
        tk.Label(win, text="옵시디언에 송장 기록 남기기", bg=CARD, fg=TEXT, font=(FONT[0], 13, "bold")).grid(row=0, column=0, columnspan=3, sticky="w")
        tk.Label(win, text="주문이 들어오거나 우체국 등록이 끝날 때마다, 보관함의 '송장' 폴더에\n날짜별 노트(예: 2026-12-15.md)를 자동으로 써요.",
                 bg=CARD, fg=MUTE, justify="left", font=(FONT[0], 9)).grid(row=1, column=0, columnspan=3, sticky="w", pady=(4, 16))
        vault = tk.StringVar(value=self.cfg.get("obsidian", ""))
        folder = tk.StringVar(value=self.cfg.get("obsidian_folder") or "송장")
        tk.Label(win, text="보관함 폴더", bg=CARD, fg=TEXT).grid(row=2, column=0, sticky="w", padx=(0, 12), pady=5)
        tk.Entry(win, textvariable=vault, width=42, relief="flat", bg=CARD2, highlightthickness=1,
                 highlightbackground=LINE, highlightcolor=ACCENT).grid(row=2, column=1, sticky="we", pady=5, ipady=5)
        ttk.Button(win, text="폴더 고르기", style="Small.TButton",
                   command=lambda: vault.set(filedialog.askdirectory(parent=win, title="옵시디언 보관함(Vault) 폴더 고르기") or vault.get())
                   ).grid(row=2, column=2, padx=(8, 0))
        tk.Label(win, text="노트 폴더 이름", bg=CARD, fg=TEXT).grid(row=3, column=0, sticky="w", padx=(0, 12), pady=5)
        tk.Entry(win, textvariable=folder, width=20, relief="flat", bg=CARD2, highlightthickness=1,
                 highlightbackground=LINE, highlightcolor=ACCENT).grid(row=3, column=1, sticky="w", pady=5, ipady=5)

        def ok(*_):
            v, f = vault.get().strip(), (folder.get().strip() or "송장")
            if v and not Path(v).is_dir():
                messagebox.showinfo("옵시디언", "그 폴더를 찾을 수 없어요. [폴더 고르기] 로 골라 주세요.", parent=win)
                return
            try:
                set_config("obsidian", {"vault_folder": v, "note_folder": f})
            except Exception as e:
                messagebox.showerror("옵시디언", f"저장하지 못했어요: {e}", parent=win)
                return
            self.cfg.update(obsidian=v, obsidian_folder=f)
            if v:
                try:
                    import obsidian_log as ol
                    ol.DATA.unlink(missing_ok=True)  # 처음부터 다시 써서 표의 주문을 모두 노트에 반영
                except Exception:
                    pass
                self.sync_obsidian()
                self.say(f"옵시디언 기록을 켰어요: {Path(v).name}\\{f}")
            else:
                self.say("옵시디언 기록을 껐어요.")
            win.destroy()

        def open_today():
            if not vault.get().strip():
                return
            p = obsidian_log.today_note(vault.get().strip(), folder.get().strip() or "송장")
            if p.exists():
                open_path(p)
            else:
                messagebox.showinfo("옵시디언", "오늘 기록 노트가 아직 없어요. 주문이 들어오면 생겨요.", parent=win)
        bar = tk.Frame(win, bg=CARD)
        bar.grid(row=4, column=0, columnspan=3, sticky="e", pady=(16, 0))
        ttk.Button(bar, text="취소", style="Small.TButton", command=win.destroy).pack(side="right")
        ttk.Button(bar, text="저장", style="Ink.TButton", command=ok).pack(side="right", padx=(0, 8))
        ttk.Button(bar, text="오늘 노트 열기", style="Small.TButton", command=open_today).pack(side="right", padx=(0, 8))

    # 주문 추가
    def add_orders(self, orders, source):
        now = datetime.now().strftime("%m/%d %H:%M")
        # 같은 주문(이름·전화·주소가 같고 아직 대기 중)이 또 들어오면 한 번만 넣음
        key = lambda o: (o.get("name"), re.sub(r"\D", "", o.get("phone") or ""), re.sub(r"\s", "", o.get("address") or ""))
        waiting = {key(x) for x in self.orders if x.get("status") != "완료"}
        dup = [o for o in orders if key(o) in waiting]
        if dup:
            self.say(f"같은 주문 {len(dup)}건({', '.join(o['name'] for o in dup[:3])})은 이미 표에 있어서 또 넣지 않았어요. 상자가 2개라면 '20kg' 으로 보내거나 한 메시지에 같이 보내 주세요.")
            orders[:] = [o for o in orders if key(o) not in waiting]
        orders[:] = self.split_boxes(orders)
        for o in orders:
            o.setdefault("id", f"{time.time_ns()}{len(self.orders)}")
            o.update(status="대기", tracking="", source=source, at=now)
            self.orders.append(o)
        self.save_orders()
        self.refresh()

    def split_in_table(self, waiting):
        """표에 있는 무거운 주문을 상자별 줄로 바꿉니다. 바뀐 대기 목록을 돌려줌."""
        new_wait = []
        for o in waiting:
            parts = self.split_boxes([dict(o)])
            if len(parts) == 1:
                new_wait.append(o)
                continue
            i = self.orders.index(o)
            was_checked = o["id"] in self.checked
            self.checked.discard(o["id"])
            for k, b in enumerate(parts):
                b["id"] = f"{o['id']}_{k + 1}"
                if was_checked:
                    self.checked.add(b["id"])
            self.orders[i:i + 1] = parts
            new_wait.extend(parts)
        if len(new_wait) != len(waiting):
            self.save_orders()
            self.refresh()
        return new_wait

    def split_boxes(self, orders):
        """한 상자에 다 안 들어가는 주문(예: 20kg, 상자 최대 10kg)은 상자마다 송장 1장씩 나눕니다.
        같은 메시지에 같은 주문이 두 번 오면 (10kg + 10kg) 그대로 2장으로 두고 '상자 1/2' 를 붙입니다."""
        mx = self.cfg.get("box_max") or 0
        out = []
        for o in orders:
            try:
                w = float(str(o.get("weight") or "").replace("kg", ""))
            except ValueError:
                w = 0
            if mx and w > mx:
                n = int(-(-w // mx))
                left = w
                for i in range(n):
                    b = dict(o)
                    bw = min(mx, left)
                    left -= bw
                    b["weight"] = f"{bw:g}"
                    b["box"] = f"{i + 1}/{n}"
                    if o.get("id"):
                        b["id"] = f"{o['id']}_{i + 1}"  # 상자마다 다른 번호 (같으면 표에 한 줄만 보임)
                    b["memo"] = " ".join(x for x in (o.get("memo"), f"[{w:g}kg 중 상자 {i + 1}/{n}]") if x)
                    out.append(b)
                self.say(f"{o.get('name')} {w:g}kg → 상자 {n}개({mx:g}kg씩)로 나눠 송장 {n}장을 만들어요.")
            elif personal.boxes(o) > 1:  # 개인 택배 '5kg 2박스' → 한 박스에 송장 1장
                n = personal.boxes(o)
                for i in range(n):
                    b = dict(o, qty="1", box=f"{i + 1}/{n}")
                    if o.get("id"):
                        b["id"] = f"{o['id']}_{i + 1}"
                    b["memo"] = " ".join(x for x in (o.get("memo"), f"[{w * n:g}kg 중 상자 {i + 1}/{n}]") if x)
                    out.append(b)
            else:
                out.append(o)
        # 같은 메시지 안의 똑같은 주문 → 상자 번호
        key = lambda o: (o.get("name"), re.sub(r"\D", "", o.get("phone") or ""), re.sub(r"\s", "", o.get("address") or ""))
        groups = {}
        for o in out:
            if not o.get("box"):
                groups.setdefault(key(o), []).append(o)
        for g in groups.values():
            if len(g) > 1:
                for i, o in enumerate(g):
                    o["box"] = f"{i + 1}/{len(g)}"
                    o["memo"] = " ".join(x for x in (o.get("memo"), f"[상자 {i + 1}/{len(g)}]") if x)
        return out

    def add_direct(self, texts, who="", key="", day=None):
        """'직접' 으로 시작하는 글들을 오프라인 판매로 저장. 송장은 만들지 않음"""
        new = []
        for i, t in enumerate(texts):
            try:
                new += direct.add(t, who, key and f"{key}.{i}", day)
            except Exception as e:
                traceback.print_exc()
                self.problem(f"오프라인 판매를 저장하지 못했어요: {t[:200]} ({e.__class__.__name__}: {e})")
                return self.say(f"오프라인 판매를 저장하지 못했어요. [오프라인 판매] 에서 넣어 주세요: {t[:60]}")
        if not new:
            return
        lost = [r for r in new if not r["weight"]]
        if lost:
            self.say("오프라인 판매를 적었지만 " + f"무게나 박스 수를 읽지 못했어요. [판매처별 실적] → [오프라인 판매] 에서 적어 주세요: {lost[0]['text'][:50]}")
        else:
            self.say("오프라인 판매를 적었어요: " + ", ".join(" ".join(x for x in (r["name"], r["kind"], r["weight"] + "kg") if x) for r in new))

    def direct_window(self, done, parent):
        """택배 없이 직접 보낸 것: 보기·넣기·고치기·지우기"""
        win = tk.Toplevel(self.root)
        win.title("오프라인 판매")
        win.configure(bg=CARD, padx=24, pady=20)
        win.geometry(f"{min(1080, win.winfo_screenwidth() - 60)}x{min(620, win.winfo_screenheight() - 120)}")
        win.transient(parent)
        top = tk.Frame(win, bg=CARD)
        top.pack(fill="x")
        tk.Label(top, text="오프라인 판매 (택배 없이 보낸 것)", bg=CARD, fg=TEXT, font=(FONT[0], 14, "bold")).pack(side="left")
        mode = tk.StringVar(win, value="기록")
        for text in ("날짜별 집계", "매월 집계", "기록"):
            tk.Radiobutton(top, text=text, variable=mode, value=text, command=lambda: change(), bg=CARD, fg=TEXT, activebackground=CARD,
                           selectcolor=CARD, font=(FONT[0], 10), bd=0, highlightthickness=0).pack(side="right", padx=(8, 0))
        tk.Label(win, text="텔레그램 주문방에 '오프라인 판매' 라고 쓰고 '4번 8박스' 나 '5번 20kg' 처럼 올리면 여기에 적혀요. 우체국에는 올리지 않고 판매 물량만 따로 적어요.",
                 bg=CARD, fg=MUTE, font=(FONT[0], 10)).pack(anchor="w", pady=(2, 10))
        form = tk.Frame(win, bg=CARD)
        form.pack(fill="x", pady=(0, 10))
        box = {}
        for i, (k, label, w) in enumerate((("date", "날짜", 12), ("name", "받는 곳", 20), ("kind", "토마토 종류", 12), ("boxes", "박스", 7), ("weight", "무게(kg)", 9))):
            tk.Label(form, text=label, bg=CARD, fg=MUTE, font=(FONT[0], 9)).grid(row=0, column=i, sticky="w")
            box[k] = ttk.Entry(form, width=w)
            box[k].grid(row=1, column=i, sticky="w", padx=(0, 8))
        bar = tk.Frame(win, bg=CARD)
        bar.pack(side="bottom", fill="x", pady=(12, 0))
        note = tk.Label(win, text="", bg=CARD, fg=TEXT, font=(FONT[0], 10))
        note.pack(side="bottom", anchor="w", pady=(8, 0))
        area = tk.Frame(win, bg=CARD)
        area.pack(fill="both", expand=True)
        cols = (("date", "날짜", 90), ("name", "받는 곳", 170), ("kind", "토마토 종류", 100), ("boxes", "박스", 60), ("weight", "무게(kg)", 80), ("who", "적은 사람", 110), ("text", "보낸 글", 300))
        t = ttk.Treeview(area, show="headings", selectmode="extended", columns=[c[0] for c in cols])
        for k, label, w in cols:
            t.heading(k, text=label, anchor="w")
            t.column(k, width=w, minwidth=60, stretch=k == "text", anchor="w")
        sb = ttk.Scrollbar(area, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        t.pack(side="left", fill="both", expand=True)
        t.tag_configure("bad", foreground=BAD_FG)
        sums = ttk.Treeview(area, show="headings", selectmode="browse")

        def change():
            """기록 ↔ 매월·날짜별 집계"""
            t.pack_forget()
            sums.pack_forget()
            (t if mode.get() == "기록" else sums).pack(side="left", fill="both", expand=True)
            sb.config(command=(t if mode.get() == "기록" else sums).yview)
            cut.config(state="normal" if mode.get() == "기록" else "disabled")
            if mode.get() != "기록":
                t.selection_set(())
                heads, lines = direct.table(mode.get() == "매월 집계")
                sums.delete(*sums.get_children())
                sums.configure(columns=[str(i) for i in range(len(heads))])
                for i, h in enumerate(heads):
                    sums.heading(str(i), text=h, anchor="e" if i else "w")
                    sums.column(str(i), width=90 if i else 110, minwidth=70, stretch=False, anchor="e" if i else "w")
                for x in lines:
                    sums.insert("", "end", values=[x[0]] + [f"{n:g}" if n else "-" for n in x[1:]])
        sums.configure(yscrollcommand=sb.set)

        def fill(text=""):
            rows = sorted(direct.load(), key=lambda r: (r["date"], r["id"]), reverse=True)
            t.delete(*t.get_children())
            for r in rows:
                t.insert("", "end", iid=r["id"], tags=() if r["weight"] else ("bad",),
                         values=(r["date"], r["name"], r["kind"], r.get("boxes") or "", r["weight"] or "무게 없음", r["who"], r["text"].replace("\n", " / ")))
            lost = sum(not r["weight"] for r in rows)
            note.config(text=(text + " " if text else "") + f"모두 {len(rows)}건 · {sum(float(r['weight'] or 0) for r in rows):g}kg" + (f" · 무게를 적어야 하는 것 {lost}건 (빨간 줄, 아직 안 세요)" if lost else ""))
            write()
            change()

        def write(r=None):
            for k, e in box.items():
                e.delete(0, "end")
                e.insert(0, (r.get(k) or "") if r else f"{datetime.now():%Y-%m-%d}" if k == "date" else "")

        def picked(*_):
            rows = [r for r in direct.load() if r["id"] in t.selection()]
            fix.config(state="normal" if len(rows) == 1 else "disabled")
            if len(rows) == 1:
                write(rows[0])

        def put(rid=""):
            try:
                direct.put(*(box[k].get() for k in ("date", "name", "kind", "boxes", "weight")), rid=rid)
            except (ValueError, OSError) as e:
                return note.config(text=f"⚠️ {e}")
            fill("고쳤어요." if rid else "넣었어요.")
            done()

        def remove():
            ids = t.selection()
            if ids and messagebox.askyesno("오프라인 판매", f"고른 {len(ids)}건을 지울까요? 판매 물량에서도 빠져요.", parent=win):
                direct.remove(ids)
                fill("지웠어요.")
                done()
        ttk.Button(form, text="새로 넣기", style="Ink.TButton", command=put).grid(row=1, column=5, padx=(4, 8))
        fix = ttk.Button(form, text="고른 줄 고치기", style="Small.TButton", state="disabled", command=lambda: put(t.selection()[0]))
        fix.grid(row=1, column=6)
        t.bind("<<TreeviewSelect>>", picked)
        ttk.Button(bar, text="닫기", style="Small.TButton", command=win.destroy).pack(side="right")
        cut = ttk.Button(bar, text="고른 줄 지우기", style="Small.TButton", command=remove)
        cut.pack(side="left")
        tk.Label(bar, text="박스 수만 적었을 때 한 박스", bg=CARD, fg=TEXT, font=(FONT[0], 10)).pack(side="left", padx=(24, 6))
        each = ttk.Entry(bar, width=5)
        each.insert(0, direct.box_kg())
        each.pack(side="left")
        tk.Label(bar, text="kg", bg=CARD, fg=TEXT, font=(FONT[0], 10)).pack(side="left", padx=(4, 6))

        def set_each():
            try:
                direct.set_box_kg(each.get())
            except (ValueError, OSError) as e:
                return note.config(text=f"⚠️ {e}")
            fill(f"앞으로 적는 것은 한 박스를 {direct.box_kg()}kg 으로 세요.")
            done()
        ttk.Button(bar, text="정하기", style="Small.TButton", command=set_each).pack(side="left")
        win.each, win.set_each, win.mode, win.change, win.sums = each, set_each, mode, change, sums
        fill()
        win.table, win.box, win.put, win.remove, win.note = t, box, put, remove, note
        return win

    def read_paste(self):
        text = self.paste.get("1.0", "end").strip()
        if not text:
            self.say("붙여넣기 칸이 비어 있어요.")
            return
        text, mine = personal.split(text)
        text, own = direct.split(text)
        text = "\n\n".join(x for x in (text, mine and personal.NAME + "\n" + mine) if x)
        if own:
            self.paste.delete("1.0", "end")
            self.paste.insert("1.0", text)
            self.add_direct(own, "붙여넣기")
            if not text:
                return
        orders = personal.parse(text, self.cfg["products"], self.cfg["default_item"])
        if not orders:
            self.say("주문을 찾지 못했어요.")
            return
        self.paste.delete("1.0", "end")
        if self.cfg.get("kakao"):
            self.say(f"주문 {len(orders)}건 주소 확인 중…")

            def work():
                notes = af.check_all(orders, self.cfg["kakao"])
                self.ui_q.put(("add", orders, "붙여넣기", notes))
            threading.Thread(target=work, daemon=True).start()
        else:
            self.ui_q.put(("add", orders, "붙여넣기", []))

    # 표
    def refresh(self):
        chosen, top = set(self.tree.selection()), self.tree.yview()[0]
        self.tree.delete(*self.tree.get_children())
        seen = set()
        for o in self.orders:  # 번호가 겹치는 주문이 있으면 고쳐서 모두 보이게
            while o.get("id") in seen or not o.get("id"):
                o["id"] = f"{o.get('id') or time.time_ns()}_b"
            seen.add(o["id"])
            if o.get("status") == "대기":
                op.fill_name(o)  # 이름만 없는 주문은 '.' 으로 (빨간 줄로 빠지지 않게)
        for i, o in enumerate(self.orders):
            vals = {k: o.get(k, "") for k, _, _ in FIELDS}
            if o["status"] == "완료":
                tag = "done"
            elif o["status"] == "처리중":
                tag = "busy"
            elif op.missing(o):
                tag, vals["status"] = "bad", "⚠ 등록됐나?" if o.get("maybe") else "⚠ 주문섞임" if o.get("mixed") else "⚠ 확인필요"
            elif o.get("addr_orig") and not o.get("addr_confirmed"):
                tag, vals["status"] = "fixed", "✏ 주소수정"
                vals["memo"] = ((vals["memo"] + " · ") if vals["memo"] else "") + "원래: " + o["addr_orig"]
            else:
                tag = "even" if i % 2 else "odd"
            if o.get("personal"):
                vals["memo"] = " · ".join(x for x in (personal.NAME, vals["memo"]) if x)
            chk = "☑" if o["id"] in self.checked else "☐"
            self.tree.insert("", "end", iid=o["id"], values=[chk] + [vals[k] for k, _, _ in FIELDS], tags=(tag,))
        self.fit_columns()
        # 새 주문이 들어와 다시 그려도 보던 자리와 고른 줄을 그대로 (다른 줄을 누르게 되지 않게)
        self.tree.selection_set([i for i in self.tree.get_children() if i in chosen])
        self.tree.yview_moveto(top)
        w = sum(o["status"] == "대기" for o in self.orders)
        try:  # 완료된 주문은 표에서 지워지므로 오늘 접수한 송장 수를 접수 목록에서 셈
            import history
            day = datetime.now().strftime("%Y-%m-%d")
            d = sum(r.get("date") == day for r in history.load())
        except Exception:
            d = 0
        for k, v in (("wait", w), ("done", d), ("all", len(self.orders))):
            self.stats[k].config(text=str(v))
        self.update_check_ui()

    def fit_columns(self):
        """주소·메모 칸을 글 길이에 맞춤 (주소 뒤 빈 공간을 없애고 남는 폭은 메모에)."""
        try:
            import tkinter.font as tkfont
            f = tkfont.nametofont("TkDefaultFont").copy()
            f.configure(family=FONT[0], size=9)
            for k, lo, hi in (("address", 200, 520), ("memo", 120, 420), ("source", 70, 160)):
                vals = [self.tree.set(i, k) for i in self.tree.get_children()]
                need = max([f.measure(v) for v in vals] + [lo - 16]) + 16
                self.tree.column(k, width=min(max(need, lo), hi))
        except Exception:
            pass

    def load_logo(self):
        """logo.png 가 있으면 머리에 보여 주고(회색·흰 바탕은 자동으로 지움), 없으면 '로고 넣기' 자리를 보여 줍니다."""
        img = None
        if LOGO.exists():
            try:
                img = make_logo(self.root, LOGO, 64)
            except Exception:
                img = None
        if img:
            self._logo_img = img
            if hasattr(self, "logo_bar") and not self.logo_bar.winfo_ismapped():
                self.logo_bar.pack(side="left", padx=(0, 22), after=self.logo_lbl)
            self.logo_lbl.config(image=img, text="", bd=0, highlightthickness=0, padx=0, pady=0, width=0, height=0)
            if not getattr(self.root, "own_icon", False):
                try:
                    self.root.iconphoto(True, img)
                except Exception:
                    pass
        else:
            self.logo_lbl.config(image="", text="＋\n로고 넣기", fg=DIM, font=(FONT[0], 9), width=9, height=3,
                                 highlightbackground=LINE, highlightthickness=1)

    def choose_logo(self):
        """로고 그림 파일을 골라 프로그램 폴더에 logo.png 로 저장합니다."""
        from tkinter import filedialog
        f = filedialog.askopenfilename(title="농장 로고 그림 고르기",
                                       filetypes=[("그림 파일", "*.png *.gif *.jpg *.jpeg"), ("모든 파일", "*.*")])
        if not f:
            return
        try:
            if f.lower().endswith((".jpg", ".jpeg")):
                try:
                    from PIL import Image
                except ImportError:
                    messagebox.showinfo("로고", "JPG 그림은 PNG로 저장해서 골라 주세요.\n(그림판에서 열고 '다른 이름으로 저장 → PNG')")
                    return
                Image.open(f).save(LOGO)
            else:
                tk.PhotoImage(file=f)  # 열리는 그림인지 확인
                shutil.copyfile(f, LOGO)
        except Exception as e:
            messagebox.showerror("로고", f"이 그림은 열 수 없어요: {e}")
            return
        try:
            (HERE / "logo_view.png").unlink()
        except Exception:
            pass
        self.load_logo()
        self.say("농장 로고를 넣었어요. 바꾸려면 로고를 한 번 누르세요.")

    def login_window(self):
        """우체국 아이디/비번을 넣어 두면 로그인이 풀려도 자동으로 다시 로그인합니다."""
        win = tk.Toplevel(self.root)
        win.title("우체국 자동 로그인")
        win.configure(bg=CARD, padx=28, pady=24)
        win.resizable(False, False)
        win.transient(self.root)
        tk.Label(win, text="우체국 자동 로그인", bg=CARD, fg=TEXT, font=(FONT[0], 13, "bold")).grid(row=0, column=0, columnspan=2, sticky="w")
        tk.Label(win, text="로그인이 풀리면 이 정보로 자동으로 다시 로그인해요.\n이 컴퓨터의 config.ini 에만 저장되고, 인터넷에 올라가지 않아요.",
                 bg=CARD, fg=MUTE, justify="left", font=(FONT[0], 9)).grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 16))
        uid, pw = tk.StringVar(value=self.cfg.get("user_id", "")), tk.StringVar(value=self.cfg.get("password", ""))
        auto = tk.BooleanVar(value=self.cfg.get("auto_login") or not self.cfg.get("user_id"))
        for r, (lab, var, show) in enumerate((("아이디", uid, ""), ("비밀번호", pw, "•")), start=2):
            tk.Label(win, text=lab, bg=CARD, fg=TEXT).grid(row=r, column=0, sticky="w", padx=(0, 12), pady=5)
            e = tk.Entry(win, textvariable=var, show=show, width=28, relief="flat", bg=CARD2,
                         highlightthickness=1, highlightbackground=LINE, highlightcolor=ACCENT)
            e.grid(row=r, column=1, sticky="we", pady=5, ipady=5)
            if r == 2:
                e.focus_set()
        tk.Checkbutton(win, text="로그인이 풀리면 자동으로 로그인", variable=auto, bg=CARD, activebackground=CARD,
                       fg=TEXT).grid(row=4, column=1, sticky="w", pady=(6, 14))

        def ok(*_):
            u, p = uid.get().strip(), pw.get()
            if auto.get() and not (u and p):
                messagebox.showinfo("우체국 로그인", "아이디와 비밀번호를 모두 넣어 주세요.", parent=win)
                return
            try:
                save_login(u, p, auto.get())
            except Exception as e:
                messagebox.showerror("우체국 로그인", f"저장하지 못했어요: {e}", parent=win)
                return
            self.cfg.update(user_id=u, password=p, auto_login=bool(auto.get() and u and p))
            ep = self.worker.ep  # 이미 열려 있는 크롬에도 바로 적용
            if ep:
                ep.user_id, ep.password, ep.auto_login = u, p, self.cfg["auto_login"]
            self.say("우체국 자동 로그인을 " + ("켰어요." if self.cfg["auto_login"] else "껐어요."))
            win.destroy()
        bar = tk.Frame(win, bg=CARD)
        bar.grid(row=5, column=0, columnspan=2, sticky="e")
        ttk.Button(bar, text="취소", style="Small.TButton", command=win.destroy).pack(side="right")
        ttk.Button(bar, text="저장", style="Ink.TButton", command=ok).pack(side="right", padx=(0, 8))
        win.bind("<Return>", ok)

    def undo_guessed(self):
        """예전 버전이 비슷한 주소로 바꿔 둔 대기 주문은 보낸 주소로 되돌리고 다시 확인합니다 (다른 곳으로 가지 않게)."""
        back = []
        for o in self.orders:
            if o.get("status") == "완료" or not o.get("addr_orig") or o.get("addr_confirmed") or o.get("addr_known"):
                continue
            o["address"] = o.pop("addr_orig")
            for k in ("zip", "jibun", "road", "verified", "addr_guess", "addr_cands"):
                o.pop(k, None)
            o["addr_ok"] = False  # 다시 확인될 때까지 등록하지 않음
            back.append(o)
        if back:
            self.save_orders()
            if self.cfg.get("kakao"):
                def work():
                    notes = af.check_all(back, self.cfg["kakao"])
                    self.ui_q.put(("rechecked", [f"주소를 고쳤던 대기 주문 {len(back)}건을 보낸 주소로 다시 확인했어요."] + notes))
                threading.Thread(target=work, daemon=True).start()
        return len(back)

    def reparse_missing_address(self):
        """주소 칸이 비어 있고 메모에 주소가 들어간 주문을 새 규칙으로 다시 읽습니다."""
        fixed = []
        for o in self.orders:
            if o.get("address") or not o.get("memo") or o.get("status") == "완료":
                continue
            n = op.parse_one(o["memo"], self.cfg.get("products") or [])
            if n.get("address"):
                o["address"] = n["address"]
                o["zip"] = o.get("zip") or n.get("zip", "")
                left = n.get("memo", "")
                if n.get("name") and n["name"] != o.get("name"):  # 이름으로 잘못 잡힌 낱말은 메모로 돌려놓음
                    left = (n["name"] + " " + left).strip()
                if n.get("item") and not o.get("item"):
                    o["item"] = n["item"]
                elif n.get("item") and n["item"] != o.get("item"):
                    left = (n["item"] + " " + left).strip()
                o["memo"] = left
                o.pop("addr_ok", None)
                fixed.append(o)
        if fixed:
            self.save_orders()
            if self.cfg.get("kakao"):
                def work(lst=fixed):
                    notes = af.check_all(lst, self.cfg["kakao"])
                    self.ui_q.put(("rechecked", [f"예전 주문 {len(lst)}건의 주소를 다시 읽었어요."] + notes))
                threading.Thread(target=work, daemon=True).start()
        return len(fixed)

    def set_auto(self):
        auto = bool(self.auto_var.get())
        try:
            set_config("epost", {"confirm_before_register": "no" if auto else "yes"})
        except Exception as e:
            messagebox.showerror("설정", f"설정을 저장하지 못했어요: {e}")
            return
        self.cfg["confirm"] = not auto
        ep = getattr(self.worker, "ep", None)
        if ep is not None:
            ep.confirm = not auto
        self.say("이제 [등록]·[라벨인쇄] 를 프로그램이 자동으로 눌러요." if auto
                 else "이제 입력까지만 하고, [등록]·[라벨인쇄] 는 직접 누르시면 돼요.")

    def set_auto_print(self):
        on = bool(self.print_var.get())
        try:
            set_config("epost", {"auto_print": "yes" if on else "no"})
        except Exception as e:
            messagebox.showerror("설정", f"설정을 저장하지 못했어요: {e}")
            return
        self.cfg["sender"]["auto_print"] = on
        self.say("이제 운송장출력 창의 [인쇄] 도 프로그램이 눌러요. (인쇄하면 소포예약이 돼요)" if on
                 else "운송장출력 창의 [인쇄] 는 직접 누르시면 돼요.")

    def weight_menu(self):
        """체크한(또는 고른) 주문들의 중량을 한 번에 정합니다."""
        sel = self.selected()
        m = tk.Menu(self.root, tearoff=0, font=(FONT[0], 11))
        if not sel:
            m.add_command(label="먼저 주문을 체크하거나 골라 주세요", state="disabled")
        else:
            m.add_command(label=f"{len(sel)}건 중량 정하기", state="disabled")
            m.add_separator()
            for w in self.cfg.get("weights") or []:
                m.add_command(label=f"{w} kg", command=lambda w=w: self.set_weight(sel, w))
            m.add_separator()
            m.add_command(label="기본값으로 (비우기)", command=lambda: self.set_weight(sel, ""))
        b = self.kg_btn
        m.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height())

    def set_weight(self, orders, w):
        for o in orders:
            o["weight"] = w
        self.save_orders()
        self.refresh()

    def selected(self):
        """체크한 주문이 있으면 그것들, 없으면 표에서 고른(파랗게 칠한) 줄."""
        ids = self.checked or set(self.tree.selection())
        return [o for o in self.orders if o["id"] in ids]

    def on_click(self, e):
        """체크 칸(맨 왼쪽)을 누르면 체크를 켜고 끕니다."""
        if self.tree.identify_region(e.x, e.y) == "cell" and self.tree.identify_column(e.x) == "#1":
            row = self.tree.identify_row(e.y)
            if row:
                self.toggle_rows([row])
                return "break"

    def toggle_rows(self, rows):
        for r in rows:
            self.checked.symmetric_difference_update({r})
        self.refresh()

    def toggle_all(self, on=None):
        ids = {o["id"] for o in self.orders}
        if on is None:
            on = not (ids and ids <= self.checked)
        self.checked = set(ids) if on else set()
        self.refresh()

    def update_check_ui(self):
        ids = {o["id"] for o in self.orders}
        self.checked &= ids
        all_on = bool(ids) and ids <= self.checked
        self.tree.heading("chk", text=("☑ 전체" if all_on else "☐ 전체"))
        n = sum(1 for o in self.orders if o["id"] in self.checked and o["status"] == "대기")
        if hasattr(self, "go_btn"):
            self.go_btn.config(text=f"체크한 {n}건 우체국 등록   →" if self.checked else "우체국 등록 시작   →")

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

    def drop_done(self):
        """등록이 끝난 주문을 표에서 지웁니다 (다음 주문과 헷갈리지 않게). 접수 목록에 적힌 것만."""
        import history
        saved = {r.get("id") for r in history.load() if r.get("id")}
        gone = [o for o in self.orders if o.get("status") == "완료" and o.get("id") in saved]
        if gone:
            ids = {id(o) for o in gone}
            self.orders = [o for o in self.orders if id(o) not in ids]
            self.checked -= {o["id"] for o in gone}
        return len(gone)

    def clear_done(self):
        n = sum(o["status"] == "완료" for o in self.orders)
        if n and messagebox.askyesno("정리", f"완료된 주문 {n}건을 표에서 뺄까요?"):
            self.orders = [o for o in self.orders if o["status"] != "완료"]
            self.save_orders()
            self.refresh()

    def on_double(self, e):
        """줄을 두 번 누르면 그 줄의 주문을 엽니다. 제목줄·빈 곳·체크칸을 두 번 누른 것은 무시
        (전에는 이때 파랗게 골라 둔 '다른' 주문이 열렸음)."""
        row = self.tree.identify_row(e.y)
        if row and self.tree.identify_region(e.x, e.y) == "cell" and self.tree.identify_column(e.x) != "#1":
            self.edit_selected(row)

    def edit_selected(self, row=None):
        """두 번 누른 줄을 고칩니다. [고치기] 버튼은 표에서 고른(파랗게 칠한) 줄, 없으면 체크한 줄."""
        ids = [row] if row else (list(self.tree.selection()) or [i for i in self.tree.get_children() if i in self.checked])
        sel = [o for i in ids for o in self.orders if o["id"] == i]
        if not sel:
            return
        o = sel[0]
        self.refresh()  # 표가 그려진 뒤에 주소 확인 등으로 바뀐 내용이 있으면 표도 같은 내용으로
        win = tk.Toplevel(self.root)
        win.title(f"주문 고치기 — {o.get('name') or ''} {o.get('phone') or ''}")
        win.configure(bg=CARD, padx=16, pady=12)
        win.transient(self.root)
        win.grab_set()
        ents = {}
        for r, k in enumerate(EDITABLE):
            tk.Label(win, text=LABEL[k], bg=CARD, fg=MUTE).grid(row=r, column=0, sticky="e", padx=8, pady=5)
            if k == "weight":  # 중량: 칸 + 눌러서 고르는 단추들
                fr = tk.Frame(win, bg=CARD)
                fr.grid(row=r, column=1, sticky="w", padx=8, pady=4)
                e = ttk.Entry(fr, width=8)
                e.insert(0, o.get(k, ""))
                e.pack(side="left")
                tk.Label(fr, text="kg  ", bg=CARD, fg=MUTE).pack(side="left")

                def put(w, e=e):
                    e.delete(0, "end")
                    e.insert(0, w)
                for w in self.cfg.get("weights") or []:
                    ttk.Button(fr, text=f"{w}", width=4, style="Small.TButton",
                               command=lambda w=w: put(w)).pack(side="left", padx=(0, 4))
                ents[k] = e
                continue
            e = ttk.Entry(win, width=60)
            e.insert(0, o.get(k, ""))
            e.grid(row=r, column=1, padx=8, pady=4)
            ents[k] = e

        shown = {k: e.get() for k, e in ents.items()}  # 창을 열 때 보여 준 내용
        r = len(EDITABLE)
        sent = o.get("addr_sent") or o.get("addr_orig")
        if sent and re.sub(r"\s", "", sent) != re.sub(r"\s", "", o.get("address") or ""):
            tk.Label(win, text="보낸 주소", bg=CARD, fg=MUTE).grid(row=r, column=0, sticky="e", padx=8, pady=2)
            tk.Label(win, text=sent, bg=CARD, fg=MUTE).grid(row=r, column=1, sticky="w", padx=8, pady=2)
            r += 1
        why = ("우체국 목록에 이 주문이 이미 있는지 봐 주세요. 있으면 지우고, 없으면 [저장] 을 누르세요." if o.get("maybe") else
               "여러 주문이 한 줄에 섞였어요. 주문마다 빈 줄을 넣어 다시 붙여 넣거나, 내용을 고친 뒤 [저장] 하세요." if o.get("mixed") else "")
        if why:
            tk.Label(win, text="확인할 것", bg=CARD, fg=BAD_FG).grid(row=r, column=0, sticky="e", padx=8, pady=2)
            tk.Label(win, text=why, bg=CARD, fg=BAD_FG).grid(row=r, column=1, sticky="w", padx=8, pady=2)
            r += 1
        cands = o.get("addr_cands") or []
        if cands:  # 주소 후보: 누르면 주소·우편번호 칸에 들어감
            tk.Label(win, text="주소 후보", bg=CARD, fg=ACCENT, font=(FONT[0], 10, "bold")).grid(row=r, column=0, sticky="ne", padx=8, pady=(10, 4))
            box = tk.Frame(win, bg=CARD)
            box.grid(row=r, column=1, sticky="w", padx=8, pady=(10, 4))

            def use(a, z):
                ents["address"].delete(0, "end")
                ents["address"].insert(0, a)
                ents["zip"].delete(0, "end")
                ents["zip"].insert(0, z)
                win._picked = True
            for a, z in cands:
                ttk.Button(box, text=f"{a}   ({z})" if z else a, style="Small.TButton",
                           command=lambda a=a, z=z: use(a, z)).pack(anchor="w", pady=2, fill="x")
            r += 1
        win._picked = False

        def ok(*_):
            before = o.get("address", "")
            for k, e in ents.items():  # 사장님이 바꾼 칸만 저장 (창이 열린 사이 확인된 주소·우편번호를 옛 내용으로 덮지 않게)
                if e.get() != shown[k]:
                    o[k] = e.get().strip()
            if o.get("address") != before and ents["zip"].get() == shown["zip"]:
                o["zip"] = ""  # 주소를 바꿨으면 앞 주소의 우편번호는 지움
            o["addr_confirmed"] = True  # 사람이 확인했으니 주황 표시 끔
            for k in ("mixed", "maybe"):  # 섞인 주문·이미 등록됐는지도 보고 저장한 것
                o.pop(k, None)
            if o.get("address") != before:  # 똑같은 글이 다시 오면 사장님이 고른 주소를 쓰도록 기억
                for k in ("jibun", "road", "verified"):
                    o.pop(k, None)
                try:
                    import place
                    place.remember(o.get("addr_sent"), o["address"], o.get("zip", ""))
                except Exception:
                    traceback.print_exc()
            if win._picked:
                o["addr_ok"] = True
                o.pop("addr_cands", None)
            else:
                # 사람이 보고 저장했으면 그 주소를 믿고 빨간 표시를 끔 (우체국 검색은 그대로 함)
                o["addr_ok"] = True
                o["address"] = op.space_address(o.get("address", ""))
                if o.get("address") != before and self.cfg.get("kakao"):
                    def work(o=o):  # 우편번호·지번만 채우고, 못 찾아도 빨갛게 하지 않음
                        n = af.check(o, self.cfg["kakao"])
                        if o.get("addr_ok") is False:
                            o["addr_ok"] = True
                            n = f"ℹ️ {o['name']} 님 주소는 카카오에서 못 찾았지만, 직접 확인한 주소로 우체국에서 검색할게요."
                        self.copy_to_boxes(o)
                        self.ui_q.put(("rechecked", [n] if n else []))
                    threading.Thread(target=work, daemon=True).start()
            self.copy_to_boxes(o)  # 20kg 를 나눈 다른 상자 줄에도 똑같이
            self.save_orders()
            self.refresh()
            win.destroy()

        ttk.Button(win, text="저장", style="Ink.TButton", command=ok).grid(row=r, column=1, sticky="e", padx=8, pady=8)
        win.bind("<Return>", ok)
        ents["name"].focus_set()

    def copy_to_boxes(self, o):
        """한 주문을 상자별로 나눈 줄(번호 '…_1', '…_2')은 받는 분·전화·주소를 함께 고칩니다 (무게·메모는 그대로)."""
        if not o.get("box") or "_" not in o.get("id", ""):
            return
        root = o["id"].rsplit("_", 1)[0]
        keys = ("name", "phone", "zip", "address", "item", "qty", "addr_ok", "addr_confirmed", "addr_orig",
                "addr_guess", "addr_cands", "addr_sent", "jibun", "road", "verified")
        for x in self.orders:
            if x is not o and x.get("box") and x["id"].rsplit("_", 1)[0] == root and x.get("status") != "완료":
                for k in keys:
                    if k in o:
                        x[k] = o[k]
                    else:
                        x.pop(k, None)

    # 업데이트
    def check_update(self):
        """새 버전이 있는지 10분마다 봅니다. 자동으로 받기가 켜져 있으면 받아서 시험까지 해 둠 (바꾸는 것은 쉬는 시간에)."""
        import updater
        told = got = None
        while True:
            try:
                cur, new, note, _ = updater.check()
                if new > cur:
                    if told != new:
                        self.ui_q.put(("upd_avail", note))
                        told = new
                    if self.cfg.get("auto_update") and got != new and updater.skipped() != new and updater._latest_sha():
                        try:
                            ver, note, data = updater.prepare()
                            if data:
                                self.ui_q.put(("upd_ready", ver, note, data))
                                got = ver
                        except RuntimeError as e:  # 시험에서 열리지 않음 → 이 버전은 자동으로 받지 않음
                            got = new
                            self.ui_q.put(("notify", f"⚠️ {e}"))
            except Exception:
                pass  # 인터넷이 안 되면 다음에
            time.sleep(600)

    def touch(self, e=None):
        self.last_act = time.time()

    def resting(self, wait=True):
        """지금 다시 켜도 되는지: 등록 중·주문 받는 중·주소 확인 중·창 열림·적던 글이 하나도 없고, 5분(크롬이 열려 있으면 30분) 조용할 때"""
        quiet = 30 * 60 if self.worker.ep else 5 * 60
        return not (
            wait and time.time() - self.last_act < quiet
            or any(o.get("status") == "처리중" for o in self.orders)
            or self.worker.jobs.qsize() or getattr(self, "finding", False)
            or any(isinstance(w, tk.Toplevel) for w in self.root.winfo_children())
            or self.paste.get("1.0", "end").strip()
            or any("(work)" in t.name for t in threading.enumerate())  # 주소 확인·올리기 같은 뒤에서 하는 일
            or (self.tg and (getattr(self.tg, "busy", False) or any(self.tg.pending.values()))))

    def auto_update(self):
        """30초마다: 받아 둔 새 버전이 있고 쉬는 시간이면 크롬을 닫고 바꿈"""
        try:
            if self.new_data and self.cfg.get("auto_update") and self.resting():
                self.worker.jobs.put(None)  # → ("closed",) 이 오면 바꾸고 다시 켬
        except Exception:
            traceback.print_exc()
        self.root.after(30000, self.auto_update)

    def set_auto_update(self):
        on = bool(self.upd_var.get())
        try:
            set_config("app", {"auto_update": "yes" if on else "no"})
        except Exception as e:
            messagebox.showerror("설정", f"설정을 저장하지 못했어요: {e}")
            return
        self.cfg["auto_update"] = on
        self.say("새 버전이 나오면 쓰지 않는 시간에 자동으로 받아 다시 켜요." if on else "새 버전은 [업데이트] 를 눌러 받으시면 돼요.")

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

    def restart(self, quiet=False):
        """다시 켭니다. quiet = 자동 업데이트: 컴퓨터를 쓰는 사람을 방해하지 않게 작업 표시줄에 내려진 채로"""
        relaunch(quiet or self.root.state() == "iconic")
        self.root.destroy()

    # 출력
    later = 0  # 지안 택배를 먼저 보내느라 남겨 둔 개인 택배 수
    wrong_receipt = False  # 정해 둔 개인 택배 주문접수처를 우체국에서 고르지 못함

    def ask_receipt(self):
        """개인 택배를 어느 주문접수처로 등록할지 처음 한 번 정함. 정하면 바로 등록을 이어 감"""
        win = self.receipt_win = tk.Toplevel(self.root)
        win.title("개인 택배 주문접수처")
        win.configure(bg=CARD, padx=24, pady=20)
        win.transient(self.root)
        tk.Label(win, text="개인 택배를 어느 주문접수처로 등록할까요?", bg=CARD, fg=TEXT, font=(FONT[0], 13, "bold")).pack(anchor="w")
        tk.Label(win, text="우체국 개별등록 화면의 '주문접수처' 목록에 있는 이름을 똑같이 적어 주세요.\n한 번 정하면 다음부터는 묻지 않아요. '오지안' 은 지안 택배와 섞이므로 쓸 수 없어요.",
                 bg=CARD, fg=MUTE, justify="left").pack(anchor="w", pady=(6, 10))
        old = self.cfg["sender"].get("personal_receipt") or ""
        name = tk.StringVar(win, value=old)
        try:
            known = sorted({x.get("who") for x in sellers.load().values()} - {None, "", personal.NAME})
        except Exception:
            known = []
        box = ttk.Combobox(win, textvariable=name, values=known, width=34)
        box.pack(anchor="w")
        box.focus_set()
        note = tk.Label(win, text=f"우체국에서 '{old}' 을(를) 고르지 못했어요. 이름을 확인해 주세요." if old and self.wrong_receipt else "", bg=CARD, fg=BAD_FG)
        note.pack(anchor="w", pady=(6, 0))

        def ok(*_):
            v = re.sub(r"\s+", " ", name.get()).strip()
            if not v or "지안" in v:
                return note.config(text="지안 님 것이 아닌 주문접수처 이름을 적어 주세요.")
            try:
                set_config("epost", {"personal_receipt_loc": v})
            except Exception as e:
                return note.config(text=f"설정을 저장하지 못했어요: {e}")
            self.cfg["sender"]["personal_receipt"] = v
            self.wrong_receipt = False
            win.destroy()
            self.print_waiting()
        bar = tk.Frame(win, bg=CARD)
        bar.pack(fill="x", pady=(14, 0))
        ttk.Button(bar, text="정하고 등록 시작", style="Accent.TButton", command=ok).pack(side="right")
        ttk.Button(bar, text="닫기", style="Small.TButton", command=win.destroy).pack(side="right", padx=(0, 8))
        box.bind("<Return>", ok)
        win.name, win.ok, win.note = name, ok, note

    def print_waiting(self, chat_id=None):
        waiting = [o for o in self.orders if o["status"] == "대기"]
        if self.checked and not chat_id:  # 화면에서 체크한 주문이 있으면 그것만
            waiting = [o for o in waiting if o["id"] in self.checked]
        if not waiting:
            self.say("출력할 대기 주문이 없어요.")
            if chat_id and self.tg:
                self.tg.send(chat_id, "출력할 대기 주문이 없어요.")
            return
        # 10kg 넘는 주문은 보내기 직전에도 상자마다 나눔 (업데이트 전에 들어온 주문, 나중에 중량을 20 으로 바꾼 주문 포함)
        waiting = self.split_in_table(waiting)
        bad = [o for o in waiting if op.missing(o)]
        if bad:
            msg = f"빠진 항목이 있는 주문 {len(bad)}건은 빼고 출력해요. (빨간 줄)"
            self.say(msg)
            waiting = [o for o in waiting if not op.missing(o)]
            if not waiting:
                return
        later = [o for o in waiting if o.get("personal")]  # 주문접수처가 달라 지안 택배와 따로 등록·인쇄함
        if later and len(later) < len(waiting):
            waiting = [o for o in waiting if not o.get("personal")]
        elif later:
            if not self.cfg["sender"].get("personal_receipt") or self.wrong_receipt:
                if chat_id:
                    return self.say("개인 택배의 주문접수처를 아직 정하지 않았어요. 앱에서 [우체국 등록 시작] 을 눌러 정해 주세요.")
                return self.ask_receipt()
            later = []
        self.later = len(later)
        for o in waiting:
            o["status"] = "처리중"
            o.pop("step", None)
            self.checked.discard(o["id"])
        self.save_orders()
        self.refresh()
        self.say(f"우체국에 {len(waiting)}건 보내는 중…" + (f" 개인 택배 {self.later}건은 이것이 끝난 뒤에 보내요." if self.later else ""))
        self.worker.jobs.put([dict(o) for o in waiting])

    def export(self):
        if not self.orders:
            self.say("저장할 주문이 없어요.")
            return
        p = save_excel(self.orders)
        self.say(f"엑셀로 저장했어요: {p.name}")
        open_path(SAVE_DIR)

    def problem(self, text):
        """등록 중 생긴 문제를 '문제기록.txt' 에 남깁니다 (나중에 왜 멈췄는지 알 수 있게)."""
        self.problems.append(text)
        try:
            p = HERE / "문제기록.txt"
            old = p.read_text(encoding="utf-8") if p.exists() else ""
            p.write_text((old + f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {text}\n")[-40000:], encoding="utf-8")
        except Exception:
            pass

    def say(self, text):
        self.status.config(text=f"[{datetime.now():%H:%M}] {text}")

    def tg_all(self, text):
        if self.tg:
            self.tg.notify_all(text)

    # 다른 일꾼(텔레그램, 우체국)이 보낸 소식 처리
    def poll(self):
        """소식을 하나씩 처리합니다. 하나에서 오류가 나도 멈추지 않고 다음 소식을 받습니다."""
        try:
            for _ in range(200):
                m = self.ui_q.get_nowait()
                try:
                    if self.on_news(m) == "restart":
                        return
                except Exception as e:
                    traceback.print_exc()
                    self.problem(f"❌ 화면 처리 중 오류 ({m[0]}): {e.__class__.__name__}: {e}")
                    self.say(f"⚠️ 처리 중 오류가 있었지만 계속 돌아가요. 문제기록.txt 에 남겼어요. ({e})")
        except queue.Empty:
            pass
        self.root.after(300, self.poll)

    def record(self, taken):
        """등록된 주문을 접수 목록에 적고 표에서 지웁니다. 결과 글을 돌려줌"""
        try:
            import history
            history.import_old([o for o in self.orders if o not in taken])  # 접수 목록 기능이 생기기 전 완료 건을 처음 한 번 옮김
        except Exception:
            traceback.print_exc()
        try:
            import history
            saved = {r.get("id") for r in history.load() if r.get("id")}
            new, sender = [dict(o) for o in taken if o["id"] not in saved], self.cfg.get("sender") or {}
            for mine, key in ((False, "receipt"), (True, "personal_receipt")):
                history.add([o for o in new if bool(o.get("personal")) == mine], sender.get(key, ""))
            self.drop_done()  # 접수 목록에 적힌 뒤에만 표에서 지움
            return " (표에서 지웠어요 → [접수 목록]에서 볼 수 있어요)" if taken else ""
        except Exception as e:
            return f" · ⚠️ 접수 목록에 적지 못했어요: {e}"

    def after_stop(self):
        """켤 때: 지난번 등록 도중 꺼졌으면, 등록된 주문은 접수 목록으로 옮기고 확인할 것을 알려 줍니다."""
        done = [o for o in self.orders if o.pop("late", None)]
        check = [o["name"] for o in self.orders if o.get("maybe")]
        note = self.record(done) if done else ""
        if done:
            self.save_orders()
            self.refresh()
        if done or check:
            msg = f"지난번 등록 도중에 꺼졌어요. 이미 등록된 {len(done)}건은 다시 등록하지 않아요{note}."
            if check:
                msg += f" ⚠️ {', '.join(check[:3])} 은(는) 우체국 목록에 있는지 보고, 없으면 두 번 눌러 [저장] 하세요."
            self.problem(msg)
            self.problems = []
            self.say(msg)

    def on_news(self, m):
        kind = m[0]
        if not kind.startswith("upd") and kind != "closed":
            self.touch()
        if kind in ("find_note", "found", "find_fail"):
            self.finding = kind == "find_note"
            self.on_found(kind, m[1])
        elif kind == "upd_ready":
            self.new_data = m[1:]
            self.say(f"새 버전 {m[1]} 을(를) 받아 뒀어요. 쓰지 않는 시간에 자동으로 바꿀게요. (지금 하려면 [업데이트])")
        elif kind == "closed":
            if self.new_data and self.cfg.get("auto_update") and self.resting(wait=False):
                ver, note, data = self.new_data
                self.new_data = None
                import updater
                if ver > updater.local_version():
                    self.save_orders()
                    updater.apply(data, note)
                    self.restart(quiet=True)
                    return "restart"
        elif kind == "upd_avail":
            self.up_btn.config(text="★ 새 버전 받기")
            self.say(f"새 버전이 있어요. 오른쪽 아래 [★ 새 버전 받기] 를 눌러 주세요. {m[1]}")
        elif kind == "upd_done":
            self.up_btn.config(state="normal", text="업데이트")
            if m[1]:
                if messagebox.askyesno("업데이트 완료", f"새 버전으로 바꿨어요. ({m[2]})\n\n지금 프로그램을 다시 켤까요?"):
                    self.restart()
                    return "restart"
                self.say("업데이트 완료. 프로그램을 다시 켜면 적용돼요.")
            else:
                self.say(f"이미 최신 버전이에요. (버전 {getattr(self, 'version', '?')})")
        elif kind == "upd_fail":
            self.up_btn.config(state="normal", text="업데이트")
            self.say(f"업데이트를 받지 못했어요 (인터넷 확인): {m[1]}")
        elif kind == "tg":
            on = m[1].startswith("🟢")
            txt = re.sub(r" \(@\w+\)$", "", m[1].replace("🟢 ", "").replace("❌ ", ""))  # 봇 이름까지 쓰면 옆 글자가 잘림
            self.tg_label.config(text=("●  " if on else "○  ") + txt,
                                 fg=OK_DOT if on else (BAD_FG if m[1].startswith("❌") else MUTE))
        elif kind == "direct":
            self.add_direct(*m[1:])
        elif kind == "add":
            self.add_orders(m[1], m[2])
            if not m[1]:  # 모두 이미 있던 주문
                return
            bad = sum(1 for o in m[1] if op.missing(o))
            fixed = sum(1 for o in m[1] if o.get("addr_orig"))
            msg = f"주문 {len(m[1])}건이 들어왔어요 ({m[2]})."
            if fixed:
                msg += f" 주소 {fixed}건은 자동으로 고쳤어요(주황색 줄 — 맞는지 확인)."
            if bad:
                msg += f" 빨간 줄 {bad}건은 확인이 필요해요. 두 번 눌러 고쳐 주세요."
            err = next((o["addr_err"] for o in m[1] if o.get("addr_err")), "")
            if err:
                msg += f"  ⚠️ 주소 확인 실패: {err} — '점검하기' 로 확인해 주세요."
            self.say(msg)
            if m[2].startswith("텔레그램"):
                self.root.bell()
        elif kind == "pick":
            _, oid, idx, cid, mid = m
            same = [x for x in self.orders if x["id"] == oid or x["id"].startswith(oid + "_")]
            o = same[0] if same else None
            if o and idx >= 0 and all([af.pick(x, idx) for x in same]):
                txt = f"✅ {o['name']} 님 주소: {o['address']} ({o.get('zip', '')})"
            elif o:
                txt = f"✋ {o['name']} 님 주소는 컴퓨터에서 고쳐 주세요."
            else:
                txt = "이미 처리했거나 지운 주문이에요."
            self.save_orders()
            self.refresh()
            self.say(txt)
            if self.tg and mid:
                try:
                    self.tg.call("editMessageText", chat_id=cid, message_id=mid, text=txt)
                except Exception:
                    self.tg.send(cid, txt)
        elif kind == "rechecked":
            self.save_orders()
            self.refresh()
            if m[1]:
                self.say(" / ".join(m[1]))
        elif kind == "tg_sent":
            self.say("텔레그램에 표를 올렸어요." if m[1] else "❌ 텔레그램에 표를 올리지 못했어요. 인터넷을 확인하고 다시 눌러 주세요.")
            if m[2].winfo_exists():
                m[2].config(state="normal")
        elif kind == "print":
            self.print_waiting(chat_id=m[1])
        elif kind == "status_req" and self.tg:
            w = sum(o["status"] == "대기" for o in self.orders)
            d = sum(o["status"] == "완료" for o in self.orders)
            self.tg.send(m[1], f"출력 대기 {w}건 · 완료 {d}건")
        elif kind == "evening":
            self.eve_busy = False
            if not m[1]:
                text = f"⚠️ 지안 주문 엑셀을 저장하지 못했어요: {m[2]} (5분 뒤 다시 해요)"
                evening.save(last="")  # 다시 저장할 것으로 남겨 둠
                self.eve_retry = time.time() + 300
            else:
                text = f"지안 주문 엑셀을 저장했어요. {m[2]}" if m[2] else "저장할 지안 주문이 아직 없어요. 주문이 들어온 날 저녁부터 저장해요."
            self.say(text)
            win = getattr(self, "eve_win", None)
            if win is not None and win.winfo_exists():
                win.note.config(text=text)
        elif kind == "notify":
            self.say(m[1])
            own = self.cfg["sender"].get("personal_receipt")
            if own and f"주문접수처를 '{own}' 로 고르지" in m[1]:
                self.wrong_receipt = True  # 다음에 누르면 이름을 다시 물어봄
            if m[1][:1] in ("❌", "⚠", "⏸"):
                self.problem(m[1])
            # 진행·문제·로그인 소식은 앱 화면에만. 텔레그램에는 라벨 인쇄까지 끝났을 때 한 번만 (아래 done)
            if m[1].startswith("🖨 라벨 인쇄를 마쳤어요"):
                self.printed = True
        elif kind == "step":
            for o in self.orders:
                if o["id"] == m[2] and o.get("status") == "처리중":
                    o["step"] = "" if m[1] == "refused" else m[1]
                    self.save_orders()
        elif kind in ("done", "not_ready", "error"):
            ids = m[1]
            byid = {o["id"]: o for o in self.orders}
            if kind == "done":
                for oid, num in zip(ids, list(m[2]) + [None] * len(ids)):
                    if oid in byid and num is not None:
                        byid[oid].update(status="완료", tracking=num)
                        byid[oid].pop("step", None)
            taken = [byid[i] for i in ids if i in byid and byid[i]["status"] == "완료"]
            for oid in ids:  # 나머지는 대기로. 등록까지 끝난 것이 확인된 건은 완료, 알 수 없는 건은 빨간 줄
                if oid in byid and byid[oid]["status"] == "처리중":
                    self.settle(byid[oid])
                    if byid[oid].pop("late", None):
                        taken.append(byid[oid])
            maybe = [byid[i]["name"] for i in ids if i in byid and byid[i].get("maybe")]
            left = len(ids) - len(taken)
            if kind == "done":
                msg = f"✅ 우체국 등록 {len(taken)}건 완료" + (f" · {left}건은 다시 대기로 돌렸어요" if left else "")
            elif kind == "not_ready":
                msg = (f"📄 우체국 자동 입력은 아직 준비 중이에요. 주문 {len(ids)}건을 엑셀로 저장했어요: {m[2].name}")
                open_path(SAVE_DIR)
            else:
                msg = f"❌ 출력 중 문제가 생겼어요: {m[2]} — " + (f"등록된 {len(taken)}건은 완료로 두고, " if taken else "") + f"{left}건은 다시 대기로 돌려놨어요."
            if taken:
                msg += self.record(taken)
            if maybe:
                msg += f" ⚠️ {', '.join(maybe[:3])} 은(는) 우체국 목록에 있는지 먼저 보고, 없으면 두 번 눌러 [저장] 하세요."
            if self.later:
                msg += f" 개인 택배 {self.later}건이 남았어요. 인쇄가 끝나면 [우체국 등록 시작] 을 한 번 더 눌러 주세요."
                self.later = 0
            if kind == "done" and self.printed and taken:
                self.tg_all(f"✅ 송장 라벨 인쇄 완료 · {len(taken)}장")
            self.printed = False
            self.save_orders()
            self.refresh()
            if kind == "error":
                self.problem(msg)
            elif self.problems:  # 결과 줄에 가려져 이유를 못 보는 일이 없게 마지막 문제를 함께
                msg += "  |  " + self.problems[0] + (f" (외 {len(self.problems) - 1}건 → 문제기록.txt)" if len(self.problems) > 1 else "")
            self.problems = []
            self.say(msg)  # 결과는 앱 화면에만 (텔레그램에는 보내지 않음)


def make_shortcut():
    """처음 한 번, 바탕화면에 '송장 출력' 바로가기를 만듭니다. (윈도우 전용)"""
    if sys.platform != "win32":
        return
    try:
        import shortcut
        done = HERE / ".shortcut_done"
        if done.exists() and done.read_text(encoding="utf-8").strip() == shortcut.MADE:
            return
        ok, msg = shortcut.make()
        (HERE / "바로가기기록.txt").write_text(("성공: " if ok else "실패: ") + msg, encoding="utf-8")
    except Exception:
        (HERE / "바로가기기록.txt").write_text(traceback.format_exc(), encoding="utf-8")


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


def relaunch(small=False):
    """프로그램을 새로 켭니다. 검은 창(터미널)이 뜨지 않게 pythonw 로."""
    global LOCK
    try:
        if LOCK:
            LOCK.close()
    except Exception:
        pass
    LOCK = None
    exe = Path(sys.executable)
    if sys.platform == "win32" and exe.name.lower() == "python.exe" and exe.with_name("pythonw.exe").exists():
        exe = exe.with_name("pythonw.exe")
    subprocess.Popen([str(exe), str(HERE / "app.py")] + (["--min"] if small else []), cwd=str(HERE),
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def own_taskbar():
    """작업 표시줄에서 다른 파이썬 프로그램(pythonw.exe)과 한 묶음·한 아이콘이 되지 않게. 창을 만들기 전에 불러야 함"""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p("SongjangAuto.App"))
    except Exception:
        traceback.print_exc()


def main():
    global LOCK
    own_taskbar()
    lock = LOCK = single_instance()
    if lock is None:
        r = tk.Tk()
        r.withdraw()
        messagebox.showinfo("이미 켜져 있어요", "송장 프로그램이 이미 켜져 있어요.\n작업 표시줄에서 열려 있는 창을 찾아 주세요.")
        r.destroy()
        return
    import updater
    try:
        back = updater.starting()
    except Exception:
        back = False
    if back:  # 새 버전이 거듭 켜지다 말아서 앞 버전으로 되돌림 → 앞 버전으로 다시 켬
        relaunch("--min" in sys.argv)
        return
    root = tk.Tk()
    try:
        if sys.platform == "win32":
            root.iconbitmap(default=str(HERE / "app.ico"))
            root.own_icon = True
    except Exception:
        traceback.print_exc()
    if "--min" in sys.argv:  # 창이 잠깐이라도 앞에 뜨지 않게 그리기 전에 내림
        root.iconify()
    try:
        app = App(root)

        def fine():  # 20초 동안 잘 돌면 새 버전으로 확정
            text = updater.started()
            if text:
                app.say(text)
        root.after(20000, fine)
    except Exception as e:
        (HERE / "오류기록.txt").write_text(traceback.format_exc(), encoding="utf-8")
        root.withdraw()
        try:
            back = updater.rollback()  # 방금 바꾼 새 버전 때문이면 앞 버전으로 되돌려 다시 켬
        except Exception:
            back = False
        if back:
            root.destroy()
            relaunch("--min" in sys.argv)
            return
        messagebox.showerror("시작 오류", f"프로그램을 시작하지 못했어요.\n\n{e}\n\n'점검하기' 를 실행하거나 오류기록.txt 를 Claude 에게 보여 주세요.")
        root.destroy()
        return
    root.mainloop()


if __name__ == "__main__":
    main()
