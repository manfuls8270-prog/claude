"""우체국 계약택배 사이트(ship.epost.go.kr)를 크롬으로 자동 조작합니다.

- 로그인 정보는 저장하지 않습니다. 처음 한 번 사장님이 열린 크롬 창에서 직접 로그인하면,
  그 로그인 상태가 'browser_profile' 폴더에 남아서 다음부터는 대부분 다시 로그인하지 않아도 됩니다.
- 실제로 어떤 버튼을 누를지는 epost_steps.py 에 적혀 있습니다.
  (사장님 컴퓨터에서 클릭 과정을 녹화한 뒤 채워 넣습니다.)
"""
from pathlib import Path

import epost_steps

HERE = Path(__file__).resolve().parent
PROFILE = HERE / "browser_profile"


class Epost:
    def __init__(self, url, show_browser=True, user_id="", password="", auto_login=False):
        self.url = url
        self.show = show_browser
        self.user_id = user_id
        self.password = password
        self.auto_login = auto_login and bool(user_id and password)
        self._pw = None
        self._ctx = None

    def page(self):
        """크롬을 열고(이미 열려 있으면 그대로) 우체국 페이지를 돌려줍니다."""
        if self._ctx is None:
            from playwright.sync_api import sync_playwright
            self._pw = sync_playwright().start()
            self._ctx = self._pw.chromium.launch_persistent_context(
                str(PROFILE),
                channel="chrome",          # 컴퓨터에 설치된 크롬 사용
                headless=not self.show,
                accept_downloads=True,
                viewport=None,
                args=["--start-maximized"],
            )
        pages = self._ctx.pages
        pg = pages[0] if pages else self._ctx.new_page()
        if "epost.go.kr" not in (pg.url or ""):
            pg.goto(self.url)
        return pg

    def issue(self, orders, sender, notify):
        """주문 목록을 우체국에 등록하고 송장을 출력합니다.

        돌려주는 값: 주문마다 송장번호(알 수 없으면 빈 글자) 목록
        """
        if not epost_steps.READY:
            raise NotReady()
        pg = self.page()
        if not epost_steps.is_logged_in(pg):
            if self.auto_login:
                notify("🔐 로그인이 풀려 있어서 자동으로 다시 로그인할게요.")
                epost_steps.login(pg, self.user_id, self.password)
            if not epost_steps.is_logged_in(pg):
                notify("🔐 우체국 로그인이 필요해요. 컴퓨터의 크롬 창에서 로그인해 주세요. (5분 기다릴게요)")
                epost_steps.wait_for_login(pg, timeout_sec=300)
            notify("✅ 로그인 확인했어요. 계속 진행할게요.")
        return epost_steps.register_and_print(pg, orders, sender)

    def close(self):
        try:
            if self._ctx:
                self._ctx.close()
            if self._pw:
                self._pw.stop()
        finally:
            self._ctx = self._pw = None


class NotReady(Exception):
    """아직 사이트 클릭 순서(epost_steps.py)가 채워지지 않았을 때"""
