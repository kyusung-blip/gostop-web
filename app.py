import os
import time
import uuid
import base64
import streamlit as st
from github_db import load_json, save_json
from game_engine import GoStopEngine

st.set_page_config(page_title="온라인 맞고 & 고스톱", layout="wide")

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
    """카드 이미지를 Base64로 캐싱하여 녹색 장판 HTML 안에 빠르고 선명하게 렌더링"""
    path = f"cards/{card_name}.png"
    if os.path.exists(path):
        with open(path, "rb") as f:
            return base64.b64encode(f.read()).decode()
    return ""

def render_captured_html(captured_dict, title_text, is_turn=False, hand_count=0, show_hand_back=False):
    """플레이어 구역(상대편 또는 내 바닥쪽)에 광/열끗/띠/피를 규칙대로 정렬해 보여주는 HTML 박스"""
    border_style = "3px solid #FFD54F" if is_turn else "1px solid rgba(255,255,255,0.25)"
    bg_color = "rgba(0, 45, 20, 0.85)" if is_turn else "rgba(0, 30, 12, 0.72)"
    turn_badge = "<span style='background:#FFD54F; color:#000; padding:2px 6px; border-radius:4px; font-size:12px; font-weight:bold; margin-left:6px;'>차례</span>" if is_turn else ""
    
    # 상대편 남은 손패 뒷면 표시
    back_cards_html = ""
    if show_hand_back and hand_count > 0:
        backs = "".join(["<div style='width:18px; height:28px; background:#B71C1C; border:1px solid #FFF; border-radius:3px; display:inline-block; margin-right:2px;'></div>" for _ in range(hand_count)])
        back_cards_html = f"<div style='margin-top:4px;'>남은 패: {backs} ({hand_count}장)</div>"

    # 광 / 열끗 / 띠 / 피 4구역 카드 렌더링
    categories = ["광", "열끗", "띠", "피"]
    cat_html_blocks = ""
    for cat in categories:
        cards = captured_dict.get(cat, [])
        imgs = ""
        for idx, c in enumerate(cards):
            b64 = get_card_base64(c)
            # 카드가 많아지면 살짝 겹쳐 보이게 배치
            margin_left = "-14px" if idx > 0 else "0px"
            imgs += f"<img src='data:image/png;base64,{b64}' style='width:34px; height:51px; border-radius:3px; border:1px solid #222; margin-left:{margin_left}; box-shadow: 1px 1px 3px rgba(0,0,0,0.6);'/>"
        
        if not imgs:
            imgs = "<span style='color:rgba(255,255,255,0.3); font-size:11px;'>없음</span>"
            
        cat_html_blocks += f"""
        <div style='background:rgba(0,0,0,0.25); padding:5px 7px; border-radius:6px; min-height:68px;'>
            <div style='color:#A5D6A7; font-size:11px; font-weight:bold; margin-bottom:4px;'>{cat} ({len(cards)})</div>
            <div style='display:flex; align-items:center; flex-wrap:wrap;'>{imgs}</div>
        </div>
        """

    return f"""
    <div style='background:{bg_color}; border:{border_style}; border-radius:12px; padding:12px; color:white; margin-bottom:10px; box-shadow: 0 4px 10px rgba(0,0,0,0.3);'>
        <div style='font-size:15px; font-weight:bold; margin-bottom:4px;'>{title_text} {turn_badge}</div>
        {back_cards_html}
        <div style='display:grid; grid-template-columns: repeat(4, 1fr); gap:6px; margin-top:8px;'>
            {cat_html_blocks}
        </div>
    </div>
    """

