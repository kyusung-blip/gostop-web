import time
import uuid
import streamlit as st
from streamlit_autorefresh import st_autorefresh
from github_db import load_json, save_json, update_heartbeat
from game_engine import GoStopEngine

st.set_page_config(page_title="온라인 고스톱", layout="wide")

# 5초마다 자동 새로고침 (온라인 상태 확인 및 초대 메시지 실시간 수신용)
st_autorefresh(interval=5000, key="datarefresh")

# 세션 상태 초기화
if "user_id" not in st.session_state:
    st.session_state.user_id = None
if "room_id" not in st.session_state:
    st.session_state.room_id = None
if "last_winner" not in st.session_state:
    st.session_state.last_winner = None

# -----------------------------------------
# 1. 로그인 화면
# -----------------------------------------
def login_page():
    st.title("🎴 파이썬 온라인 고스톱")
    with st.form("login_form"):
        uid = st.text_input("아이디 (ID)")
        upw = st.text_input("비밀번호 (PW)", type="password")
        submitted = st.form_submit_button("로그인")
        
        if submitted:
            users, sha = load_json("data/users.json")
            if uid in users and users[uid]["pw"] == upw:
                st.session_state.user_id = uid
                users[uid]["last_seen"] = time.time()
                save_json("data/users.json", users, sha, f"Login: {uid}")
                st.rerun()
            else:
                st.error("아이디 또는 비밀번호가 일치하지 않습니다.")

# -----------------------------------------
# 2. 로비 화면 (방 생성 / 참여 / 친구목록 & 초대)
# -----------------------------------------
def lobby_page():
    uid = st.session_state.user_id
    users = update_heartbeat(uid)
    me = users[uid]
    now = time.time()

    # 상단 바: 내 정보 및 로그아웃
    col1, col2, col3 = st.columns([3, 2, 1])
    col1.subheader(f"환영합니다, {uid}님!")
    col2.metric("보유 머니", f"{me['money']:,} 원")
    if col3.button("로그아웃"):
        users, sha = load_json("data/users.json")
        users[uid]["last_seen"] = 0  # 즉시 오프라인 처리
        save_json("data/users.json", users, sha, f"Logout: {uid}")
        st.session_state.user_id = None
        st.rerun()

    st.divider()

    # 실시간 초대 메시지 팝업 알림
    if me.get("invite"):
        inv = me["invite"]
        st.info(f"📩 **{inv['from']}**님이 게임방(`{inv['room_id']}`, 점당 {inv['point']}원)에 초대했습니다!")
        c1, c2 = st.columns(2)
        if c1.button("초대 수락 및 입장"):
            join_room(inv["room_id"])
        if c2.button("거절"):
            users, sha = load_json("data/users.json")
            users[uid]["invite"] = None
            save_json("data/users.json", users, sha, "Decline invite")
            st.rerun()

    left_col, right_col = st.columns([2, 1])

    # [좌측] 방 생성 및 방 코드 입력
    with left_col:
        st.subheader("🏠 게임방 만들기")
        point_val = st.radio("점당 금액 설정", [500, 1000, 5000], horizontal=True, format_func=lambda x: f"{x:,}원")
        if st.button("방 생성하기", type="primary"):
            new_room_id = str(uuid.uuid4())[:6].upper()
            rooms, r_sha = load_json("data/rooms.json")
            rooms[new_room_id] = {
                "host": uid,
                "players": [uid],
                "point": point_val,
                "status": "waiting",
                "game_state": None
            }
            save_json("data/rooms.json", rooms, r_sha, f"Create room {new_room_id}")
            st.session_state.room_id = new_room_id
            st.rerun()

        st.subheader("🚪 참여 방 코드 입력")
        input_room = st.text_input("초대받은 방 코드 입력 (예: A1B2C3)").upper()
        if st.button("방 참여하기"):
            join_room(input_room)

    # [우측] 친구 목록 (온라인 녹색 표시)
    with right_col:
        st.subheader("👥 친구 목록")
        for f_id in me.get("friends", []):
            if f_id in users:
                is_online = (now - users[f_id].get("last_seen", 0)) < 12
                status_icon = "🟢" if is_online else "⚪"
                st.write(f"{status_icon} **{f_id}** ({'접속중' if is_online else '오프라인'})")

def join_room(room_id):
    uid = st.session_state.user_id
    rooms, r_sha = load_json("data/rooms.json")
    if room_id in rooms and len(rooms[room_id]["players"]) < 3:
        if uid not in rooms[room_id]["players"]:
            rooms[room_id]["players"].append(uid)
            save_json("data/rooms.json", rooms, r_sha, f"{uid} joined {room_id}")
        # 초대장 비우기
        users, u_sha = load_json("data/users.json")
        users[uid]["invite"] = None
        save_json("data/users.json", users, u_sha, "Clear invite")
        
        st.session_state.room_id = room_id
        st.rerun()
    else:
        st.error("유효하지 않은 방 코드이거나 인원이 가득 찼습니다.")

