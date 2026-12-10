import os
import time
import uuid
import base64
import streamlit as st
from github_db import load_json, save_json
from game_engine import GoStopEngine

st.set_page_config(page_title="온라인 맞고 & 고스톱", layout="wide")

# 모바일 여백 축소 + 0.8초 카드 타격/이동 애니메이션 + 손패 5열 가로 고정 CSS
st.markdown("""
<style>
/* 1. 내가 먹었을 때: 부딪힌 후 아래쪽(나)으로 날아가며 사라짐 */
@keyframes hitAndFlyDown {
    0% { transform: scale(1.35) translateY(-18px) rotate(-6deg); opacity: 0.4; }
    35% { transform: scale(1.0) translateY(0px) rotate(0deg); opacity: 1; }
    50% { transform: scale(1.04) translateY(0px); opacity: 1; }
    100% { transform: scale(0.45) translateY(115px); opacity: 0; }
}
/* 2. 맞고 상대(위쪽)가 먹었을 때: 부딪힌 후 위쪽으로 날아가며 사라짐 */
@keyframes hitAndFlyUp {
    0% { transform: scale(1.35) translateY(18px) rotate(6deg); opacity: 0.4; }
    35% { transform: scale(1.0) translateY(0px) rotate(0deg); opacity: 1; }
    50% { transform: scale(1.04) translateY(0px); opacity: 1; }
    100% { transform: scale(0.45) translateY(-115px); opacity: 0; }
}
/* 3. 고스톱 좌측 상대가 먹었을 때: 부딪힌 후 왼쪽으로 날아가며 사라짐 */
@keyframes hitAndFlyLeft {
    0% { transform: scale(1.35) translateY(-15px); opacity: 0.4; }
    35% { transform: scale(1.0) translate(0, 0); opacity: 1; }
    50% { transform: scale(1.04) translate(0, 0); opacity: 1; }
    100% { transform: scale(0.45) translate(-130px, -25px); opacity: 0; }
}
/* 4. 고스톱 우측 상대가 먹었을 때: 부딪힌 후 오른쪽으로 날아가며 사라짐 */
@keyframes hitAndFlyRight {
    0% { transform: scale(1.35) translateY(-15px); opacity: 0.4; }
    35% { transform: scale(1.0) translate(0, 0); opacity: 1; }
    50% { transform: scale(1.04) translate(0, 0); opacity: 1; }
    100% { transform: scale(0.45) translate(130px, -25px); opacity: 0; }
}

.fly-me { animation: hitAndFlyDown 0.8s cubic-bezier(0.25, 1, 0.5, 1) forwards; }
.fly-opp-top { animation: hitAndFlyUp 0.8s cubic-bezier(0.25, 1, 0.5, 1) forwards; }
.fly-opp-left { animation: hitAndFlyLeft 0.8s cubic-bezier(0.25, 1, 0.5, 1) forwards; }
.fly-opp-right { animation: hitAndFlyRight 0.8s cubic-bezier(0.25, 1, 0.5, 1) forwards; }

@media (max-width: 768px) {
    .block-container {
        padding-top: 0.6rem !important;
        padding-left: 0.4rem !important;
        padding-right: 0.4rem !important;
    }
}

/* 모바일/PC 모두 손패 5열 가로 정렬을 절대 깨뜨리지 않는 CSS */
div[data-testid="stHorizontalBlock"]:has(.hand-slot-marker) {
    display: flex !important;
    flex-direction: row !important;
    flex-wrap: nowrap !important;
    gap: 5px !important;
    max-width: 440px !important;
    margin: 0 auto !important;
}
div[data-testid="stHorizontalBlock"]:has(.hand-slot-marker) > div[data-testid="stColumn"],
div[data-testid="stHorizontalBlock"]:has(.hand-slot-marker) > div[data-testid="column"] {
    width: 20% !important;
    flex: 1 1 20% !important;
    min-width: 0 !important;
}

/* 카드 이미지 바로 아래 붙는 컴팩트 터치 버튼 */
div[data-testid="stHorizontalBlock"]:has(.hand-slot-marker) button {
    padding: 0px !important;
    min-height: 24px !important;
    height: 24px !important;
    font-size: 11px !important;
    font-weight: bold !important;
    border-radius: 5px !important;
    background-color: #FFD54F !important;
    color: #111111 !important;
    border: none !important;
    margin-top: -4px !important;
}
</style>
""", unsafe_allow_html=True)

