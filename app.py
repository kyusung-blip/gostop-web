import os
import json
import time
import uuid
import base64
import streamlit as st
import streamlit.components.v1 as components
from github_db import load_json, save_json
from game_engine import GoStopEngine

st.set_page_config(page_title="온라인 맞고 & 고스톱", layout="wide")

# 상단 여백 최소화 (모바일 최적화)
st.markdown("""
<style>
.block-container {
    padding-top: 0.7rem !important;
    padding-left: 0.5rem !important;
    padding-right: 0.5rem !important;
    max-width: 960px !important;
}
iframe {
    border: none !important;
    width: 100% !important;
}
</style>
""", unsafe_allow_html=True)

# 세션 초기화 (URL 파라미터 백업으로 새로고침 시에도 로그인/방 유지)
qp = st.query_params
if "user_id" not in st.session_state:
    st.session_state.user_id = qp.get("u", None)
if "room_id" not in st.session_state:
    st.session_state.room_id = qp.get("r", None)
if "last_winner" not in st.session_state:
    st.session_state.last_winner = None
if "last_hb_time" not in st.session_state:
    st.session_state.last_hb_time = 0
if "known_seq" not in st.session_state:
    st.session_state.known_seq = -1

CARD_TYPES = {
    "1_1": "광", "1_2": "띠", "1_3": "피", "1_4": "피",
    "2_1": "열끗", "2_2": "띠", "2_3": "피", "2_4": "피",
    "3_1": "광", "3_2": "띠", "3_3": "피", "3_4": "피",
    "4_1": "열끗", "4_2": "띠", "4_3": "피", "4_4": "피",
    "5_1": "열끗", "5_2": "띠", "5_3": "피", "5_4": "피",
    "6_1": "열끗", "6_2": "띠", "6_3": "피", "6_4": "피",
    "7_1": "열끗", "7_2": "띠", "7_3": "피", "7_4": "피",
    "8_1": "광", "8_2": "열끗", "8_3": "피", "8_4": "피",
    "9_1": "피", "9_2": "띠", "9_3": "피", "9_4": "피",
    "10_1": "열끗", "10_2": "띠", "10_3": "피", "10_4": "피",
    "11_1": "광", "11_2": "피", "11_3": "피", "11_4": "피",
    "12_1": "광", "12_2": "열끗", "12_3": "띠", "12_4": "피",
    "bonus_2": "피", "bonus_3": "피"
}

@st.cache_data
def get_all_cards_base64():
    """50장 전체 이미지를 한 번만 메모리에 캐싱해 JS 보드로 전달"""
    card_map = {}
    if os.path.exists("cards"):
        for fname in os.listdir("cards"):
            if fname.endswith(".png"):
                key = fname[:-4]
                with open(os.path.join("cards", fname), "rb") as f:
                    card_map[key] = base64.b64encode(f.read()).decode()
    return card_map

def sync_heartbeat_if_needed(uid):
    now = time.time()
    users, sha = load_json("data/users.json")
    if now - st.session_state.last_hb_time > 20:
        if uid in users:
            users[uid]["last_seen"] = now
            save_json("data/users.json", users, sha, f"Heartbeat: {uid}")
            st.session_state.last_hb_time = now
    return users

def get_month(card_str):
    return card_str.split("_")[0]

def add_to_captured(captured_dict, player, cards):
    for c in cards:
        c_type = CARD_TYPES.get(c, "피")
        captured_dict[player][c_type].append(c)

# -----------------------------------------
# 1. 로그인 & 아이디 생성 화면
# -----------------------------------------
def login_page():
    st.title("🎴 온라인 맞고 & 고스톱")
    tab_login, tab_signup = st.tabs(["🔑 로그인", "✨ 아이디 생성"])

    with tab_login:
        with st.form("login_form"):
            uid = st.text_input("아이디 (ID)").strip()
            upw = st.text_input("비밀번호 (PW)", type="password")
            submitted = st.form_submit_button("로그인", type="primary", use_container_width=True)
            
            if submitted:
                users, sha = load_json("data/users.json")
                if uid in users and users[uid]["pw"] == upw:
                    st.session_state.user_id = uid
                    st.query_params["u"] = uid
                    now = time.time()
                    users[uid]["last_seen"] = now
                    st.session_state.last_hb_time = now
                    save_json("data/users.json", users, sha, f"Login: {uid}")
                    st.rerun()
                else:
                    st.error("아이디 또는 비밀번호가 일치하지 않습니다.")

    with tab_signup:
        with st.form("signup_form"):
            new_uid = st.text_input("새 아이디 입력").strip()
            new_upw = st.text_input("새 비밀번호 입력", type="password")
            new_upw_confirm = st.text_input("비밀번호 확인", type="password")
            created = st.form_submit_button("아이디 생성 및 저장 (기본 10만 원 지급)", type="primary", use_container_width=True)

            if created:
                if not new_uid or not new_upw:
                    st.warning("아이디와 비밀번호를 모두 입력해 주세요.")
                elif new_upw != new_upw_confirm:
                    st.error("비밀번호가 서로 일치하지 않습니다.")
                else:
                    users, sha = load_json("data/users.json")
                    if new_uid in users:
                        st.error("이미 존재하는 아이디입니다. 다른 아이디를 입력해 주세요.")
                    else:
                        existing_ids = list(users.keys())
                        for ex_id in existing_ids:
                            if new_uid not in users[ex_id].get("friends", []):
                                users[ex_id].setdefault("friends", []).append(new_uid)

                        users[new_uid] = {
                            "pw": new_upw,
                            "money": 100000,
                            "friends": existing_ids,
                            "invite": None,
                            "last_seen": 0
                        }
                        save_json("data/users.json", users, sha, f"Create user: {new_uid}")
                        st.success(f"🎉 **{new_uid}** 계정이 생성되었습니다! (기본 머니 100,000원 지급 완료) 왼쪽 [로그인] 탭에서 로그인해 주세요.")

