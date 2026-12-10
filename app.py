import os
import json
import time
import uuid
import asyncio
import random
from typing import Dict, List
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

from github_db import load_json, save_json
from game_engine import GoStopEngine

app = FastAPI(title="온라인 맞고 & 고스톱 실시간 서버")

os.makedirs("static", exist_ok=True)

if os.path.exists("cards"):
    app.mount("/cards", StaticFiles(directory="cards"), name="cards")
app.mount("/static", StaticFiles(directory="static"), name="static")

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

AI_PREFIX = "🤖컴퓨터"

ROOMS: Dict[str, dict] = {}
ONLINE_USERS: Dict[str, float] = {}
PENDING_INVITES: Dict[str, dict] = {}
LAST_WINNERS: Dict[str, str] = {}

class AuthRequest(BaseModel):
    uid: str
    pw: str

class AddFriendRequest(BaseModel):
    uid: str
    target_uid: str

class CreateRoomRequest(BaseModel):
    uid: str
    mode: str
    point: int

class JoinRoomRequest(BaseModel):
    uid: str
    room_id: str

class InviteRequest(BaseModel):
    from_uid: str
    to_uid: str
    room_id: str

def is_ai(uid: str) -> bool:
    return uid.startswith(AI_PREFIX)

# -----------------------------------------
# WebSocket 실시간 연결 관리자
# -----------------------------------------
class RoomConnectionManager:
    def __init__(self):
        self.active_connections: Dict[str, Dict[str, WebSocket]] = {}

    async def connect(self, room_id: str, user_id: str, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.setdefault(room_id, {})[user_id] = websocket

    def disconnect(self, room_id: str, user_id: str):
        if room_id in self.active_connections and user_id in self.active_connections[room_id]:
            del self.active_connections[room_id][user_id]
            if not self.active_connections[room_id]:
                del self.active_connections[room_id]

    async def broadcast_room_state(self, room_id: str):
        if room_id not in ROOMS:
            conns = self.active_connections.get(room_id, {})
            for ws in list(conns.values()):
                try:
                    await ws.send_json({"type": "room_closed"})
                except Exception:
                    pass
            return

        room = ROOMS[room_id]
        conns = self.active_connections.get(room_id, {})
        for target_uid, ws in list(conns.items()):
            try:
                payload = build_player_payload(room_id, room, target_uid)
                await ws.send_json({"type": "state", "data": payload})
            except Exception:
                pass

manager = RoomConnectionManager()

def get_month(card_str: str) -> str:
    return card_str.split("_")[0]

def card_priority(card_str: str) -> int:
    """중간 난이도 AI용 카드 가치 평가 점수"""
    if card_str in ("bonus_2", "bonus_3", "11_4", "12_4", "9_1"):
        return 35  # 쌍피/국진
    c_type = CARD_TYPES.get(card_str, "피")
    if c_type == "광":
        return 50
    if c_type == "열끗":
        return 40 if card_str in ("2_1", "4_1", "8_2") else 30  # 고도리 우선
    if c_type == "띠":
        return 25
    return 10

def add_to_captured(captured_dict: dict, player: str, cards: List[str]):
    for c in cards:
        c_type = CARD_TYPES.get(c, "피")
        captured_dict[player][c_type].append(c)

def calc_player_score(room: dict, gs: dict, uid: str) -> int:
    engine = GoStopEngine(gs["players"], room["point"], mode=room["mode"])
    engine.captured = gs["captured"]
    engine.go_count = gs.get("go_count", {p: 0 for p in gs["players"]})
    return engine.calculate_score(uid)

def init_new_game(room_id: str, room: dict):
    players = list(room["players"])
    last_w = LAST_WINNERS.get(room_id)
    if last_w in players:
        w_idx = players.index(last_w)
        players = players[w_idx:] + players[:w_idx]

    mode = room["mode"]
    engine = GoStopEngine(players, room["point"], mode=mode)
    room["status"] = "playing"
    room["last_result"] = None
    room["rematch_votes"] = {}
    room["game_state"] = {
        "players": players,
        "hands": engine.hands,
        "board": engine.board,
        "captured": engine.captured,
        "deck": engine.deck,
        "go_count": engine.go_count,
        "last_go_score": {p: 0 for p in players},
        "awaiting_gostop": False,
        "turn_idx": 0,
        "pending_choice": None,
        "last_action": None
    }

def build_player_payload(room_id: str, room: dict, uid: str) -> dict:
    base = {
        "room_id": room_id,
        "host": room["host"],
        "mode": room["mode"],
        "max_players": room["max_players"],
        "players": room["players"],
        "point": room["point"],
        "status": room["status"],
        "last_result": room.get("last_result"),
        "rematch_votes": room.get("rematch_votes", {})
    }
    if room["status"] not in ("playing", "finished") or not room.get("game_state"):
        return base

    gs = room["game_state"]
    mode = room["mode"]
    players = gs["players"]
    current_turn = players[gs["turn_idx"]]
    is_my_turn = (current_turn == uid) and (room["status"] == "playing")
    stop_target = 7 if mode == "맞고" else 3
    pending = gs.get("pending_choice")
    awaiting_gostop = gs.get("awaiting_gostop", False)

    scores = {p: calc_player_score(room, gs, p) for p in players}

    my_idx = players.index(uid) if uid in players else 0
    opponents = players[my_idx + 1:] + players[:my_idx]

    base["game"] = {
        "uid": uid,
        "players": players,
        "opponents": opponents,
        "currentTurn": current_turn,
        "isMyTurn": is_my_turn,
        "stopTarget": stop_target,
        "scores": scores,
        "goCount": gs.get("go_count", {p: 0 for p in players}),
        "myHand": gs["hands"].get(uid, []),
        "oppHandCounts": {o: len(gs["hands"].get(o, [])) for o in opponents},
        "board": gs["board"],
        "deckCount": len(gs["deck"]),
        "captured": gs["captured"],
        "pending": pending if (pending and pending["player"] == uid and room["status"] == "playing") else None,
        "lastAction": gs.get("last_action"),
        "canGoStop": bool(is_my_turn and not pending and awaiting_gostop)
    }
    return base

# -----------------------------------------
# 기본 웹 페이지 & REST API 엔드포인트
# -----------------------------------------
@app.get("/")
async def serve_index():
    return FileResponse("static/index.html")

@app.post("/api/login")
async def api_login(req: AuthRequest):
    uid = req.uid.strip()
    users, _ = load_json("data/users.json")
    if uid in users and users[uid]["pw"] == req.pw:
        ONLINE_USERS[uid] = time.time()
        return {"ok": True, "uid": uid, "money": users[uid]["money"]}
    raise HTTPException(status_code=401, detail="아이디 또는 비밀번호가 일치하지 않습니다.")

@app.post("/api/signup")
async def api_signup(req: AuthRequest):
    uid = req.uid.strip()
    pw = req.pw.strip()
    if not uid or not pw:
        raise HTTPException(status_code=400, detail="아이디와 비밀번호를 모두 입력해 주세요.")
    if is_ai(uid):
        raise HTTPException(status_code=400, detail="사용할 수 없는 아이디 형식입니다.")
    users, sha = load_json("data/users.json")
    if uid in users:
        raise HTTPException(status_code=400, detail="이미 존재하는 아이디입니다.")

    users[uid] = {
        "pw": pw,
        "money": 100000,
        "friends": [],
        "invite": None,
        "last_seen": time.time()
    }
    save_json("data/users.json", users, sha, f"Create user: {uid}")
    ONLINE_USERS[uid] = time.time()
    return {"ok": True, "uid": uid, "money": 100000}

@app.post("/api/friends/add")
async def api_add_friend(req: AddFriendRequest):
    uid = req.uid.strip()
    target = req.target_uid.strip()
    if not target:
        raise HTTPException(status_code=400, detail="검색할 아이디를 입력해 주세요.")
    if uid == target:
        raise HTTPException(status_code=400, detail="본인 아이디는 친구로 추가할 수 없습니다.")

    users, sha = load_json("data/users.json")
    if uid not in users:
        raise HTTPException(status_code=404, detail="내 계정 정보를 찾을 수 없습니다.")
    if target not in users:
        raise HTTPException(status_code=404, detail=f"'{target}' 아이디를 찾을 수 없습니다.")

    my_friends = users[uid].setdefault("friends", [])
    if target in my_friends:
        raise HTTPException(status_code=400, detail=f"'{target}'님은 이미 친구 목록에 있습니다.")

    my_friends.append(target)
    save_json("data/users.json", users, sha, f"{uid} added friend {target}")
    return {"ok": True, "added": target}

@app.get("/api/lobby/{uid}")
async def api_lobby(uid: str):
    ONLINE_USERS[uid] = time.time()
    users, _ = load_json("data/users.json")
    if uid not in users:
        raise HTTPException(status_code=404, detail="사용자를 찾을 수 없습니다.")
    me = users[uid]
    now = time.time()

    friends_status = []
    for f_id in me.get("friends", []):
        if f_id in users:
            is_online = (now - ONLINE_USERS.get(f_id, 0)) < 35
            friends_status.append({"uid": f_id, "online": is_online})

    invite = PENDING_INVITES.get(uid)
    if invite and invite["room_id"] not in ROOMS:
        PENDING_INVITES.pop(uid, None)
        invite = None

    return {
        "money": me["money"],
        "friends": friends_status,
        "invite": invite
    }

@app.post("/api/invite")
async def api_invite(req: InviteRequest):
    if req.room_id not in ROOMS:
        raise HTTPException(status_code=404, detail="방이 존재하지 않습니다.")
    room = ROOMS[req.room_id]
    PENDING_INVITES[req.to_uid] = {
        "from": req.from_uid,
        "room_id": req.room_id,
        "mode": room["mode"],
        "point": room["point"]
    }
    return {"ok": True}

@app.post("/api/invite/decline/{uid}")
async def api_decline_invite(uid: str):
    PENDING_INVITES.pop(uid, None)
    return {"ok": True}

@app.post("/api/rooms/create")
async def api_create_room(req: CreateRoomRequest):
    room_id = str(uuid.uuid4())[:6].upper()
    max_p = 2 if req.mode == "맞고" else 3
    ROOMS[room_id] = {
        "host": req.uid,
        "mode": req.mode,
        "max_players": max_p,
        "players": [req.uid],
        "point": req.point,
        "status": "waiting",
        "game_state": None,
        "last_result": None,
        "rematch_votes": {}
    }
    return {"ok": True, "room_id": room_id}

@app.post("/api/rooms/join")
async def api_join_room(req: JoinRoomRequest):
    rid = req.room_id.strip().upper()
    if rid not in ROOMS:
        raise HTTPException(status_code=404, detail="유효하지 않은 방 코드입니다.")
    room = ROOMS[rid]
    if req.uid not in room["players"]:
        if len(room["players"]) >= room["max_players"]:
            raise HTTPException(status_code=400, detail="방 정원이 가득 찼습니다.")
        room["players"].append(req.uid)
    PENDING_INVITES.pop(req.uid, None)
    await manager.broadcast_room_state(rid)
    return {"ok": True, "room_id": rid}

# -----------------------------------------
# 게임 규칙 진행 헬퍼 함수
# -----------------------------------------
def advance_turn_or_ask_gostop(room_id: str, room: dict, uid: str):
    gs = room["game_state"]
    stop_target = 7 if room["mode"] == "맞고" else 3
    curr_score = calc_player_score(room, gs, uid)
    prev_go_score = gs.get("last_go_score", {}).get(uid, 0)

    if curr_score >= stop_target and curr_score > prev_go_score:
        gs["awaiting_gostop"] = True
        return

    if all(len(h) == 0 for h in gs["hands"].values()):
        finish_and_settle_game(room_id, room, winner=None)
    else:
        gs["awaiting_gostop"] = False
        gs["turn_idx"] = (gs["turn_idx"] + 1) % len(gs["players"])

def start_play_card(room_id: str, room: dict, uid: str, played_card: str):
    gs = room["game_state"]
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
        draw_from_deck_step(room_id, room, uid)
    elif len(matched) == 1:
        target = matched[0]
        gs["board"].remove(target)
        add_to_captured(gs["captured"], uid, [played_card, target])
        gs["last_action"]["pairs"].append([target, played_card])
        gs["last_action"]["msg"] = f"{p_month}월 패를 쳤습니다!"
        draw_from_deck_step(room_id, room, uid)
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
        gs["last_action"]["pairs"].append([matched[0], played_card])
        gs["last_action"]["msg"] = f"🔥 {p_month}월 4장 싹쓸이!"
        draw_from_deck_step(room_id, room, uid)

def draw_from_deck_step(room_id: str, room: dict, uid: str):
    gs = room["game_state"]
    if not gs["deck"]:
        advance_turn_or_ask_gostop(room_id, room, uid)
        return

    drawn = gs["deck"].pop()
    if drawn.startswith("bonus"):
        add_to_captured(gs["captured"], uid, [drawn])
        gs["last_action"]["msg"] += " + 덱에서 보너스 패 획득!"
        advance_turn_or_ask_gostop(room_id, room, uid)
        return

    d_month = get_month(drawn)
    matched = [c for c in gs["board"] if get_month(c) == d_month]

    if len(matched) == 0:
        gs["board"].append(drawn)
        advance_turn_or_ask_gostop(room_id, room, uid)
    elif len(matched) == 1:
        target = matched[0]
        gs["board"].remove(target)
        add_to_captured(gs["captured"], uid, [drawn, target])
        gs["last_action"]["pairs"].append([target, drawn])
        gs["last_action"]["msg"] += f" + 덱에서도 {d_month}월 획득!"
        advance_turn_or_ask_gostop(room_id, room, uid)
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
        gs["last_action"]["pairs"].append([matched[0], drawn])
        advance_turn_or_ask_gostop(room_id, room, uid)

def resolve_pending_choice(room_id: str, room: dict, uid: str, chosen_board_card: str):
    gs = room["game_state"]
    pending = gs["pending_choice"]
    played_card = pending["played_card"]
    stage = pending["stage"]
    gs["pending_choice"] = None

    gs["board"].remove(chosen_board_card)
    add_to_captured(gs["captured"], uid, [played_card, chosen_board_card])

    if not gs.get("last_action"):
        gs["last_action"] = {"actor": uid, "pairs": [], "msg": "", "ts": time.time()}
    gs["last_action"]["pairs"].append([chosen_board_card, played_card])
    gs["last_action"]["msg"] = f"{get_month(played_card)}월 패를 선택해 먹었습니다!"
    gs["last_action"]["ts"] = time.time()

    if stage == "hand":
        draw_from_deck_step(room_id, room, uid)
    else:
        advance_turn_or_ask_gostop(room_id, room, uid)

def finish_and_settle_game(room_id: str, room: dict, winner: str = None):
    gs = room["game_state"]
    mode = room["mode"]
    players = gs["players"]

    engine = GoStopEngine(players, room["point"], mode=mode)
    engine.captured = gs["captured"]
    engine.go_count = gs.get("go_count", {p: 0 for p in players})
    all_scores = {p: engine.calculate_score(p) for p in players}

    users, u_sha = load_json("data/users.json")

    if winner is None:
        money_changes = {p: 0 for p in players}
        summary_lines = ["모든 패가 소진될 때까지 스톱이 나오지 않아 무승부(나가리) 처리되었습니다."]
        winner_label = "무승부 (나가리)"
        winner_score = 0
    else:
        money_changes = engine.settle_money(winner)
        winner_score = all_scores[winner]
        go_cnt = gs.get("go_count", {}).get(winner, 0)

        badges = []
        if go_cnt > 0:
            badges.append(f"{go_cnt}고")
        if len(gs["captured"][winner]["광"]) >= 3:
            for loser in players:
                if loser != winner and len(gs["captured"][loser]["광"]) == 0:
                    badges.append(f"{loser} 광박")
        if len(gs["captured"][winner]["피"]) >= 10:
            for loser in players:
                if loser != winner and len(gs["captured"][loser]["피"]) <= 5:
                    badges.append(f"{loser} 피박")

        badge_txt = f" ({', '.join(badges)})" if badges else ""
        summary_lines = [
            f"승자 {winner}님 기본 {winner_score}점{badge_txt} · 점당 {room['point']:,}원 정산"
        ]

        # 실제 사람 유저의 머니만 users.json에 영구 반영 (AI는 가상 머니)
        has_human_change = False
        for p_id, diff in money_changes.items():
            if not is_ai(p_id) and p_id in users:
                users[p_id]["money"] += diff
                has_human_change = True
        if has_human_change:
            save_json("data/users.json", users, u_sha, f"Settle {mode}: winner {winner}")

        LAST_WINNERS[room_id] = winner
        winner_label = f"{winner} 승리!"

    # 기존 balances 부분을 아래 한 줄로 교체 (AI는 '∞' 무한 머니로 표시)
    balances = {
        p: ("∞" if is_ai(p) else (users[p]["money"] if p in users else 0))
        for p in players
    }

    room["last_result"] = {
        "is_draw": (winner is None),
        "winner": winner,
        "winner_label": winner_label,
        "winner_score": winner_score,
        "scores": all_scores,
        "changes": money_changes,
        "balances": balances,
        "summary": " / ".join(summary_lines)
    }
    # AI 플레이어는 재경기에 자동 동의('yes'), 사람은 선택 대기('pending')
    room["rematch_votes"] = {p: ("yes" if is_ai(p) else "pending") for p in players}
    room["status"] = "finished"

# -----------------------------------------
# 중간 난이도 AI(컴퓨터) 자동 플레이 엔진
# -----------------------------------------
def choose_ai_hand_card(gs: dict, ai_uid: str) -> str:
    hand = gs["hands"][ai_uid]
    # 1. 보너스 패가 있으면 우선 사용
    for c in hand:
        if c.startswith("bonus"):
            return c

    board_months = {get_month(c): [b for b in gs["board"] if get_month(b) == get_month(c)] for c in gs["board"]}
    matching_cards = [c for c in hand if get_month(c) in board_months]

    # 2. 바닥에 맞는 패가 있으면, 얻을 수 있는 카드 가치가 가장 높은 패 선택
    if matching_cards:
        def match_gain(card):
            targets = board_months[get_month(card)]
            best_target_val = max(card_priority(t) for t in targets)
            return card_priority(card) + best_target_val + (20 if len(targets) == 3 else 0)
        return max(matching_cards, key=match_gain)

    # 3. 맞는 패가 없으면 가치가 낮은 패(피 위주)부터 버리기
    return min(hand, key=card_priority)

async def process_ai_turns_if_needed(room_id: str):
    """현재 차례가 컴퓨터(AI)라면 중간 난이도 판단으로 자동 진행"""
    while room_id in ROOMS:
        room = ROOMS[room_id]
        if room["status"] != "playing" or not room.get("game_state"):
            break

        gs = room["game_state"]
        players = gs["players"]
        curr_uid = players[gs["turn_idx"]]
        pending = gs.get("pending_choice")
        awaiting_gostop = gs.get("awaiting_gostop", False)

        # 선택 대기 중인 플레이어 또는 현재 턴 주인이 AI인지 확인
        actor = pending["player"] if pending else curr_uid
        if not is_ai(actor):
            break

        # 사람이 볼 수 있도록 자연스러운 생각 시간(0.9초) 부여
        await asyncio.sleep(0.9)
        if room_id not in ROOMS or ROOMS[room_id]["status"] != "playing":
            break

        gs = room["game_state"]
        pending = gs.get("pending_choice")
        awaiting_gostop = gs.get("awaiting_gostop", False)

        if pending and pending["player"] == actor:
            # 2장 중 가치가 더 높은 패 선택
            best_opt = max(pending["options"], key=card_priority)
            resolve_pending_choice(room_id, room, actor, best_opt)
            await manager.broadcast_room_state(room_id)

        elif awaiting_gostop and curr_uid == actor:
            # 중간 실력: 0고일 때는 손패가 3장 이상 남았으면 65% 확률로 1고 도전, 1고 이상이면 안전 스톱
            go_cnt = gs.get("go_count", {}).get(actor, 0)
            rem_cards = len(gs["hands"][actor])
            if go_cnt == 0 and rem_cards >= 3 and random.random() < 0.65:
                curr_s = calc_player_score(room, gs, actor)
                gs["go_count"][actor] = 1
                gs.setdefault("last_go_score", {})[actor] = curr_s
                gs["awaiting_gostop"] = False
                gs["last_action"] = {
                    "actor": actor,
                    "pairs": [],
                    "msg": f"🔥 {actor}님이 1고(GO)를 외쳤습니다!",
                    "ts": time.time()
                }
                if all(len(h) == 0 for h in gs["hands"].values()):
                    finish_and_settle_game(room_id, room, winner=None)
                else:
                    gs["turn_idx"] = (gs["turn_idx"] + 1) % len(players)
            else:
                finish_and_settle_game(room_id, room, winner=actor)
            await manager.broadcast_room_state(room_id)

        elif curr_uid == actor and gs["hands"][actor]:
            chosen = choose_ai_hand_card(gs, actor)
            start_play_card(room_id, room, actor, chosen)
            await manager.broadcast_room_state(room_id)
        else:
            break

# -----------------------------------------
# 실시간 WebSocket 게임 통신 엔드포인트
# -----------------------------------------
@app.websocket("/ws/{room_id}/{uid}")
async def websocket_endpoint(websocket: WebSocket, room_id: str, uid: str):
    await manager.connect(room_id, uid, websocket)
    ONLINE_USERS[uid] = time.time()
    await manager.broadcast_room_state(room_id)

    try:
        while True:
            raw_msg = await websocket.receive_text()
            data = json.loads(raw_msg)
            action = data.get("action")
            ONLINE_USERS[uid] = time.time()

            if room_id not in ROOMS:
                await websocket.send_json({"type": "room_closed"})
                break

            room = ROOMS[room_id]

            # 1. 방 나가기
            if action == "leave":
                human_players = [p for p in room["players"] if not is_ai(p) and p != uid]
                if room["host"] == uid or len(human_players) == 0:
                    del ROOMS[room_id]
                else:
                    if uid in room["players"]:
                        room["players"].remove(uid)
                    # 기존 AI 제거 후 대기실로 복귀
                    room["players"] = [p for p in room["players"] if not is_ai(p)]
                    room["status"] = "waiting"
                    room["game_state"] = None
                    room["rematch_votes"] = {}
                await manager.broadcast_room_state(room_id)
                break

            # 2. 부족한 인원 컴퓨터(AI)로 채우고 즉시 시작
            elif action == "fill_ai_and_start" and uid == room["host"] and room["status"] == "waiting":
                needed = room["max_players"] - len(room["players"])
                for i in range(1, needed + 1):
                    ai_name = f"{AI_PREFIX}{i}"
                    if ai_name in room["players"]:
                        ai_name = f"{AI_PREFIX}{i+1}"
                    room["players"].append(ai_name)
                init_new_game(room_id, room)
                await manager.broadcast_room_state(room_id)
                asyncio.create_task(process_ai_turns_if_needed(room_id))

            # 3. 결과 창에서 [다시 하기] 투표
            elif action == "rematch" and room["status"] == "finished":
                if uid in room.get("rematch_votes", {}):
                    room["rematch_votes"][uid] = "yes"
                    if all(room["rematch_votes"].get(p) == "yes" for p in room["players"]):
                        init_new_game(room_id, room)
                        await manager.broadcast_room_state(room_id)
                        asyncio.create_task(process_ai_turns_if_needed(room_id))
                    else:
                        await manager.broadcast_room_state(room_id)

            # 4. 대기실에서 방장이 게임 시작
            elif action == "start" and uid == room["host"] and len(room["players"]) == room["max_players"]:
                init_new_game(room_id, room)
                await manager.broadcast_room_state(room_id)
                asyncio.create_task(process_ai_turns_if_needed(room_id))

            # 5. 게임 진행 중 액션 (play / choose / go / stop)
            elif room["status"] == "playing" and room.get("game_state"):
                gs = room["game_state"]
                players = gs["players"]
                current_turn = players[gs["turn_idx"]]
                pending = gs.get("pending_choice")
                awaiting_gostop = gs.get("awaiting_gostop", False)

                if action == "play" and current_turn == uid and not pending and not awaiting_gostop:
                    card = data.get("card")
                    if card in gs["hands"][uid]:
                        start_play_card(room_id, room, uid, card)
                        await manager.broadcast_room_state(room_id)
                        asyncio.create_task(process_ai_turns_if_needed(room_id))

                elif action == "choose" and pending and pending["player"] == uid:
                    opt_card = data.get("card")
                    if opt_card in pending["options"]:
                        resolve_pending_choice(room_id, room, uid, opt_card)
                        await manager.broadcast_room_state(room_id)
                        asyncio.create_task(process_ai_turns_if_needed(room_id))

                elif action == "go" and current_turn == uid and awaiting_gostop:
                    curr_s = calc_player_score(room, gs, uid)
                    gs["go_count"][uid] = gs.get("go_count", {}).get(uid, 0) + 1
                    gs.setdefault("last_go_score", {})[uid] = curr_s
                    gs["awaiting_gostop"] = False
                    gs["last_action"] = {
                        "actor": uid,
                        "pairs": [],
                        "msg": f"🔥 {gs['go_count'][uid]}고(GO)를 외쳤습니다!",
                        "ts": time.time()
                    }
                    if all(len(h) == 0 for h in gs["hands"].values()):
                        finish_and_settle_game(room_id, room, winner=None)
                    else:
                        gs["turn_idx"] = (gs["turn_idx"] + 1) % len(players)
                    await manager.broadcast_room_state(room_id)
                    asyncio.create_task(process_ai_turns_if_needed(room_id))

                elif action == "stop" and current_turn == uid and awaiting_gostop:
                    finish_and_settle_game(room_id, room, winner=uid)
                    await manager.broadcast_room_state(room_id)

    except WebSocketDisconnect:
        manager.disconnect(room_id, uid)
