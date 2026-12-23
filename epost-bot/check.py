"""설치와 텔레그램 연결 상태를 하나씩 점검해서 보여 줍니다."""
import configparser
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ok = lambda t: print("  [O] " + t)
no = lambda t: print("  [X] " + t)

print("\n=== 송장출력 자동화 점검 ===\n")
print("1) 파이썬")
ok(f"파이썬 {sys.version.split()[0]}")

print("\n2) 필요한 부품")
for mod in ("requests", "openpyxl", "playwright", "tkinter"):
    try:
        __import__(mod)
        ok(mod)
    except Exception:
        no(f"{mod} 이(가) 없어요 → '설치하기' 를 다시 실행해 주세요")

print("\n3) 설정 파일(config.ini)")
cfg = HERE / "config.ini"
token = ""
if not cfg.exists():
    no("config.ini 가 없어요 → '설치하기' 를 다시 실행해 주세요")
else:
    raw = cfg.read_bytes()
    enc = "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8"
    try:
        text = raw.decode(enc)
    except UnicodeDecodeError:
        text = raw.decode("cp949", errors="replace")
        no("config.ini 가 UTF-8 이 아니에요 (메모장 저장 시 인코딩: UTF-8 로 저장해 주세요)")
    c = configparser.ConfigParser(strict=False)
    try:
        c.read_string(text)
        token = c.get("telegram", "bot_token", fallback="").strip()
    except Exception as e:
        no(f"config.ini 형식이 깨졌어요: {e}")
    if not token:
        no("bot_token 이 비어 있어요")
    else:
        shown = token[:4] + "…" + token[-3:] if len(token) > 10 else token
        if ":" not in token or not token.split(":")[0].isdigit():
            no(f"토큰 모양이 이상해요 ({shown}). '숫자:영문' 모양이어야 해요. 앞뒤 따옴표나 공백이 없는지 확인하세요")
        else:
            ok(f"토큰 읽음 ({shown}, {len(token)}글자)")
    ids = c.get("telegram", "allowed_chat_ids", fallback="").strip() if c.sections() else ""
    if ":" in ids:
        no("allowed_chat_ids 줄에 토큰이 들어가 있어요 → 토큰은 bot_token 줄로 옮기고, 이 줄은 비워 두세요")
    else:
        print(f"  [-] 허용된 대화 번호: {ids or '(아직 없음 - 봇에게 말을 걸면 알려 줘요)'}")

print("\n4) 텔레그램 연결")
if token:
    try:
        import requests
        r = requests.get(f"https://api.telegram.org/bot{token}/getMe", timeout=15)
        j = r.json()
        if j.get("ok"):
            ok(f"연결 성공! 봇 이름: {j['result'].get('first_name')} (@{j['result'].get('username')})")
        else:
            no(f"텔레그램이 토큰을 거절했어요: {j.get('description')} → BotFather 에서 토큰을 다시 복사해 주세요")
    except ImportError:
        no("requests 부품이 없어서 확인 못 했어요 → '설치하기' 를 다시 실행해 주세요")
    except Exception as e:
        no(f"텔레그램 서버에 접속하지 못했어요: {e.__class__.__name__}")
        print("      회사/공유기 보안 프로그램이 텔레그램 접속을 막고 있을 수 있어요.")
else:
    no("토큰이 없어서 건너뜀")

print("\n5) 주소 확인 (카카오)")
kkey = ""
try:
    kkey = c.get("address", "kakao_rest_key", fallback="").strip() or next(
        (c.get(sec, "kakao_rest_key").strip() for sec in c.sections()
         if c.get(sec, "kakao_rest_key", fallback="").strip()), "")
except Exception:
    pass
if not kkey:
    print("  [-] 카카오 키 없음 (주소 오타 확인을 쓰려면 사용설명서의 '카카오 키 받기')")
else:
    try:
        import address_fix
        docs = address_fix._get("address", kkey, query="세종대로 110")
        ok(f"카카오 주소 검색 성공 ({len(docs)}건)") if docs else no("카카오가 결과를 주지 않았어요")
    except Exception as e:
        msg = str(e)
        body = ""
        try:
            body = e.read().decode("utf-8", "replace")[:200]
        except Exception:
            pass
        if "401" in msg or "403" in msg:
            no("카카오 키가 올바르지 않거나 '카카오맵' 사용 설정이 꺼져 있어요")
            if body:
                print("      카카오 답: " + body)
        else:
            no(f"카카오에 접속하지 못했어요: {e.__class__.__name__}")

print("\n6) 정부 도로명주소 확인 (선택)")
try:
    import address_fix
    address_fix.JUSO = c.get("address", "juso_key", fallback="").strip()
    good, why = address_fix.juso_test()
    print(f"  [-] {why}") if good is None else (ok(why) if good else no(why))
except Exception as e:
    no(f"도로명주소 확인을 못 했어요: {e.__class__.__name__}")

print("\n7) 네이버 주소 확인 (선택)")
try:
    import address_fix
    address_fix.NAVER = (c.get("address", "naver_client_id", fallback="").strip(), c.get("address", "naver_client_secret", fallback="").strip())
    good, why = address_fix.naver_test()
    print(f"  [-] {why}") if good is None else (ok(why) if good else no(why))
except Exception as e:
    no(f"네이버 확인을 못 했어요: {e.__class__.__name__}")

print("\n점검 끝. 이 창을 캡처해서 Claude 에게 보여 주세요. (토큰은 가려져 있어요)\n")
