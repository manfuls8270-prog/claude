# 송장출력 자동화 — Claude 작업 안내

사용자는 개발자가 아닙니다. 쉬운 한국어로, 한 단계씩 안내하세요. 가능한 작업은 직접 하세요.

## 이 프로그램
우체국 계약택배(ship.epost.go.kr) 송장 출력을 자동화하는 윈도우용 파이썬 프로그램. AI를 쓰지 않아 실행 비용이 없음.
- `app.py`: tkinter 화면. 맨 위 붙여넣기 칸 → [주문 읽기] → 주문 표 → [② 우체국 송장 출력]. 텔레그램 봇 스레드와 우체국 작업 스레드 포함. 하나만 실행되도록 127.0.0.1:47651 포트로 잠금.
- `order_parser.py`: 주문 글(자유 형식, 텔레그램 복사 머리줄 포함)에서 이름/전화/주소/우편번호/상품/수량/메모 추출. 규칙 기반.
- `epost.py`: Playwright 로 설치된 크롬(channel="chrome")을 `browser_profile` 폴더 프로필로 열어 로그인 유지. 로그인이 풀리면 auto_login 설정 시 재로그인, 아니면 텔레그램으로 알리고 대기.
- `epost_steps.py`: 사용자 녹화(2026-12-14) 기반. 사이트는 **biz.epost.go.kr** (Nexacro 화면, id 끝부분으로 요소를 찾음).
  흐름: 로그인 → 계약소포 → 개별등록 → 주문인 이름 → 우편번호검색(도로명 검색 → 상세주소) → 전화 → '주문인 정보와 동일' → 상품명 → 내용물추가 → [등록]. 주문을 모두 등록한 뒤 목록 전체 선택 → 라벨 인쇄(한 번에).
  `confirm_before_register = yes`(기본)면 입력만 하고 [등록]·[라벨 인쇄]는 사용자가 누름. **아직 실제 사이트에서 검증 전** — 인쇄 버튼 이름과 알림창 처리 확인 필요.
- `updater.py` / `업데이트하기.bat` / [업데이트] 버튼: GitHub(공개 저장소) 브랜치 claude/bold-mayer-982owf 의 epost-bot/version.json 을 보고 새 파일을 받음. **코드를 고치면 version.json 의 version 을 1 올리고 files 목록을 맞춘 뒤 push 해야 사용자에게 전달됨.**
- `address_fix.py`: 카카오 로컬 API(config [address] kakao_rest_key)로 주소 확인. 비슷한 주소로는 절대 바꾸거나 보내지 않음(사용자 지시): `place.same_place` 로 시·구·이름·번호가 모두 같을 때만 통과, 아니면 addr_ok=False + addr_cands(후보) → 텔레그램 인라인 버튼/편집창에서 선택. addr_ok False 면 missing() 에 "주소 확인".
- `spacing.py`: 붙여 쓴 주소 나누기(시·군·구 이름 목록 사용). 번호 경계를 알 수 없으면 나누지 않음. `place.py`: 같은 곳인지 엄격 비교 + 고른 주소 기억(확인한주소.json, 로컬 전용).
- `check.py` / `점검하기.bat`: 설치·설정·텔레그램 연결 점검.
- `설치하기.bat`, `실행하기.bat`(pyw app.py), `녹화하기.bat`(playwright codegen).

- 표 색깔: 빨강=확인필요(missing), 주황=주소 자동수정(addr_orig 있고 addr_confirmed 없음, 편집창 저장 시 해제), 파랑=처리중, 회색=완료. 표 위에 색깔 설명 줄.

## 현재 상태 (완료)
- 파이썬 3.14, 부품 설치 완료. 텔레그램 봇 @songjang_print_auto_bot 연결 완료.
- 단체방 "프린터 송장 출력방" 등록 완료. 단체방에서는 전화번호나 주소가 있는 글만 주문으로 받음.

## 다음 할 일
0. (v27, 2026-12-15) 사용자 PC에서 실제 확인할 것:
   - 우체국 우편번호 검색: 주소 뒷부분(원화로 123)부터 검색 → '총건수' 읽기(result_count) → 결과 줄 클릭(click_result) → 상세주소. 실제 사이트에서 총건수 글자·결과 줄 클릭이 되는지.
   - 자동 로그인([우체국 로그인] 버튼 → config.ini [epost]), 라벨 인쇄 버튼(오늘 사용자가 녹화함 → 녹화보내기.bat 로 받기).
   - 네이버 지역 검색 보조(config [address] naver_client_id/secret, 선택), 로고(logo.png 는 로컬에만), 체크 칸/전체 선택.
1. **우체국 사이트 자동 입력 완성**: 사용자가 출력 순서를 알려 주기로 함(화면 캡처 + 설명, 또는 `녹화하기.bat`).
   그걸로 `epost_steps.py` 의 is_logged_in / login / wait_for_login / register_and_print 를 채우고 READY = True.
   로그인은 아이디/비번 방식. 버튼은 화면 글자 기준(get_by_role / get_by_text)으로 찾을 것.
2. `config.ini` 의 [sender] 보내는 분 정보가 아직 견본 값 → 실제 값으로 채우도록 안내.

## 지켜야 할 것
- **송장 1장 = 최대 10kg** (5kg 상자 2개를 묶어 송장 1장). 10kg 넘는 주문은 10kg씩 송장을 여러 장 (20kg→2장, 40kg→4장, 25kg→10·10·5). app.py split_boxes / split_in_table, config [order] box_max = 10.
- `config.ini` 에는 봇 토큰과 우체국 아이디/비번이 들어감. **내용을 화면에 출력하거나 다른 곳에 보내지 말 것.** 수정이 필요하면 해당 줄만 고칠 것.
- 녹화 결과나 로그에 비밀번호가 있으면 가릴 것.
- 결제·접수 확정 같은 되돌릴 수 없는 버튼은 사용자 확인 후 누를 것.
- 원본 코드: GitHub manfuls8270-prog/claude, 브랜치 claude/bold-mayer-982owf, 폴더 epost-bot.