# -----------------------------------------
# 2. 로비 화면
# -----------------------------------------
@st.fragment(run_every=8)
def lobby_friends_panel(uid):
    users = sync_heartbeat_if_needed(uid)
    me = users[uid]
    now = time.time()

    if me.get("invite"):
        inv = me["invite"]
        st.info(f"📩 **{inv['from']}**님이 **[{inv.get('mode', '고스톱')}]** 방(`{inv['room_id']}`, 점당 {inv['point']:,}원)에 초대했습니다!")
        c1, c2 = st.columns(2)
        if c1.button("초대 수락 및 입장", key="acc_inv"):
            join_room(inv["room_id"])
        if c2.button("거절", key="dec_inv"):
            u_data, sha = load_json("data/users.json")
            u_data[uid]["invite"] = None
            save_json("data/users.json", u_data, sha, "Decline invite")
            st.rerun(scope="app")

    st.subheader("👥 친구 목록")
    for f_id in me.get("friends", []):
        if f_id in users:
            is_online = (now - users[f_id].get("last_seen", 0)) < 35
            status_icon = "🟢" if is_online else "⚪"
            st.write(f"{status_icon} **{f_id}** ({'접속중' if is_online else '오프라인'})")

def lobby_page():
    uid = st.session_state.user_id
    users, _ = load_json("data/users.json")
    me = users[uid]

    col1, col2, col3 = st.columns([3, 2, 1])
    col1.subheader(f"환영합니다, {uid}님!")
    col2.metric("보유 머니", f"{me['money']:,} 원")
    if col3.button("로그아웃"):
        u_data, sha = load_json("data/users.json")
        u_data[uid]["last_seen"] = 0
        save_json("data/users.json", u_data, sha, f"Logout: {uid}")
        st.session_state.user_id = None
        st.query_params.clear()
        st.rerun()

    st.divider()
    left_col, right_col = st.columns([2, 1])

    with left_col:
        st.subheader("🏠 게임방 만들기")
        game_mode = st.radio(
            "게임 종류 선택",
            ["맞고", "고스톱"],
            horizontal=True,
            format_func=lambda x: "🔥 2인 맞고 (7점 스톱 / 보너스패)" if x == "맞고" else "🎴 3인 고스톱 (3점 스톱)"
        )
        max_players = 2 if game_mode == "맞고" else 3
        point_val = st.radio("점당 금액 설정", [500, 1000, 5000], horizontal=True, format_func=lambda x: f"{x:,}원")
        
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
            st.query_params["r"] = new_room_id
            st.rerun()

        st.divider()
        st.subheader("🚪 참여 방 코드 입력")
        input_room = st.text_input("초대받은 방 코드 입력 (예: A1B2C3)").upper()
        if st.button("방 참여하기"):
            join_room(input_room)

    with right_col:
        lobby_friends_panel(uid)

def join_room(room_id):
    uid = st.session_state.user_id
    rooms, r_sha = load_json("data/rooms.json")
    if room_id in rooms:
        room = rooms[room_id]
        max_p = room.get("max_players", 3)
        if uid in room["players"]:
            st.session_state.room_id = room_id
            st.query_params["r"] = room_id
            st.rerun(scope="app")
        elif len(room["players"]) < max_p:
            room["players"].append(uid)
            save_json("data/rooms.json", rooms, r_sha, f"{uid} joined {room_id}")
            
            users, u_sha = load_json("data/users.json")
            users[uid]["invite"] = None
            save_json("data/users.json", users, u_sha, "Clear invite")
            
            st.session_state.room_id = room_id
            st.query_params["r"] = room_id
            st.rerun(scope="app")
        else:
            st.error(f"이 방은 [{room.get('mode', '고스톱')}] 방으로 정원({max_p}명)이 가득 찼습니다.")
    else:
        st.error("유효하지 않은 방 코드입니다.")

