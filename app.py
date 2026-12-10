import time
import uuid
import streamlit as st
from streamlit_autorefresh import st_autorefresh
from github_db import load_json, save_json, update_heartbeat
from game_engine import GoStopEngine

st.set_page_config(page_title="온라인 맞고 & 고스톱", layout="wide")

# 5초마다 자동 새로고침
st_autorefresh(interval=5000, key="datarefresh")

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
    st.title("🎴 온라인 맞고 & 고스톱")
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
# 2. 로비 화면 (모드 선택 + 방 생성 / 참여 / 친구목록)
# -----------------------------------------
def lobby_page():
    uid = st.session_state.user_id
    users = update_heartbeat(uid)
    me = users[uid]
    now = time.time()

    col1, col2, col3 = st.columns([3, 2, 1])
    col1.subheader(f"환영합니다, {uid}님!")
    col2.metric("보유 머니", f"{me['money']:,} 원")
    if col3.button("로그아웃"):
        users, sha = load_json("data/users.json")
        users[uid]["last_seen"] = 0
        save_json("data/users.json", users, sha, f"Logout: {uid}")
        st.session_state.user_id = None
        st.rerun()

    st.divider()

    # 실시간 초대 메시지 알림
    if me.get("invite"):
        inv = me["invite"]
        st.info(f"📩 **{inv['from']}**님이 **[{inv.get('mode', '고스톱')}]** 방(`{inv['room_id']}`, 점당 {inv['point']:,}원)에 초대했습니다!")
        c1, c2 = st.columns(2)
        if c1.button("초대 수락 및 입장"):
            join_room(inv["room_id"])
        if c2.button("거절"):
            users, sha = load_json("data/users.json")
            users[uid]["invite"] = None
            save_json("data/users.json", users, sha, "Decline invite")
            st.rerun()

    left_col, right_col = st.columns([2, 1])

    with left_col:
        st.subheader("🏠 게임방 만들기")
        
        # 게임 모드 선택 (맞고 vs 고스톱)
        game_mode = st.radio(
            "게임 종류 선택",
            ["맞고", "고스톱"],
            horizontal=True,
            format_func=lambda x: "🔥 2인 맞고 (7점 스톱 / 보너스패)" if x == "맞고" else "🎴 3인 고스톱 (3점 스톱)"
        )
        max_players = 2 if game_mode == "맞고" else 3
        
        point_val = st.radio(
            "점당 금액 설정",
            [500, 1000, 5000],
            horizontal=True,
            format_func=lambda x: f"{x:,}원"
        )
        
        if st.button("방 생성하기", type="primary"):
            new_room_id = str(uuid.uuid4())[:6].upper()
            rooms, r_sha = load_json("data/rooms.json")
            rooms[new_room_id] = {
                "host": uid,
                "mode": game_mode,
                "max_players": max_players,
                "players": [uid],
                "point": point_val,
                "status": "waiting",
                "game_state": None
            }
            save_json("data/rooms.json", rooms, r_sha, f"Create {game_mode} room {new_room_id}")
            st.session_state.room_id = new_room_id
            st.rerun()

        st.divider()
        st.subheader("🚪 참여 방 코드 입력")
        input_room = st.text_input("초대받은 방 코드 입력 (예: A1B2C3)").upper()
        if st.button("방 참여하기"):
            join_room(input_room)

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
    if room_id in rooms:
        room = rooms[room_id]
        max_p = room.get("max_players", 3)
        
        if uid in room["players"]:
            st.session_state.room_id = room_id
            st.rerun()
        elif len(room["players"]) < max_p:
            room["players"].append(uid)
            save_json("data/rooms.json", rooms, r_sha, f"{uid} joined {room_id}")
            
            users, u_sha = load_json("data/users.json")
            users[uid]["invite"] = None
            save_json("data/users.json", users, u_sha, "Clear invite")
            
            st.session_state.room_id = room_id
            st.rerun()
        else:
            st.error(f"이 방은 [{room.get('mode', '고스톱')}] 방으로 정원({max_p}명)이 가득 찼습니다.")
    else:
        st.error("유효하지 않은 방 코드입니다.")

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

    mode = room.get("mode", "고스톱")
    max_p = room.get("max_players", 3)
    curr_p = len(room["players"])

    st.title(f"🎴 [{mode}] 방 코드: {rid} (점당 {room['point']:,}원)")
    st.write(f"참여 인원 ({curr_p}/{max_p}명): **{', '.join(room['players'])}** | 방장: **{room['host']}**")

    # 대기실 화면
    if room["status"] == "waiting":
        if curr_p < max_p:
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
                            "mode": mode,
                            "point": room["point"]
                        }
                        save_json("data/users.json", u_data, u_sha, f"Invite {f_id}")
                        st.toast(f"{f_id}님에게 [{mode}] 초대 메시지를 보냈습니다!")
            else:
                st.caption("현재 초대 가능한 온라인 친구가 없습니다.")
        else:
            st.success(f"✅ {mode} 정원({max_p}명)이 모두 모였습니다!")

        # 정원이 찼을 때 방장이 게임 시작 가능
        if uid == room["host"] and curr_p == max_p:
            if st.button(f"{mode} 게임 시작!", type="primary"):
                players = room["players"]
                if st.session_state.last_winner in players:
                    w_idx = players.index(st.session_state.last_winner)
                    players = players[w_idx:] + players[:w_idx]
                
                engine = GoStopEngine(players, room["point"], mode=mode)
                room["status"] = "playing"
                room["game_state"] = {
                    "mode": mode,
                    "players": players,
                    "hands": engine.hands,
                    "board": engine.board,
                    "captured": engine.captured,
                    "deck": engine.deck,
                    "turn_idx": 0
                }
                save_json("data/rooms.json", rooms, r_sha, f"Start {mode} game")
                st.rerun()
        elif curr_p < max_p:
            st.info(f"게임을 시작하려면 {max_p - curr_p}명이 더 들어와야 합니다.")

    # 게임 진행 화면
    elif room["status"] == "playing":
        gs = room["game_state"]
        current_turn_player = gs["players"][gs["turn_idx"]]
        stop_target = 7 if mode == "맞고" else 3
        st.info(f"👉 현재 차례: **{current_turn_player}** | 스톱 기준 점수: **{stop_target}점**")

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
                        gs["hands"][uid].remove(card)
                        gs["board"].append(card)
                        if gs["deck"]:
                            gs["board"].append(gs["deck"].pop())
                        gs["turn_idx"] = (gs["turn_idx"] + 1) % len(gs["players"])
                        
                        if len(gs["hands"][uid]) == 0:
                            finish_game(room, rooms, r_sha, uid)
                        else:
                            save_json("data/rooms.json", rooms, r_sha, f"{uid} played {card}")
                        st.rerun()

    if st.button("방 나가기"):
        st.session_state.room_id = None
        st.rerun()

def finish_game(room, rooms, r_sha, winner):
    mode = room.get("mode", "고스톱")
    engine = GoStopEngine(room["game_state"]["players"], room["point"], mode=mode)
    engine.captured = room["game_state"]["captured"]
    money_changes = engine.settle_money(winner)

    users, u_sha = load_json("data/users.json")
    for p_id, diff in money_changes.items():
        if p_id in users:
            users[p_id]["money"] += diff
    save_json("data/users.json", users, u_sha, f"Settle {mode}: winner {winner}")

    st.session_state.last_winner = winner
    room["status"] = "waiting"
    room["game_state"] = None
    save_json("data/rooms.json", rooms, r_sha, "Game finished")

if st.session_state.user_id is None:
    login_page()
elif st.session_state.room_id is None:
    lobby_page()
else:
    room_page()
