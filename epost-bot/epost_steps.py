"""우체국 사이트에서 실제로 누를 버튼과 칸의 순서입니다.

⚠️ 아직 비어 있어요.
사장님 컴퓨터에서 '녹화하기.bat' 으로 클릭 과정을 한 번 녹화해서 그 내용을 Claude 에게 보내 주시면,
Claude 가 이 파일을 채워 드립니다. 채워지기 전까지는 봇이 주문을 엑셀로만 저장합니다.
"""

# 이 파일이 채워지면 True 로 바뀝니다.
READY = False


def is_logged_in(page):
    """로그인 되어 있으면 True. (예: '로그아웃' 버튼이 보이는지 확인)"""
    raise NotImplementedError


def login(page, user_id, password):
    """아이디/비번 칸에 입력하고 로그인 버튼을 누릅니다."""
    raise NotImplementedError


def wait_for_login(page, timeout_sec=300):
    """사장님이 크롬 창에서 로그인할 때까지 기다립니다."""
    raise NotImplementedError


def register_and_print(page, orders, sender):
    """주문을 한 건씩(또는 엑셀 일괄) 등록하고 송장 출력 버튼까지 누릅니다.

    orders: [{'name','phone','zip','address','item','qty','memo'}, ...]
    sender: {'name','phone','zip','address', 'weight_kg'}
    돌려주는 값: 송장번호 목록 (모르면 '')
    """
    raise NotImplementedError