# -----------------------------------------
# 3-A. 대기실 패널
# -----------------------------------------
@st.fragment(run_every=4)
def waiting_room_people_panel(uid, rid):
    users = sync_heartbeat_if_needed(uid)
    rooms, r_sha = load_json("data/rooms.json")
    room = rooms.get(rid)
    now = time.time()

    if not room:
        st.session_state.room_id = None
        if "r" in st.query_params:
            del st.query_params["r"]
        st.rerun(scope="app")

    if room["status"] == "playing":
        st.rerun(scope="app")

    mode = room.get("mode", "고스톱")
    max_p = room.get("max_players", 3)
    curr_p = len(room["players"])

    st.info(f"👥 현재 참여 인원 ({curr_p}/{max_p}명): **{', '.join(room['players'])}** | 방장: **{room['host']}**")

    if curr_p < max_p:
        st.subheader("📨 온라인 친구 초대하기")
        online_friends = [
            f for f in users[uid].get("friends", [])
            if f in users and (now - users[f].get("last_seen", 0)) < 35 and f not in room["players"]
        ]
        if online_friends:
            for f_id in online_friends:
                c1, c2 = st.columns([2, 1])
                c1.write(f"🟢 **{f_id}** (접속중)")
                if c2.button("초대 메시지 보내기", key=f"inv_{f_id}"):
                    u_data, u_sha = load_json("data/users.json")
                    u_data[f_id]["invite"] = {
                        "from": uid,
                        "room_id": rid,
                        "mode": mode,
                        "point": room["point"]
                    }
                    save_json("data/users.json", u_data, u_sha, f"Invite {f_id}")
                    st.toast(f"{f_id}님에게 초대 메시지를 보냈습니다!")
        else:
            st.caption("현재 초대 가능한 온라인 친구가 없습니다.")
    else:
        st.success(f"✅ {mode} 정원({max_p}명)이 모두 모였습니다!")
        if uid == room["host"]:
            if st.button(f"🔥 {mode} 게임 시작!", type="primary"):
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
                    "go_count": engine.go_count,
                    "turn_idx": 0,
                    "move_seq": 0,
                    "pending_choice": None,
                    "last_action": None
                }
                save_json("data/rooms.json", rooms, r_sha, f"Start {mode} game")
                st.rerun(scope="app")
        else:
            st.write("방장이 게임을 시작하기를 기다리는 중입니다...")

# -----------------------------------------
# 3-B. 무깜빡임 HTML/JS 게임보드 브릿지 + 백그라운드 감시기
# -----------------------------------------
@st.fragment(run_every=2.5)
def sync_watcher(uid, rid, is_my_turn):
    # 내 차례일 때는 전혀 폴링하지 않음 (깜빡임 0%)
    if is_my_turn:
        return

    rooms, _ = load_json("data/rooms.json")
    room = rooms.get(rid)
    if not room or room["status"] != "playing":
        st.rerun(scope="app")

    server_seq = room["game_state"].get("move_seq", 0)
    if server_seq != st.session_state.known_seq:
        st.session_state.known_seq = server_seq
        st.rerun(scope="app")