# -----------------------------------------
# 3. 대기실 및 게임 진행 화면
# -----------------------------------------
def room_page():
    uid = st.session_state.user_id
    rid = st.session_state.room_id
    users = update_heartbeat(uid)
    rooms, r_sha = load_json("data/rooms.json")
    room = rooms.get(rid)
    now = time.time()

    if not room:
        st.session_state.room_id = None
        st.rerun()

    st.title(f"🎴 방 코드: {rid} (점당 {room['point']:,}원)")
    st.write(f"현재 참여자: **{', '.join(room['players'])}** (방장: {room['host']})")

    # 대기 중일 때: 온라인 친구 초대 기능
    if room["status"] == "waiting":
        st.subheader("📨 온라인 친구 초대하기")
        online_friends = [
            f for f in users[uid].get("friends", [])
            if f in users and (now - users[f].get("last_seen", 0)) < 12 and f not in room["players"]
        ]
        if online_friends:
            for f_id in online_friends:
                c1, c2 = st.columns([2, 1])
                c1.write(f"🟢 {f_id}")
                if c2.button("초대 메시지 보내기", key=f"inv_{f_id}"):
                    u_data, u_sha = load_json("data/users.json")
                    u_data[f_id]["invite"] = {
                        "from": uid,
                        "room_id": rid,
                        "point": room["point"]
                    }
                    save_json("data/users.json", u_data, u_sha, f"Invite {f_id}")
                    st.toast(f"{f_id}님에게 초대 메시지를 보냈습니다!")
        else:
            st.caption("현재 초대 가능한 온라인 친구가 없습니다.")

        # 2명 이상 모이면 방장이 게임 시작 가능
        if uid == room["host"] and len(room["players"]) >= 2:
            if st.button("게임 시작!", type="primary"):
                # 첫 판은 방 생성자 시작, 이후 판은 직전 승자부터 순서 정렬
                players = room["players"]
                if st.session_state.last_winner in players:
                    w_idx = players.index(st.session_state.last_winner)
                    players = players[w_idx:] + players[:w_idx]
                
                engine = GoStopEngine(players, room["point"])
                room["status"] = "playing"
                room["game_state"] = {
                    "players": players,
                    "hands": engine.hands,
                    "board": engine.board,
                    "captured": engine.captured,
                    "deck": engine.deck,
                    "turn_idx": 0
                }
                save_json("data/rooms.json", rooms, r_sha, "Start game")
                st.rerun()

    # 게임 진행 화면
    elif room["status"] == "playing":
        gs = room["game_state"]
        current_turn_player = gs["players"][gs["turn_idx"]]
        st.info(f"👉 현재 차례: **{current_turn_player}**")

        st.subheader("바닥 패")
        b_cols = st.columns(8)
        for idx, card in enumerate(gs["board"]):
            b_cols[idx % 8].image(f"cards/{card}.png", width=70)

        st.divider()
        st.subheader("내 손패")
        my_hand = gs["hands"][uid]
        h_cols = st.columns(10)
        for idx, card in enumerate(my_hand):
            with h_cols[idx % 10]:
                st.image(f"cards/{card}.png", width=70)
                if current_turn_player == uid:
                    if st.button("내기", key=f"play_{card}"):
                        # 패 내기 및 턴 넘기기 처리 (단순화된 턴 진행 예시)
                        gs["hands"][uid].remove(card)
                        gs["board"].append(card)
                        if gs["deck"]:
                            gs["board"].append(gs["deck"].pop())
                        gs["turn_idx"] = (gs["turn_idx"] + 1) % len(gs["players"])
                        
                        # 모든 패 소진 시 종료 및 정산 예시
                        if len(gs["hands"][uid]) == 0:
                            finish_game(room, rooms, r_sha, uid)
                        else:
                            save_json("data/rooms.json", rooms, r_sha, f"{uid} played {card}")
                        st.rerun()

    if st.button("방 나가기"):
        st.session_state.room_id = None
        st.rerun()

def finish_game(room, rooms, r_sha, winner):
    """게임 종료 후 점수 계산 및 각 ID의 사용자 정보(돈)에 저장"""
    engine = GoStopEngine(room["game_state"]["players"], room["point"])
    engine.captured = room["game_state"]["captured"]
    money_changes = engine.settle_money(winner)

    users, u_sha = load_json("data/users.json")
    for p_id, diff in money_changes.items():
        if p_id in users:
            users[p_id]["money"] += diff
    save_json("data/users.json", users, u_sha, f"Settle game: winner {winner}")

    st.session_state.last_winner = winner
    room["status"] = "waiting"
    room["game_state"] = None
    save_json("data/rooms.json", rooms, r_sha, "Game finished")

# 메인 라우팅
if st.session_state.user_id is None:
    login_page()
elif st.session_state.room_id is None:
    lobby_page()
else:
    room_page()