def render_center_mat_html(board_cards, deck_count):
    """중앙 진녹색 화투 장판(담요) + 중앙 덱 더미 + 바닥패 렌더링"""
    board_imgs = ""
    for c in board_cards:
        b64 = get_card_base64(c)
        board_imgs += f"""
        <div style='margin:4px; text-align:center;'>
            <img src='data:image/png;base64,{b64}' style='width:58px; height:87px; border-radius:5px; border:1px solid #111; box-shadow: 2px 3px 6px rgba(0,0,0,0.5);'/>
        </div>
        """
    if not board_imgs:
        board_imgs = "<div style='color:#C8E6C9; padding:20px;'>바닥 패가 모두 비었습니다!</div>"

    return f"""
    <div style='
        background: radial-gradient(circle, #1B5E20 0%, #0D3B14 100%);
        border: 6px solid #4E342E;
        border-radius: 18px;
        padding: 18px;
        box-shadow: inset 0 0 25px rgba(0,0,0,0.7), 0 6px 15px rgba(0,0,0,0.4);
        margin: 8px 0;
    '>
        <div style='display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;'>
            <span style='color:#E8F5E9; font-weight:bold; font-size:14px;'>🌿 바닥 장판 (펼쳐진 패)</span>
            <span style='background:#B71C1C; color:#FFF; padding:4px 10px; border-radius:6px; border:1px solid #FFD54F; font-size:13px; font-weight:bold;'>
                🎴 남은 덱: {deck_count}장
            </span>
        </div>
        <div style='display:flex; flex-wrap:wrap; justify-content:center; align-items:center; min-height:110px;'>
            {board_imgs}
        </div>
    </div>
    """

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
                    "move_seq": 0
                }
                save_json("data/rooms.json", rooms, r_sha, f"Start {mode} game")
                st.rerun(scope="app")
        else:
            st.write("방장이 게임을 시작하기를 기다리는 중입니다...")

# -----------------------------------------
# 3-B. 실제 게임 테이블 UI (맞고: 상하 배치 / 고스톱: 좌·우·하 배치)
# -----------------------------------------
@st.fragment(run_every=3)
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

    # 점수 계산 엔진 준비
    temp_engine = GoStopEngine(players, room["point"], mode=mode)
    temp_engine.captured = gs["captured"]
    temp_engine.go_count = gs.get("go_count", {p: 0 for p in players})

    # 나와 상대방 순서 정렬 (내가 항상 아래쪽에 오도록 회전)
    my_idx = players.index(uid)
    opponents = players[my_idx + 1:] + players[:my_idx]

    # 상단 턴 안내 및 고/스톱 알림바
    if current_turn_player == uid:
        st.success(f"👉 **당신의 차례입니다!** 아래 내 손패에서 낼 카드를 선택하세요. (스톱 기준: {stop_target}점)")
    else:
        st.info(f"⏳ **{current_turn_player}**님이 패를 고르는 중입니다... (스톱 기준: {stop_target}점)")

    my_score = temp_engine.calculate_score(uid)
    if current_turn_player == uid and my_score >= stop_target:
        st.warning(f"🎉 현재 **{my_score}점**으로 스톱이 가능합니다! 계속하시겠습니까?")
        g_col1, g_col2 = st.columns(2)
        if g_col1.button("🔥 고 (GO!)", type="primary"):
            gs["go_count"][uid] = gs.get("go_count", {}).get(uid, 0) + 1
            gs["turn_idx"] = (gs["turn_idx"] + 1) % len(players)
            gs["move_seq"] = current_seq + 1
            save_json("data/rooms.json", rooms, r_sha, f"{uid} called GO")
            st.rerun()
        if g_col2.button("🛑 스톱 (STOP - 게임 종료 및 정산)"):
            finish_game(room, rooms, r_sha, uid)
            st.rerun(scope="app")

    # ==========================================================
    # 레이아웃 분기: 1) 맞고 (상대 위 / 녹색 장판 중앙 / 나 아래)
    # ==========================================================
    if mode == "맞고" or len(opponents) == 1:
        opp = opponents[0]
        opp_score = temp_engine.calculate_score(opp)
        opp_go = gs.get("go_count", {}).get(opp, 0)
        opp_title = f"👤 상대편: {opp} | 점수: {opp_score}점" + (f" ({opp_go}고)" if opp_go > 0 else "")
        
        # [상단] 상대편 바닥 & 먹은 패
        st.markdown(
            render_captured_html(
                gs["captured"][opp],
                opp_title,
                is_turn=(current_turn_player == opp),
                hand_count=len(gs["hands"][opp]),
                show_hand_back=True
            ),
            unsafe_allow_html=True
        )

        # [중앙] 녹색 화투 장판 (바닥패 + 덱)
        st.markdown(render_center_mat_html(gs["board"], len(gs["deck"])), unsafe_allow_html=True)

    # ==========================================================
    # 레이아웃 분기: 2) 3인 고스톱 (좌측 상대 / 중앙 녹색 장판 / 우측 상대 / 나 아래)
    # ==========================================================
    else:
        left_opp, right_opp = opponents[0], opponents[1]
        col_left, col_center, col_right = st.columns([1.1, 1.8, 1.1])

        with col_left:
            l_score = temp_engine.calculate_score(left_opp)
            l_go = gs.get("go_count", {}).get(left_opp, 0)
            l_title = f"👈 좌측: {left_opp} ({l_score}점)" + (f" [{l_go}고]" if l_go > 0 else "")
            st.markdown(
                render_captured_html(
                    gs["captured"][left_opp],
                    l_title,
                    is_turn=(current_turn_player == left_opp),
                    hand_count=len(gs["hands"][left_opp]),
                    show_hand_back=True
                ),
                unsafe_allow_html=True
            )

        with col_center:
            st.markdown(render_center_mat_html(gs["board"], len(gs["deck"])), unsafe_allow_html=True)

        with col_right:
            r_score = temp_engine.calculate_score(right_opp)
            r_go = gs.get("go_count", {}).get(right_opp, 0)
            r_title = f"👉 우측: {right_opp} ({r_score}점)" + (f" [{r_go}고]" if r_go > 0 else "")
            st.markdown(
                render_captured_html(
                    gs["captured"][right_opp],
                    r_title,
                    is_turn=(current_turn_player == right_opp),
                    hand_count=len(gs["hands"][right_opp]),
                    show_hand_back=True
                ),
                unsafe_allow_html=True
            )

    # ==========================================================
    # [하단 공통] 내 바닥(먹은 패) + 내 손패
    # ==========================================================
    my_go = gs.get("go_count", {}).get(uid, 0)
    my_title = f"🙋‍♂️ 나 ({uid}) | 현재 점수: {my_score}점" + (f" ({my_go}고)" if my_go > 0 else "")
    st.markdown(
        render_captured_html(
            gs["captured"][uid],
            my_title,
            is_turn=(current_turn_player == uid),
            show_hand_back=False
        ),
        unsafe_allow_html=True
    )

    st.markdown("#### 🃏 내 손패")
    my_hand = gs["hands"][uid]
    # 손패가 한 줄에 예쁘게 보이도록 최대 10열 배치
    h_cols = st.columns(max(len(my_hand), 1))
    for idx, card in enumerate(my_hand):
        with h_cols[idx]:
            st.image(f"cards/{card}.png", width=72)
            if current_turn_player == uid:
                if st.button("내기", key=f"play_{card}_{idx}", use_container_width=True):
                    process_turn(gs, uid, card)
                    gs["move_seq"] = current_seq + 1
                    
                    if all(len(h) == 0 for h in gs["hands"].values()):
                        best_player = max(players, key=lambda p: temp_engine.calculate_score(p))
                        finish_game(room, rooms, r_sha, best_player)
                        st.rerun(scope="app")
                    else:
                        save_json("data/rooms.json", rooms, r_sha, f"{uid} played {card}")
                        st.rerun()

