"""앱 창 주소 번호(포트) 정하기 — 프로그램끼리 번호가 겹쳐 남의 화면이 뜨는 일을 막는다.

규칙 (court_search/PORTS.md 와 같음)
  · 프로그램마다 10개짜리 번호 칸을 하나씩 갖는다.  42001~42009 종합관리, 42011~42019 업무도구, …
  · 자기 칸 첫 번호부터 차례로 비어 있는 번호를 쓴다. 칸 밖(남의 칸, 아무 번호)은 절대 쓰지 않는다.
  · 누가 받고 있는 번호는 건너뛴다. 화면에 자기 이름표(app-id)를 달아 두고, 창이 뜬 뒤 한 번 더 확인한다.
이 파일은 프로그램마다 같은 내용으로 둔다 (APP_ID·APP_PORT 는 각 main.py 에).
"""
import socket

BAND = 9  # 한 프로그램이 쓰는 번호 개수 (42011~42019)


def is_free(port):
    """그 번호를 아무도 받고 있지 않고, 지금 내가 잡을 수 있는지"""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.3):
            return False  # 누가 이미 받고 있음 (다른 프로그램이거나 이미 켜진 내 창)
    except OSError:
        pass
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def pick(base, log=None):
    """자기 칸(base ~ base+BAND-1) 안에서 빈 번호. 칸이 다 차면 None (남의 번호를 쓰느니 열지 않음)"""
    for port in range(base, base + BAND):
        if is_free(port):
            if port != base and log:
                log(f"포트 {base} 사용 중 — 같은 칸의 {port} 로 엽니다")
            return port
    if log:
        log(f"포트 {base}~{base + BAND - 1} 이 모두 사용 중")
    return None


CHECK_JS = "document.documentElement.getAttribute('data-app-id') || ''"


def wrong_screen_html(app_name):
    return (
        "<meta charset='utf-8'><body style='font-family:sans-serif;padding:40px;line-height:1.7'>"
        f"<h2>{app_name} 화면을 열지 못했습니다</h2>"
        "<p>다른 프로그램이 같은 주소 번호를 쓰고 있어, 그 프로그램 화면이 대신 뜰 뻔했습니다.<br>"
        "열린 다른 업무 프로그램을 모두 닫고 이 프로그램을 다시 켜 주세요.</p></body>"
    )