# 세션 상태 초기화
if "user_id" not in st.session_state:
    st.session_state.user_id = None
if "room_id" not in st.session_state:
    st.session_state.room_id = None
if "last_winner" not in st.session_state:
    st.session_state.last_winner = None
if "last_hb_time" not in st.session_state:
    st.session_state.last_hb_time = 0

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
def get_card_base64(card_name):
    path = f"cards/{card_name}.png"
    if os.path.exists(path):
        with open(path, "rb") as f:
            return base64.b64encode(f.read()).decode()
    return ""

def render_captured_html(captured_dict, title_text, is_turn=False, hand_count=0, show_hand_back=False):
    """플레이어 앞 먹은 패 영역 ([광 / 띠 / 끗 / 피] 정렬)"""
    border_style = "3px solid #FFD54F" if is_turn else "1px solid rgba(255,255,255,0.25)"
    bg_color = "rgba(0, 45, 20, 0.88)" if is_turn else "rgba(0, 28, 12, 0.78)"
    turn_badge = "<span style='background:#FFD54F; color:#000; padding:2px 6px; border-radius:4px; font-size:11px; font-weight:bold; margin-left:6px;'>차례</span>" if is_turn else ""
    
    back_cards_html = ""
    if show_hand_back and hand_count > 0:
        backs = "".join(["<div style='width:12px; height:18px; background:#B71C1C; border:1px solid #FFF; border-radius:2px; display:inline-block; margin-right:2px;'></div>" for _ in range(hand_count)])
        back_cards_html = f"<div style='margin-top:3px; font-size:11px;'>남은 패: {backs} ({hand_count}장)</div>"

    display_order = [("광", "광"), ("띠", "띠"), ("끗", "열끗"), ("피", "피")]
    cat_html_blocks = ""
    for label, internal_key in display_order:
        cards = captured_dict.get(internal_key, [])
        imgs = ""
        for idx, c in enumerate(cards):
            b64 = get_card_base64(c)
            margin_left = "-15px" if idx > 0 else "0px"
            imgs += f"<img src='data:image/png;base64,{b64}' style='width:30px; height:45px; border-radius:3px; border:1px solid #222; margin-left:{margin_left}; box-shadow: 1px 1px 3px rgba(0,0,0,0.6);'/>"
        
        if not imgs:
            imgs = "<span style='color:rgba(255,255,255,0.3); font-size:11px;'>-</span>"
            
        cat_html_blocks += (
            f"<div style='background:rgba(0,0,0,0.28); padding:4px 5px; border-radius:6px; min-height:58px;'>"
            f"<div style='color:#A5D6A7; font-size:10px; font-weight:bold; margin-bottom:2px;'>{label} ({len(cards)})</div>"
            f"<div style='display:flex; align-items:center; flex-wrap:wrap;'>{imgs}</div>"
            f"</div>"
        )

    return (
        f"<div style='background:{bg_color}; border:{border_style}; border-radius:10px; padding:8px 10px; color:white; margin-bottom:6px; box-shadow: 0 3px 8px rgba(0,0,0,0.3);'>"
        f"<div style='font-size:13px; font-weight:bold;'>{title_text} {turn_badge}</div>"
        f"{back_cards_html}"
        f"<div style='display:grid; grid-template-columns: repeat(4, 1fr); gap:4px; margin-top:5px;'>{cat_html_blocks}</div>"
        f"</div>"
    )