def process_turn(gs, uid, played_card):
    gs["hands"][uid].remove(played_card)

    if played_card.startswith("bonus"):
        add_to_captured(gs["captured"], uid, [played_card])
        if gs["deck"]:
            gs["hands"][uid].append(gs["deck"].pop())
        return

    p_month = get_month(played_card)
    matched_board = [c for c in gs["board"] if get_month(c) == p_month]
    if matched_board:
        target = matched_board[0]
        gs["board"].remove(target)
        add_to_captured(gs["captured"], uid, [played_card, target])
    else:
        gs["board"].append(played_card)

    if gs["deck"]:
        drawn = gs["deck"].pop()
        if drawn.startswith("bonus"):
            add_to_captured(gs["captured"], uid, [drawn])
        else:
            d_month = get_month(drawn)
            matched_drawn = [c for c in gs["board"] if get_month(c) == d_month]
            if matched_drawn:
                target2 = matched_drawn[0]
                gs["board"].remove(target2)
                add_to_captured(gs["captured"], uid, [drawn, target2])
            else:
                gs["board"].append(drawn)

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
    top_c1.title(f"🎴 [{mode}] 방 코드: {rid} (점당 {room['point']:,}원)")
    if top_c2.button("🚪 방 나가기"):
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

# 메인 라우팅
if st.session_state.user_id is None:
    login_page()
elif st.session_state.room_id is None:
    lobby_page()
else:
    room_page()