def render_html_js_game_board(uid, rid, room):
    """순수 HTML/CSS/JS로 구동되는 무깜빡임 고스톱/맞고 테이블"""
    gs = room["game_state"]
    mode = room.get("mode", "고스톱")
    players = gs["players"]
    current_turn_player = players[gs["turn_idx"]]
    is_my_turn = (current_turn_player == uid)
    stop_target = 7 if mode == "맞고" else 3
    pending = gs.get("pending_choice")

    temp_engine = GoStopEngine(players, room["point"], mode=mode)
    temp_engine.captured = gs["captured"]
    temp_engine.go_count = gs.get("go_count", {p: 0 for p in players})

    scores = {p: temp_engine.calculate_score(p) for p in players}
    my_idx = players.index(uid)
    opponents = players[my_idx + 1:] + players[:my_idx]

    # JS로 넘길 상태 데이터 패키징
    payload = {
        "uid": uid,
        "mode": mode,
        "players": players,
        "opponents": opponents,
        "currentTurn": current_turn_player,
        "isMyTurn": is_my_turn,
        "stopTarget": stop_target,
        "scores": scores,
        "goCount": gs.get("go_count", {p: 0 for p in players}),
        "myHand": gs["hands"][uid],
        "oppHandCounts": {o: len(gs["hands"][o]) for o in opponents},
        "board": gs["board"],
        "deckCount": len(gs["deck"]),
        "captured": gs["captured"],
        "pending": pending if (pending and pending["player"] == uid) else None,
        "lastAction": gs.get("last_action"),
        "canGoStop": bool(is_my_turn and not pending and scores[uid] >= stop_target),
        "cardsB64": get_all_cards_base64()
    }

    payload_json = json.dumps(payload, ensure_ascii=False)

    html_code = f"""
    <!DOCTYPE html>
    <html>
    <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <style>
        * {{ box-sizing: border-box; user-select: none; -webkit-tap-highlight-color: transparent; }}
        body {{
            margin: 0;
            padding: 4px;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: transparent;
            color: #fff;
            overflow-x: hidden;
        }}
        /* 턴 안내 배너 */
        #turn-banner {{
            padding: 8px 12px;
            border-radius: 8px;
            font-size: 13px;
            font-weight: bold;
            margin-bottom: 6px;
            text-align: center;
        }}
        .turn-me {{ background: #1B5E20; border: 2px solid #FFD54F; color: #FFF9C4; }}
        .turn-opp {{ background: #263238; border: 1px solid #546E7A; color: #CFD8DC; }}

        /* 고/스톱 선택 바 */
        #gostop-bar {{
            display: none;
            background: rgba(183, 28, 28, 0.95);
            border: 2px solid #FFD54F;
            border-radius: 10px;
            padding: 10px;
            margin-bottom: 8px;
            text-align: center;
        }}
        .gs-btns {{ display: flex; gap: 10px; justify-content: center; margin-top: 8px; }}
        .btn-go {{
            flex: 1; padding: 10px; border: none; border-radius: 8px;
            background: #FFD54F; color: #000; font-weight: 900; font-size: 15px; cursor: pointer;
        }}
        .btn-stop {{
            flex: 1; padding: 10px; border: none; border-radius: 8px;
            background: #FFFFFF; color: #B71C1C; font-weight: 900; font-size: 15px; cursor: pointer;
        }}

        /* 플레이어 구역 (상대편 / 내 먹은 패) */
        .opp-grid-3p {{ display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }}
        .player-box {{
            background: rgba(0, 28, 12, 0.82);
            border: 1px solid rgba(255,255,255,0.25);
            border-radius: 10px;
            padding: 8px;
            margin-bottom: 6px;
        }}
        .player-box.active-turn {{
            border: 2.5px solid #FFD54F;
            background: rgba(0, 48, 22, 0.92);
        }}
        .p-header {{ font-size: 13px; font-weight: bold; display: flex; justify-content: space-between; align-items: center; }}
        .turn-pill {{ background: #FFD54F; color: #000; padding: 1px 6px; border-radius: 4px; font-size: 11px; }}
        .hand-backs {{ margin-top: 4px; font-size: 11px; color: #C8E6C9; }}
        .back-mini {{
            display: inline-block; width: 10px; height: 15px; background: #B71C1C;
            border: 1px solid #fff; border-radius: 2px; margin-right: 2px; vertical-align: middle;
        }}

        /* 먹은 패 4칸 ([광 / 띠 / 끗 / 피]) */
        .cap-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 4px; margin-top: 6px; }}
        .cap-col {{ background: rgba(0,0,0,0.3); border-radius: 6px; padding: 4px; min-height: 56px; }}
        .cap-label {{ font-size: 10px; color: #A5D6A7; font-weight: bold; margin-bottom: 3px; }}
        .cap-cards {{ display: flex; flex-wrap: wrap; align-items: center; }}
        .cap-cards img {{
            width: 28px; height: 42px; border-radius: 3px; border: 1px solid #111;
            box-shadow: 1px 1px 3px rgba(0,0,0,0.6);
        }}

        /* 중앙 녹색 화투 장판 */
        #center-mat {{
            position: relative;
            background: radial-gradient(circle, #1B5E20 0%, #0D3B14 100%);
            border: 5px solid #4E342E;
            border-radius: 14px;
            padding: 10px;
            box-shadow: inset 0 0 20px rgba(0,0,0,0.8);
            margin-bottom: 6px;
            min-height: 115px;
        }}
        .mat-top {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; font-size: 12px; }}
        .deck-badge {{ background: #B71C1C; border: 1px solid #FFD54F; padding: 2px 8px; border-radius: 5px; font-weight: bold; }}
        #board-cards {{ display: flex; flex-wrap: wrap; justify-content: center; align-items: center; gap: 5px; min-height: 72px; }}
        #board-cards img {{
            width: 46px; height: 69px; border-radius: 4px; border: 1px solid #111;
            box-shadow: 1px 2px 5px rgba(0,0,0,0.6);
        }}

        /* 0.8초 타격 후 주인 방향 회수 애니메이션 */
        #action-stage {{
            position: absolute;
            top: 50%; left: 50%;
            transform: translate(-50%, -50%);
            z-index: 20;
            pointer-events: none;
            text-align: center;
        }}
        .pair-wrap {{ position: relative; width: 68px; height: 78px; display: inline-block; margin: 0 4px; }}
        .pair-wrap img.b-card {{
            position: absolute; left: 0; top: 6px; width: 46px; height: 69px;
            border-radius: 4px; border: 1px solid #111; box-shadow: 2px 2px 6px rgba(0,0,0,0.7);
        }}
        .pair-wrap img.p-card {{
            position: absolute; left: 16px; top: 0; width: 46px; height: 69px;
            border-radius: 4px; border: 2px solid #FFD54F; box-shadow: 3px 4px 10px rgba(0,0,0,0.9);
        }}
        @keyframes flyDown {{
            0% {{ transform: scale(1.35) translateY(-20px); opacity: 0.3; }}
            35% {{ transform: scale(1.0) translateY(0); opacity: 1; }}
            55% {{ transform: scale(1.03) translateY(0); opacity: 1; }}
            100% {{ transform: scale(0.4) translateY(120px); opacity: 0; }}
        }}
        @keyframes flyUp {{
            0% {{ transform: scale(1.35) translateY(20px); opacity: 0.3; }}
            35% {{ transform: scale(1.0) translateY(0); opacity: 1; }}
            55% {{ transform: scale(1.03) translateY(0); opacity: 1; }}
            100% {{ transform: scale(0.4) translateY(-120px); opacity: 0; }}
        }}
        @keyframes flyLeft {{
            0% {{ transform: scale(1.35); opacity: 0.3; }}
            35% {{ transform: scale(1.0) translate(0,0); opacity: 1; }}
            55% {{ transform: scale(1.03) translate(0,0); opacity: 1; }}
            100% {{ transform: scale(0.4) translate(-130px, -40px); opacity: 0; }}
        }}
        @keyframes flyRight {{
            0% {{ transform: scale(1.35); opacity: 0.3; }}
            35% {{ transform: scale(1.0) translate(0,0); opacity: 1; }}
            55% {{ transform: scale(1.03) translate(0,0); opacity: 1; }}
            100% {{ transform: scale(0.4) translate(130px, -40px); opacity: 0; }}
        }}
        .anim-me {{ animation: flyDown 0.8s cubic-bezier(0.25, 1, 0.5, 1) forwards; }}
        .anim-top {{ animation: flyUp 0.8s cubic-bezier(0.25, 1, 0.5, 1) forwards; }}
        .anim-left {{ animation: flyLeft 0.8s cubic-bezier(0.25, 1, 0.5, 1) forwards; }}
        .anim-right {{ animation: flyRight 0.8s cubic-bezier(0.25, 1, 0.5, 1) forwards; }}

        /* 내 손패 5열 x 2줄 직접 터치 그리드 */
        #my-hand-title {{ font-size: 13px; font-weight: bold; color: #E8F5E9; margin: 4px 0; }}
        #my-hand-grid {{
            display: grid;
            grid-template-columns: repeat(5, 1fr);
            gap: 6px;
            max-width: 420px;
            margin: 0 auto;
        }}
        .hand-card {{
            width: 100%;
            aspect-ratio: 2 / 3;
            border-radius: 6px;
            transition: transform 0.12s ease;
            cursor: pointer;
            box-shadow: 0 3px 6px rgba(0,0,0,0.5);
        }}
        .hand-card.playable {{ border: 2px solid #FFD54F; }}
        .hand-card.playable:active, .hand-card.playable:hover {{
            transform: translateY(-7px) scale(1.05);
            border-color: #FF5252;
        }}
        .hand-card.disabled {{ border: 1px solid #444; opacity: 0.72; cursor: default; }}

        /* 2장 매칭 선택 중앙 모달 팝업 */
        #choice-modal {{
            display: none;
            position: fixed;
            top: 0; left: 0; width: 100%; height: 100%;
            background: rgba(0, 0, 0, 0.78);
            z-index: 100;
            justify-content: center;
            align-items: center;
        }}
        .modal-card {{
            background: #1B5E20;
            border: 3px solid #FFD54F;
            border-radius: 14px;
            padding: 16px;
            width: 88%;
            max-width: 340px;
            text-align: center;
            box-shadow: 0 10px 25px rgba(0,0,0,0.8);
        }}
        .modal-options {{ display: flex; justify-content: center; gap: 16px; margin-top: 12px; }}
        .modal-opt-btn {{
            background: none; border: 2px solid #FFD54F; border-radius: 8px; padding: 4px;
            cursor: pointer; transition: transform 0.12s;
        }}
        .modal-opt-btn:active, .modal-opt-btn:hover {{ transform: scale(1.06); border-color: #FF5252; }}
        .modal-opt-btn img {{ width: 76px; height: 114px; border-radius: 5px; display: block; }}
    </style>
    </head>
    <body>
        <div id="turn-banner"></div>

        <div id="gostop-bar">
            <div id="gostop-text" style="font-weight:bold; font-size:14px;"></div>
            <div class="gs-btns">
                <button class="btn-go" onclick="sendAction('go', '')">🔥 고 (GO!)</button>
                <button class="btn-stop" onclick="sendAction('stop', '')">🛑 스톱 (STOP)</button>
            </div>
        </div>

        <!-- 구역 1: 상대편 패 -->
        <div id="zone-opponent"></div>

        <!-- 구역 2: 바닥 장판 -->
        <div id="center-mat">
            <div class="mat-top">
                <span>🌿 바닥 장판</span>
                <span class="deck-badge" id="deck-count"></span>
            </div>
            <div id="action-stage"></div>
            <div id="board-cards"></div>
        </div>

        <!-- 구역 3: 내 먹은 패 -->
        <div id="zone-my-captured"></div>

        <!-- 구역 4: 내 손패 -->
        <div id="my-hand-title">🃏 내 손패 (터치해서 내기)</div>
        <div id="my-hand-grid"></div>

        <!-- 2장 매칭 선택 중앙 모달 팝업 -->
        <div id="choice-modal">
            <div class="modal-card">
                <div style="font-size:15px; font-weight:bold; color:#FFD54F;">🎯 가져올 패 선택</div>
                <div style="font-size:12px; color:#E8F5E9; margin-top:4px;">바닥에 같은 월 패가 2장 있습니다. 터치하세요!</div>
                <div class="modal-options" id="modal-options"></div>
            </div>
        </div>

        <script>
            const DATA = {payload_json};
            let actionLocked = false;

            function imgSrc(cardId) {{
                return "data:image/png;base64," + (DATA.cardsB64[cardId] || "");
            }}

            function renderCapturedBox(playerId, labelTitle, isTurn, showBacks, handCount) {{
                const cap = DATA.captured[playerId] || {{}};
                const score = DATA.scores[playerId] || 0;
                const goCnt = DATA.goCount[playerId] || 0;
                const goTxt = goCnt > 0 ? ` (${{goCnt}}고)` : "";
                const turnBadge = isTurn ? `<span class="turn-pill">차례</span>` : "";
                
                let backsHtml = "";
                if (showBacks && handCount > 0) {{
                    let minis = "";
                    for (let i = 0; i < handCount; i++) minis += `<span class="back-mini"></span>`;
                    backsHtml = `<div class="hand-backs">남은 패: ${{minis}} (${{handCount}}장)</div>`;
                }}

                const order = [["광", "광"], ["띠", "띠"], ["끗", "열끗"], ["피", "피"]];
                let colsHtml = "";
                for (const [label, key] of order) {{
                    const list = cap[key] || [];
                    let imgs = "";
                    list.forEach((c, idx) => {{
                        const ml = idx > 0 ? "-14px" : "0px";
                        imgs += `<img src="${{imgSrc(c)}}" style="margin-left:${{ml}};">`;
                    }});
                    if (!imgs) imgs = `<span style="color:rgba(255,255,255,0.3); font-size:11px;">-</span>`;
                    colsHtml += `
                        <div class="cap-col">
                            <div class="cap-label">${{label}} (${{list.length}})</div>
                            <div class="cap-cards">${{imgs}}</div>
                        </div>`;
                }}

                return `
                    <div class="player-box ${{isTurn ? 'active-turn' : ''}}">
                        <div class="p-header">
                            <span>${{labelTitle}} | ${{score}}점${{goTxt}}</span>
                            ${{turnBadge}}
                        </div>
                        ${{backsHtml}}
                        <div class="cap-grid">${{colsHtml}}</div>
                    </div>`;
            }}

            // 1. 상단 배너 & 고스톱 바
            const banner = document.getElementById("turn-banner");
            if (DATA.isMyTurn) {{
                banner.className = "turn-me";
                banner.innerText = `👉 당신의 차례입니다! 아래 화투패를 직접 터치하세요. (스톱 기준: ${{DATA.stopTarget}}점)`;
            }} else {{
                banner.className = "turn-opp";
                banner.innerText = `⏳ ${{DATA.currentTurn}}님의 차례입니다... (스톱 기준: ${{DATA.stopTarget}}점)`;
            }}

            if (DATA.canGoStop) {{
                document.getElementById("gostop-bar").style.display = "block";
                document.getElementById("gostop-text").innerText = `🎉 현재 ${{DATA.scores[DATA.uid]}}점! 고(GO) 또는 스톱(STOP)을 선택하세요!`;
            }}

            // 2. 상대편 구역 렌더링
            const oppZone = document.getElementById("zone-opponent");
            if (DATA.mode === "맞고" || DATA.opponents.length === 1) {{
                const opp = DATA.opponents[0];
                oppZone.innerHTML = renderCapturedBox(opp, `👤 상대: ${{opp}}`, DATA.currentTurn === opp, true, DATA.oppHandCounts[opp]);
            }} else {{
                const lOpp = DATA.opponents[0], rOpp = DATA.opponents[1];
                oppZone.innerHTML = `<div class="opp-grid-3p">
                    ${{renderCapturedBox(lOpp, `👈 ${{lOpp}}`, DATA.currentTurn === lOpp, true, DATA.oppHandCounts[lOpp])}}
                    ${{renderCapturedBox(rOpp, `👉 ${{rOpp}}`, DATA.currentTurn === rOpp, true, DATA.oppHandCounts[rOpp])}}
                </div>`;
            }}

            // 3. 바닥 장판 & 0.8초 타격/회수 애니메이션 렌더링
            document.getElementById("deck-count").innerText = `🎴 덱: ${{DATA.deckCount}}장`;
            const boardDiv = document.getElementById("board-cards");
            boardDiv.innerHTML = DATA.board.length
                ? DATA.board.map(c => `<img src="${{imgSrc(c)}}">`).join("")
                : `<div style="color:#C8E6C9; font-size:12px;">바닥 패가 비었습니다!</div>`;

            const act = DATA.lastAction;
            if (act && (Date.now() / 1000 - act.ts) <= 2.5 && act.pairs && act.pairs.length > 0) {{
                let animClass = "anim-me";
                if (act.actor !== DATA.uid) {{
                    if (DATA.opponents.length === 1) animClass = "anim-top";
                    else if (act.actor === DATA.opponents[0]) animClass = "anim-left";
                    else animClass = "anim-right";
                }}
                const stage = document.getElementById("action-stage");
                stage.innerHTML = act.pairs.map(p => `
                    <div class="pair-wrap ${{animClass}}">
                        <img class="b-card" src="${{imgSrc(p[0])}}">
                        <img class="p-card" src="${{imgSrc(p[1])}}">
                    </div>
                `).join("");
                setTimeout(() => {{ stage.innerHTML = ""; }}, 820);
            }}

            // 4. 내 먹은 패 구역 렌더링
            document.getElementById("zone-my-captured").innerHTML =
                renderCapturedBox(DATA.captured[DATA.uid] ? DATA.uid : DATA.uid, `🙋‍♂️ 나 (${{DATA.uid}})`, DATA.isMyTurn, false, 0);

            // 5. 내 손패 5x2 그리드 렌더링 (터치 즉시 반응)
            const handGrid = document.getElementById("my-hand-grid");
            const canPlay = DATA.isMyTurn && !DATA.pending;
            handGrid.innerHTML = DATA.myHand.map(c => `
                <img class="hand-card ${{canPlay ? 'playable' : 'disabled'}}"
                     src="${{imgSrc(c)}}"
                     onclick="onCardClick('${{c}}')">
            `).join("");

            // 6. 2장 매칭 선택 팝업 표시
            if (DATA.pending) {{
                const modal = document.getElementById("choice-modal");
                const optsDiv = document.getElementById("modal-options");
                modal.style.display = "flex";
                optsDiv.innerHTML = DATA.pending.options.map(opt => `
                    <button class="modal-opt-btn" onclick="sendAction('choose', '${{opt}}')">
                        <img src="${{imgSrc(opt)}}">
                    </button>
                `).join("");
            }}

            // 액션 전송 (Streamlit 상위 창으로 전달)
            function onCardClick(cardId) {{
                if (!canPlay || actionLocked) return;
                actionLocked = true;
                // 손패에서 즉시 시각적으로 숨겨 반응속도 극대화
                event.target.style.opacity = "0.2";
                event.target.style.transform = "translateY(-20px)";
                sendAction("play", cardId);
            }}

            function sendAction(type, val) {{
                const url = new URL(window.parent.location.href);
                url.searchParams.set("act", type);
                url.searchParams.set("val", val);
                url.searchParams.set("t", Date.now());
                window.parent.location.href = url.toString();
            }}
        </script>
    </body>
    </html>
    """

    # iframe 높이를 화면 구성에 맞춰 자동 계산
    board_height = 660 if mode == "맞고" else 690
    components.html(html_code, height=board_height, scrolling=False)

