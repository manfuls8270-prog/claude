"""우체국 계약소포 사이트(biz.epost.go.kr)를 크롬으로 자동 조작합니다.

- 크롬은 'browser_profile' 폴더의 전용 프로필로 열려서, 한 번 로그인하면 로그인 상태가 유지됩니다.
- 아이디/비번은 config.ini 에만 있고(auto_login = yes 일 때만 사용), 코드에는 없습니다.
- 실제로 누르는 칸과 버튼은 epost_steps.py 에 있습니다.
"""
from pathlib import Path

import epost_steps

HERE = Path(__file__).resolve().parent
PROFILE = HERE / "browser_profile"
SITE = "https://biz.epost.go.kr/ui/index.jsp"


# 우체국 라벨 인쇄는 이 컴퓨터에 설치된 인쇄 프로그램과 '내 컴퓨터 안(localhost)' 통신으로 연결됩니다.
# 새 크롬은 사이트가 내 컴퓨터 프로그램에 말을 거는 것을 막거나 허락을 묻는데, 자동 창에서는 그 허락이
# 거절되어 '인쇄 프로그램을 설치하라' 는 안내가 뜹니다. 그 막음을 풀고 허락을 미리 줍니다.
LOCAL_PRINT_ARGS = [
    "--disable-features=LocalNetworkAccessChecks,BlockInsecurePrivateNetworkRequests,"
    "PrivateNetworkAccessSendPreflights,PrivateNetworkAccessRespectPreflightResults",
]
EPOST_ORIGINS = ("https://biz.epost.go.kr", "https://ship.epost.go.kr", "https://www.epost.go.kr")


def allow_local_print(ctx):
    for origin in EPOST_ORIGINS:
        for perm in ("local-network-access",):
            try:
                ctx.grant_permissions([perm], origin=origin)
            except Exception:
                pass


class Epost:
    def __init__(self, url, show_browser=True, user_id="", password="", auto_login=False, confirm=True, quiet=False):
        self.quiet = quiet  # 저절로 찾아올 때: 창을 띄우지 않고, 로그인을 기다리지 않음
        # 예전 설정(ship.epost.go.kr)이면 실제 사이트 주소로 바꿉니다
        self.url = SITE if (not url or "ship.epost.go.kr" in url) else url
        self.show = show_browser and not quiet
        self.user_id = user_id
        self.password = password
        self.auto_login = auto_login and bool(user_id and password)
        self.confirm = confirm
        self._pw = None
        self._ctx = None

    def _alive(self):
        try:
            self._ctx.pages  # 사장님이 크롬을 닫았으면 여기서 오류
            return bool(self._ctx.browser is None or self._ctx.browser.is_connected())
        except Exception:
            return False

    def page(self):
        """크롬을 열고(이미 열려 있으면 그대로) 우체국 페이지를 돌려줍니다."""
        if self._ctx is not None and not self._alive():
            self.close()
        if self._ctx is None:
            from playwright.sync_api import sync_playwright
            self._pw = sync_playwright().start()
            opts = dict(
                channel="chrome",          # 컴퓨터에 설치된 크롬 사용
                headless=not self.show,
                accept_downloads=True,
                no_viewport=True,
                args=["--window-size=1920,1080" if self.quiet else "--start-maximized"] + LOCAL_PRINT_ARGS,
                # 확장 프로그램을 끄지 않음 (우체국 라벨 인쇄가 설치된 프로그램·확장과 통신할 수 있게)
                ignore_default_args=["--disable-extensions",
                                     "--disable-component-extensions-with-background-pages"],
            )
            try:  # 크롬 보안 칸막이를 켬 ('--no-sandbox' 경고 줄이 안 뜸)
                self._ctx = self._pw.chromium.launch_persistent_context(str(PROFILE), chromium_sandbox=True, **opts)
            except Exception:  # 이 컴퓨터에서 안 되면 예전 방식으로
                self._ctx = self._pw.chromium.launch_persistent_context(str(PROFILE), **opts)
            allow_local_print(self._ctx)
        pages = [p for p in self._ctx.pages if not p.is_closed()]
        pg = pages[0] if pages else self._ctx.new_page()
        if "epost.go.kr" not in (pg.url or ""):
            pg.goto(self.url, wait_until="domcontentloaded")
        try:
            pg.bring_to_front()
        except Exception:
            pass
        return pg

    def issue(self, orders, sender, notify):
        """주문을 우체국에 등록합니다.

        돌려주는 값: 주문마다 결과 목록 ('' = 등록됨, None = 못 함 → 다시 대기로)
        """
        if not epost_steps.READY:
            raise NotReady()
        pg = self.ready_page(notify)
        return epost_steps.register_all(pg, orders, sender, notify, confirm=self.confirm)

    def find(self, start, end, receipt, notify):
        """[운송장출력] 화면에서 receipt 택배 목록을 찾아 글로 돌려줍니다 (조회만)"""
        import epost_find
        return epost_find.find(self.ready_page(notify), start, end, receipt, notify)

    def ready_page(self, notify):
        """로그인까지 끝난 우체국 화면"""
        pg = self.page()
        epost_steps.wait_loaded(pg)
        if not epost_steps.is_logged_in(pg):
            if self.auto_login:
                notify("🔐 우체국에 자동으로 로그인할게요.")
                epost_steps.login(pg, self.user_id, self.password)
            if self.quiet and not epost_steps.is_logged_in(pg):
                raise RuntimeError("우체국 로그인이 안 됐어요. 첫 화면의 [우체국 로그인] 에서 아이디·비밀번호와 자동 로그인을 확인해 주세요")
            if not epost_steps.is_logged_in(pg):
                if self.auto_login:
                    notify("⚠️ 자동 로그인이 안 됐어요. 아이디/비밀번호가 맞는지 프로그램의 [우체국 로그인] 에서 확인해 주세요.")
                notify("🔐 우체국 로그인이 필요해요. 컴퓨터의 크롬 창에서 로그인해 주세요. (5분 기다릴게요)"
                       + ("" if self.auto_login else "\n다음부터 자동으로 하려면 프로그램의 [우체국 로그인] 버튼에서 아이디/비번을 넣어 주세요."))
                epost_steps.wait_for_login(pg, timeout_sec=300)
            notify("✅ 로그인 확인했어요.")
        return pg

    def close(self):
        try:
            if self._ctx:
                self._ctx.close()
        except Exception:
            pass
        try:
            if self._pw:
                self._pw.stop()
        except Exception:
            pass
        self._ctx = self._pw = None


class NotReady(Exception):
    """아직 사이트 클릭 순서(epost_steps.py)가 채워지지 않았을 때"""