def render_center_mat_html(board_cards, deck_count, last_action=None, fly_dir_class="fly-me"):
    """중앙 진녹색 화투 장판 + 0.8초 부딪힘 후 먹은 사람 방향으로 날아가는 연출"""
    action_overlay_html = ""
    if last_action:
        action_ts = last_action.get("ts", 0)
        if time.time() - action_ts <= 0.9:
            actor = last_action.get("actor", "")
            pairs = last_action.get("pairs", [])
            msg = last_action.get("msg", "")
            
            pair_cards_html = ""
            for b_card, p_card in pairs:
                b64_b = get_card_base64(b_card)
                b64_p = get_card_base64(p_card)
                pair_cards_html += (
                    f"<div class='{fly_dir_class}' style='position:relative; width:66px; height:76px; display:inline-block; margin:0 6px;'>"
                    f"<img src='data:image/png;base64,{b64_b}' style='position:absolute; left:0; top:6px; width:44px; height:66px; border-radius:4px; border:1px solid #111; box-shadow: 2px 2px 5px rgba(0,0,0,0.6);'/>"
                    f"<img src='data:image/png;base64,{b64_p}' style='position:absolute; left:16px; top:0px; width:44px; height:66px; border-radius:4px; border:2px solid #FFD54F; box-shadow: 3px 4px 8px rgba(0,0,0,0.8);'/>"
                    f"</div>"
                )
                
            if pair_cards_html:
                action_overlay_html = (
                    f"<div style='background:rgba(0,0,0,0.45); border:1px solid #FFD54F; border-radius:8px; padding:4px 8px; margin-bottom:6px; text-align:center; overflow:visible;'>"
                    f"<div style='color:#FFD54F; font-size:11px; font-weight:bold; margin-bottom:2px;'>💥 {actor}: {msg}</div>"
                    f"<div>{pair_cards_html}</div>"
                    f"</div>"
                )
            elif msg:
                action_overlay_html = (
                    f"<div style='background:rgba(0,0,0,0.35); border-radius:6px; padding:4px 8px; margin-bottom:6px; text-align:center; color:#C8E6C9; font-size:11px;'>"
                    f"👉 {actor}: {msg}"
                    f"</div>"
                )

    board_imgs = ""
    for c in board_cards:
        b64 = get_card_base64(c)
        board_imgs += (
            f"<div style='margin:2px; text-align:center;'>"
            f"<img src='data:image/png;base64,{b64}' style='width:46px; height:69px; border-radius:4px; border:1px solid #111; box-shadow: 1px 2px 5px rgba(0,0,0,0.5);'/>"
            f"</div>"
        )
    if not board_imgs:
        board_imgs = "<div style='color:#C8E6C9; padding:12px; font-size:12px;'>바닥 패가 비었습니다!</div>"

    return (
        f"<div style='background: radial-gradient(circle, #1B5E20 0%, #0D3B14 100%); border: 5px solid #4E342E; border-radius: 14px; padding: 10px; box-shadow: inset 0 0 20px rgba(0,0,0,0.75); margin: 4px 0; overflow:visible;'>"
        f"<div style='display:flex; justify-content:space-between; align-items:center; margin-bottom:5px;'>"
        f"<span style='color:#E8F5E9; font-weight:bold; font-size:12px;'>🌿 바닥 장판</span>"
        f"<span style='background:#B71C1C; color:#FFF; padding:2px 8px; border-radius:5px; border:1px solid #FFD54F; font-size:11px; font-weight:bold;'>🎴 남은 덱: {deck_count}장</span>"
        f"</div>"
        f"{action_overlay_html}"
        f"<div style='display:flex; flex-wrap:wrap; justify-content:center; align-items:center; min-height:76px;'>{board_imgs}</div>"
        f"</div>"
    )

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
                now = time.time()
                users[uid]["last_seen"] = now
                st.session_state.last_hb_time = now
                save_json("data/users.json", users, sha, f"Login: {uid}")
                st.rerun()
            else:
                st.error("아이디 또는 비밀번호가 일치하지 않습니다.")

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
            st.rerun(scope="app")
        elif len(room["players"]) < max_p:
            room["players"].append(uid)
            save_json("data/rooms.json", rooms, r_sha, f"{uid} joined {room_id}")
            
            users, u_sha = load_json("data/users.json")
            users[uid]["invite"] = None
            save_json("data/users.json", users, u_sha, "Clear invite")
            
            st.session_state.room_id = room_id
            st.rerun(scope="app")
        else:
            st.error(f"이 방은 [{room.get('mode', '고스톱')}] 방으로 정원({max_p}명)이 가득 찼습니다.")
    else:
        st.error("유효하지 않은 방 코드입니다.")