def active_game_table(uid, rid):
    rooms, r_sha = load_json("data/rooms.json")
    room = rooms.get(rid)
    if not room or room["status"] != "playing":
        st.rerun()

    gs = room["game_state"]
    mode = room.get("mode", "고스톱")
    players = gs["players"]
    current_turn_player = players[gs["turn_idx"]]
    is_my_turn = (current_turn_player == uid)
    current_seq = gs.get("move_seq", 0)
    st.session_state.known_seq = current_seq
    pending = gs.get("pending_choice")

    # JS 게임판에서 보낸 터치 액션 수신 처리 (로그인/방 파라미터는 유지되므로 절대 튕기지 않음!)
    act_type = st.query_params.get("act")
    act_val = st.query_params.get("val", "")
    if act_type:
        for k in ["act", "val", "t"]:
            if k in st.query_params:
                del st.query_params[k]

        temp_engine = GoStopEngine(players, room["point"], mode=mode)
        temp_engine.captured = gs["captured"]
        temp_engine.go_count = gs.get("go_count", {p: 0 for p in players})

        if act_type == "play" and is_my_turn and not pending and act_val in gs["hands"][uid]:
            start_play_card(gs, uid, act_val)
            gs["move_seq"] = current_seq + 1
            if not gs.get("pending_choice") and all(len(h) == 0 for h in gs["hands"].values()):
                best_player = max(players, key=lambda p: temp_engine.calculate_score(p))
                finish_game(room, rooms, r_sha, best_player)
            else:
                save_json("data/rooms.json", rooms, r_sha, f"{uid} played {act_val}")
            st.rerun()

        elif act_type == "choose" and pending and pending["player"] == uid and act_val in pending["options"]:
            resolve_pending_choice(gs, uid, act_val)
            gs["move_seq"] = current_seq + 1
            if not gs.get("pending_choice") and all(len(h) == 0 for h in gs["hands"].values()):
                best_player = max(players, key=lambda p: temp_engine.calculate_score(p))
                finish_game(room, rooms, r_sha, best_player)
            else:
                save_json("data/rooms.json", rooms, r_sha, f"{uid} chose {act_val}")
            st.rerun()

        elif act_type == "go" and is_my_turn and not pending:
            gs["go_count"][uid] = gs.get("go_count", {}).get(uid, 0) + 1
            gs["turn_idx"] = (gs["turn_idx"] + 1) % len(players)
            gs["move_seq"] = current_seq + 1
            gs["last_action"] = {"actor": uid, "pairs": [], "msg": f"{gs['go_count'][uid]}고(GO)를 외쳤습니다!", "ts": time.time()}
            save_json("data/rooms.json", rooms, r_sha, f"{uid} called GO")
            st.rerun()

        elif act_type == "stop" and is_my_turn and not pending:
            finish_game(room, rooms, r_sha, uid)
            st.rerun()

    # 백그라운드 무깜빡임 감시기 실행 (상대 차례일 때만 작동)
    sync_watcher(uid, rid, is_my_turn)

    # HTML/JS 게임보드 렌더링
    render_html_js_game_board(uid, rid, room)

# -----------------------------------------
# 턴 진행 및 2장 이상 바닥패 선택 로직
# -----------------------------------------
def start_play_card(gs, uid, played_card):
    gs["hands"][uid].remove(played_card)
    gs["last_action"] = {"actor": uid, "pairs": [], "msg": "", "ts": time.time()}

    if played_card.startswith("bonus"):
        add_to_captured(gs["captured"], uid, [played_card])
        if gs["deck"]:
            gs["hands"][uid].append(gs["deck"].pop())
        gs["last_action"]["msg"] = "보너스 쌍피를 획득하고 패를 1장 보충했습니다!"
        return

    p_month = get_month(played_card)
    matched = [c for c in gs["board"] if get_month(c) == p_month]

    if len(matched) == 0:
        gs["board"].append(played_card)
        gs["last_action"]["msg"] = f"{p_month}월 패를 바닥에 내려놓았습니다."
        draw_from_deck_step(gs, uid)
    elif len(matched) == 1:
        target = matched[0]
        gs["board"].remove(target)
        add_to_captured(gs["captured"], uid, [played_card, target])
        gs["last_action"]["pairs"].append((target, played_card))
        gs["last_action"]["msg"] = f"{p_month}월 패를 쳤습니다!"
        draw_from_deck_step(gs, uid)
    elif len(matched) == 2:
        gs["pending_choice"] = {
            "stage": "hand",
            "player": uid,
            "played_card": played_card,
            "options": matched
        }
        gs["last_action"]["msg"] = f"{p_month}월 바닥패 2장 중 선택 대기 중..."
    else:
        for t in matched:
            gs["board"].remove(t)
        add_to_captured(gs["captured"], uid, [played_card] + matched)
        gs["last_action"]["pairs"].append((matched[0], played_card))
        gs["last_action"]["msg"] = f"🔥 {p_month}월 4장 싹쓸이!"
        draw_from_deck_step(gs, uid)