# -----------------------------------------
# 3-A. 대기실 패널
# -----------------------------------------
@st.fragment(run_every=5)
def waiting_room_people_panel(uid, rid):
    users = sync_heartbeat_if_needed(uid)
    rooms, r_sha = load_json("data/rooms.json")
    room = rooms.get(rid)
    now = time.time()

    if not room:
        st.session_state.room_id = None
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
# 3-B. 실제 게임 테이블 UI (1초 주기 빠른 정리 + 세션 안전 손패 버튼)
# -----------------------------------------
@st.fragment(run_every=1)
def active_game_table(uid, rid):
    rooms, r_sha = load_json("data/rooms.json")
    room = rooms.get(rid)
    if not room or room["status"] != "playing":
        st.rerun(scope="app")

    gs = room["game_state"]
    mode = room.get("mode", "고스톱")
    players = gs["players"]
    current_turn_player = players[gs["turn_idx"]]
    stop_target = 7 if mode == "맞고" else 3
    current_seq = gs.get("move_seq", 0)
    pending = gs.get("pending_choice")

    temp_engine = GoStopEngine(players, room["point"], mode=mode)
    temp_engine.captured = gs["captured"]
    temp_engine.go_count = gs.get("go_count", {p: 0 for p in players})

    my_idx = players.index(uid)
    opponents = players[my_idx + 1:] + players[:my_idx]

    # 상단 턴 안내
    if current_turn_player == uid:
        st.success(f"👉 **당신의 차례입니다!** 아래 내 손패의 [▲ 내기] 버튼을 눌러주세요. (스톱 기준: {stop_target}점)")
    else:
        st.info(f"⏳ **{current_turn_player}**님의 차례입니다... (스톱 기준: {stop_target}점)")

    # 바닥에 같은 월 패가 2장 이상 있을 때 선택 UI
    if pending and pending["player"] == uid:
        st.warning(f"🎯 바닥에 같은 월 패가 **{len(pending['options'])}장** 있습니다! 가져올 패를 선택하세요:")
        opt_cols = st.columns(len(pending["options"]))
        for idx, opt_card in enumerate(pending["options"]):
            with opt_cols[idx]:
                st.image(f"cards/{opt_card}.png", width=65)
                if st.button("이 패 먹기", key=f"choose_{opt_card}_{idx}", type="primary"):
                    resolve_pending_choice(gs, uid, opt_card)
                    gs["move_seq"] = current_seq + 1
                    if not gs.get("pending_choice") and all(len(h) == 0 for h in gs["hands"].values()):
                        best_player = max(players, key=lambda p: temp_engine.calculate_score(p))
                        finish_game(room, rooms, r_sha, best_player)
                        st.rerun(scope="app")
                    else:
                        save_json("data/rooms.json", rooms, r_sha, f"{uid} chose {opt_card}")
                        st.rerun()

    # 고 / 스톱 선택 UI
    my_score = temp_engine.calculate_score(uid)
    if current_turn_player == uid and not pending and my_score >= stop_target:
        st.warning(f"🎉 현재 **{my_score}점**으로 스톱이 가능합니다! 계속하시겠습니까?")
        g_col1, g_col2 = st.columns(2)
        if g_col1.button("🔥 고 (GO!)", type="primary"):
            gs["go_count"][uid] = gs.get("go_count", {}).get(uid, 0) + 1
            gs["turn_idx"] = (gs["turn_idx"] + 1) % len(players)
            gs["move_seq"] = current_seq + 1
            gs["last_action"] = {"actor": uid, "pairs": [], "msg": f"{gs['go_count'][uid]}고(GO)를 외쳤습니다!", "ts": time.time()}
            save_json("data/rooms.json", rooms, r_sha, f"{uid} called GO")
            st.rerun()
        if g_col2.button("🛑 스톱 (STOP - 게임 종료 및 정산)"):
            finish_game(room, rooms, r_sha, uid)
            st.rerun(scope="app")

    # 먹은 패가 어느 방향(나/위/좌/우)으로 날아갈지 계산
    last_act = gs.get("last_action")
    actor_id = last_act.get("actor") if last_act else None
    if actor_id == uid:
        fly_dir = "fly-me"
    elif len(opponents) == 1:
        fly_dir = "fly-opp-top"
    elif len(opponents) >= 2 and actor_id == opponents[0]:
        fly_dir = "fly-opp-left"
    else:
        fly_dir = "fly-opp-right"

    # ==========================================================
    # 테이블 배치: 맞고(상하) vs 고스톱(좌·우·하)
    # ==========================================================
    if mode == "맞고" or len(opponents) == 1:
        opp = opponents[0]
        opp_score = temp_engine.calculate_score(opp)
        opp_go = gs.get("go_count", {}).get(opp, 0)
        opp_title = f"👤 상대편: {opp} | 점수: {opp_score}점" + (f" ({opp_go}고)" if opp_go > 0 else "")
        
        st.markdown(
            render_captured_html(
                gs["captured"][opp], opp_title,
                is_turn=(current_turn_player == opp),
                hand_count=len(gs["hands"][opp]), show_hand_back=True
            ),
            unsafe_allow_html=True
        )
        st.markdown(render_center_mat_html(gs["board"], len(gs["deck"]), last_act, fly_dir), unsafe_allow_html=True)
    else:
        left_opp, right_opp = opponents[0], opponents[1]
        col_left, col_center, col_right = st.columns([1.1, 1.8, 1.1])
        with col_left:
            l_score = temp_engine.calculate_score(left_opp)
            l_go = gs.get("go_count", {}).get(left_opp, 0)
            l_title = f"👈 좌측: {left_opp} ({l_score}점)" + (f" [{l_go}고]" if l_go > 0 else "")
            st.markdown(
                render_captured_html(
                    gs["captured"][left_opp], l_title,
                    is_turn=(current_turn_player == left_opp),
                    hand_count=len(gs["hands"][left_opp]), show_hand_back=True
                ),
                unsafe_allow_html=True
            )
        with col_center:
            st.markdown(render_center_mat_html(gs["board"], len(gs["deck"]), last_act, fly_dir), unsafe_allow_html=True)
        with col_right:
            r_score = temp_engine.calculate_score(right_opp)
            r_go = gs.get("go_count", {}).get(right_opp, 0)
            r_title = f"👉 우측: {right_opp} ({r_score}점)" + (f" [{r_go}고]" if r_go > 0 else "")
            st.markdown(
                render_captured_html(
                    gs["captured"][right_opp], r_title,
                    is_turn=(current_turn_player == right_opp),
                    hand_count=len(gs["hands"][right_opp]), show_hand_back=True
                ),
                unsafe_allow_html=True
            )

    # [하단 공통] 내 앞에 먹은 패 나열 (광 / 띠 / 끗 / 피)
    my_go = gs.get("go_count", {}).get(uid, 0)
    my_title = f"🙋‍♂️ 나 ({uid}) | 현재 점수: {my_score}점" + (f" ({my_go}고)" if my_go > 0 else "")
    st.markdown(
        render_captured_html(
            gs["captured"][uid], my_title,
            is_turn=(current_turn_player == uid), show_hand_back=False
        ),
        unsafe_allow_html=True
    )

    # 모바일/PC 공용 5열 x 2줄 손패 영역 (세션 유지형)
    st.markdown("##### 🃏 내 손패")
    my_hand = gs["hands"][uid]
    can_play = (current_turn_player == uid and not pending)

    for row_start in range(0, len(my_hand), 5):
        row_cards = my_hand[row_start:row_start + 5]
        h_cols = st.columns(5)
        for idx in range(5):
            with h_cols[idx]:
                if idx < len(row_cards):
                    card = row_cards[idx]
                    real_idx = row_start + idx
                    b64 = get_card_base64(card)
                    border_c = "#FFD54F" if can_play else "#333333"
                    opacity_v = "1.0" if can_play else "0.75"
                    
                    st.markdown(
                        f"<div class='hand-slot-marker' style='text-align:center; opacity:{opacity_v};'>"
                        f"<img src='data:image/png;base64,{b64}' style='width:100%; border-radius:6px; border:2px solid {border_c}; box-shadow: 0 2px 5px rgba(0,0,0,0.4);'/>"
                        f"</div>",
                        unsafe_allow_html=True
                    )
                    if can_play:
                        if st.button("▲ 내기", key=f"play_{card}_{real_idx}", use_container_width=True):
                            start_play_card(gs, uid, card)
                            gs["move_seq"] = current_seq + 1
                            if not gs.get("pending_choice") and all(len(h) == 0 for h in gs["hands"].values()):
                                best_player = max(players, key=lambda p: temp_engine.calculate_score(p))
                                finish_game(room, rooms, r_sha, best_player)
                                st.rerun(scope="app")
                            else:
                                save_json("data/rooms.json", rooms, r_sha, f"{uid} played {card}")
                                st.rerun()
                else:
                    st.markdown("<div class='hand-slot-marker'></div>", unsafe_allow_html=True)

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
        st.warning("방장이 나가서 방이 종료되었습니다.")
        time.sleep(1.5)
        st.rerun()

    mode = room.get("mode", "고스톱")
    top_c1, top_c2 = st.columns([5, 1])
    top_c1.title(f"🎴 [{mode}] 방: {rid} ({room['point']:,}원)")
    if top_c2.button("🚪 나가기"):
        leave_room(uid, rid)
        st.rerun()

    st.divider()

    if room["status"] == "waiting":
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