def draw_from_deck_step(gs, uid):
    if not gs["deck"]:
        gs["turn_idx"] = (gs["turn_idx"] + 1) % len(gs["players"])
        return

    drawn = gs["deck"].pop()
    if drawn.startswith("bonus"):
        add_to_captured(gs["captured"], uid, [drawn])
        gs["last_action"]["msg"] += " + 덱에서 보너스 패 획득!"
        gs["turn_idx"] = (gs["turn_idx"] + 1) % len(gs["players"])
        return

    d_month = get_month(drawn)
    matched = [c for c in gs["board"] if get_month(c) == d_month]

    if len(matched) == 0:
        gs["board"].append(drawn)
        gs["turn_idx"] = (gs["turn_idx"] + 1) % len(gs["players"])
    elif len(matched) == 1:
        target = matched[0]
        gs["board"].remove(target)
        add_to_captured(gs["captured"], uid, [drawn, target])
        gs["last_action"]["pairs"].append((target, drawn))
        gs["last_action"]["msg"] += f" + 덱에서도 {d_month}월 획득!"
        gs["turn_idx"] = (gs["turn_idx"] + 1) % len(gs["players"])
    elif len(matched) == 2:
        gs["pending_choice"] = {
            "stage": "deck",
            "player": uid,
            "played_card": drawn,
            "options": matched
        }
    else:
        for t in matched:
            gs["board"].remove(t)
        add_to_captured(gs["captured"], uid, [drawn] + matched)
        gs["last_action"]["pairs"].append((matched[0], drawn))
        gs["turn_idx"] = (gs["turn_idx"] + 1) % len(gs["players"])

def resolve_pending_choice(gs, uid, chosen_board_card):
    pending = gs["pending_choice"]
    played_card = pending["played_card"]
    stage = pending["stage"]
    gs["pending_choice"] = None

    gs["board"].remove(chosen_board_card)
    add_to_captured(gs["captured"], uid, [played_card, chosen_board_card])
    
    if not gs.get("last_action"):
        gs["last_action"] = {"actor": uid, "pairs": [], "msg": "", "ts": time.time()}
    gs["last_action"]["pairs"].append((chosen_board_card, played_card))
    gs["last_action"]["msg"] = f"{get_month(played_card)}월 패를 선택해 먹었습니다!"
    gs["last_action"]["ts"] = time.time()

    if stage == "hand":
        draw_from_deck_step(gs, uid)
    else:
        gs["turn_idx"] = (gs["turn_idx"] + 1) % len(gs["players"])

# -----------------------------------------
# 3. 방 메인 프레임 & 퇴장 처리
# -----------------------------------------
def room_page():
    uid = st.session_state.user_id
    rid = st.session_state.room_id
    rooms, _ = load_json("data/rooms.json")
    room = rooms.get(rid)

    if not room:
        st.session_state.room_id = None
        if "r" in st.query_params:
            del st.query_params["r"]
        st.warning("방장이 나가서 방이 종료되었습니다.")
        time.sleep(1.5)
        st.rerun()

    mode = room.get("mode", "고스톱")
    top_c1, top_c2 = st.columns([5, 1])
    top_c1.subheader(f"🎴 [{mode}] 방: {rid} ({room['point']:,}원)")
    if top_c2.button("🚪 나가기"):
        leave_room(uid, rid)
        st.rerun()

    if room["status"] == "waiting":
        st.session_state.known_seq = -1
        waiting_room_people_panel(uid, rid)
    elif room["status"] == "playing":
        active_game_table(uid, rid)

def leave_room(uid, rid):
    rooms, r_sha = load_json("data/rooms.json")
    if rid in rooms:
        room = rooms[rid]
        if room["host"] == uid or len(room["players"]) <= 1:
            del rooms[rid]
            save_json("data/rooms.json", rooms, r_sha, f"Room {rid} closed by host {uid}")
        else:
            if uid in room["players"]:
                room["players"].remove(uid)
            room["status"] = "waiting"
            room["game_state"] = None
            save_json("data/rooms.json", rooms, r_sha, f"{uid} left room {rid}")
    st.session_state.room_id = None
    if "r" in st.query_params:
        del st.query_params["r"]

def finish_game(room, rooms, r_sha, winner):
    mode = room.get("mode", "고스톱")
    engine = GoStopEngine(room["game_state"]["players"], room["point"], mode=mode)
    engine.captured = room["game_state"]["captured"]
    engine.go_count = room["game_state"].get("go_count", {p: 0 for p in room["game_state"]["players"]})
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
