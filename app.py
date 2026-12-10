import os
import json
import time
import uuid
from typing import Dict, List
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

from github_db import load_json, save_json
from game_engine import GoStopEngine

app = FastAPI(title="온라인 맞고 & 고스톱 실시간 서버")

# static 폴더가 없으면 자동 생성
os.makedirs("static", exist_ok=True)

# 정적 파일 마운트 (화투 이미지 50장 + 웹 프론트엔드)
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

# 서버 메모리(RAM) 실시간 상태 저장소 (0.001초 반응속도)
ROOMS: Dict[str, dict] = {}
ONLINE_USERS: Dict[str, float] = {}
PENDING_INVITES: Dict[str, dict] = {}
LAST_WINNERS: Dict[str, str] = {}

class AuthRequest(BaseModel):
    uid: str
    pw: str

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
        """방에 있는 각 플레이어에게 맞춤형 상태(본인 손패만 공개, 상대 손패는 장수만 공개) 전송"""
        if room_id not in ROOMS:
            # 방이 폭파된 경우 방장 퇴장 알림 전송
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

def add_to_captured(captured_dict: dict, player: str, cards: List[str]):
    for c in cards:
        c_type = CARD_TYPES.get(c, "피")
        captured_dict[player][c_type].append(c)

def build_player_payload(room_id: str, room: dict, uid: str) -> dict:
    """특정 플레이어(uid) 시점의 게임 데이터 생성 (보안: 다른 사람 손패 비공개)"""
    base = {
        "room_id": room_id,
        "host": room["host"],
        "mode": room["mode"],
        "max_players": room["max_players"],
        "players": room["players"],
        "point": room["point"],
        "status": room["status"],
    }
    if room["status"] != "playing" or not room.get("game_state"):
        return base

    gs = room["game_state"]
    mode = room["mode"]
    players = gs["players"]
    current_turn = players[gs["turn_idx"]]
    is_my_turn = (current_turn == uid)
    stop_target = 7 if mode == "맞고" else 3
    pending = gs.get("pending_choice")

    engine = GoStopEngine(players, room["point"], mode=mode)
    engine.captured = gs["captured"]
    engine.go_count = gs.get("go_count", {p: 0 for p in players})
    scores = {p: engine.calculate_score(p) for p in players}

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
        "pending": pending if (pending and pending["player"] == uid) else None,
        "lastAction": gs.get("last_action"),
        "canGoStop": bool(is_my_turn and not pending and scores.get(uid, 0) >= stop_target),
        "lastResult": gs.get("last_result")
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
    users, sha = load_json("data/users.json")
    if uid in users:
        raise HTTPException(status_code=400, detail="이미 존재하는 아이디입니다.")

    existing_ids = list(users.keys())
    for ex_id in existing_ids:
        if uid not in users[ex_id].get("friends", []):
            users[ex_id].setdefault("friends", []).append(uid)

    users[uid] = {
        "pw": pw,
        "money": 100000,
        "friends": existing_ids,
        "invite": None,
        "last_seen": time.time()
    }
    save_json("data/users.json", users, sha, f"Create user: {uid}")
    ONLINE_USERS[uid] = time.time()
    return {"ok": True, "uid": uid, "money": 100000}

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
        "game_state": None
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
def start_play_card(gs: dict, uid: str, played_card: str):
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
        gs["last_action"]["pairs"].append([target, played_card])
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
        gs["last_action"]["pairs"].append([matched[0], played_card])
        gs["last_action"]["msg"] = f"🔥 {p_month}월 4장 싹쓸이!"
        draw_from_deck_step(gs, uid)

def draw_from_deck_step(gs: dict, uid: str):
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
        gs["last_action"]["pairs"].append([target, drawn])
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
        gs["last_action"]["pairs"].append([matched[0], drawn])
        gs["turn_idx"] = (gs["turn_idx"] + 1) % len(gs["players"])

def resolve_pending_choice(gs: dict, uid: str, chosen_board_card: str):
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
        draw_from_deck_step(gs, uid)
    else:
        gs["turn_idx"] = (gs["turn_idx"] + 1) % len(gs["players"])

def finish_and_settle_game(room_id: str, room: dict, winner: str):
    gs = room["game_state"]
    mode = room["mode"]
    engine = GoStopEngine(gs["players"], room["point"], mode=mode)
    engine.captured = gs["captured"]
    engine.go_count = gs.get("go_count", {p: 0 for p in gs["players"]})
    money_changes = engine.settle_money(winner)

    # 게임 종료 시 한 번만 users.json 영구 저장
    users, u_sha = load_json("data/users.json")
    for p_id, diff in money_changes.items():
        if p_id in users:
            users[p_id]["money"] += diff
    save_json("data/users.json", users, u_sha, f"Settle {mode}: winner {winner}")

    LAST_WINNERS[room_id] = winner
    room["status"] = "waiting"
    room["last_result"] = {"winner": winner, "changes": money_changes}
    room["game_state"] = None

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
                if room["host"] == uid or len(room["players"]) <= 1:
                    del ROOMS[room_id]
                else:
                    if uid in room["players"]:
                        room["players"].remove(uid)
                    room["status"] = "waiting"
                    room["game_state"] = None
                await manager.broadcast_room_state(room_id)
                break

            # 2. 방장이 게임 시작
            elif action == "start" and uid == room["host"] and len(room["players"]) == room["max_players"]:
                players = list(room["players"])
                last_w = LAST_WINNERS.get(room_id)
                if last_w in players:
                    w_idx = players.index(last_w)
                    players = players[w_idx:] + players[:w_idx]

                mode = room["mode"]
                engine = GoStopEngine(players, room["point"], mode=mode)
                room["status"] = "playing"
                room["game_state"] = {
                    "players": players,
                    "hands": engine.hands,
                    "board": engine.board,
                    "captured": engine.captured,
                    "deck": engine.deck,
                    "go_count": engine.go_count,
                    "turn_idx": 0,
                    "pending_choice": None,
                    "last_action": None
                }
                await manager.broadcast_room_state(room_id)

            # 3. 게임 진행 중 액션 (play / choose / go / stop)
            elif room["status"] == "playing" and room.get("game_state"):
                gs = room["game_state"]
                players = gs["players"]
                current_turn = players[gs["turn_idx"]]
                pending = gs.get("pending_choice")

                engine = GoStopEngine(players, room["point"], mode=room["mode"])
                engine.captured = gs["captured"]
                engine.go_count = gs.get("go_count", {p: 0 for p in players})

                if action == "play" and current_turn == uid and not pending:
                    card = data.get("card")
                    if card in gs["hands"][uid]:
                        start_play_card(gs, uid, card)
                        if not gs.get("pending_choice") and all(len(h) == 0 for h in gs["hands"].values()):
                            best_p = max(players, key=lambda p: engine.calculate_score(p))
                            finish_and_settle_game(room_id, room, best_p)
                        await manager.broadcast_room_state(room_id)

                elif action == "choose" and pending and pending["player"] == uid:
                    opt_card = data.get("card")
                    if opt_card in pending["options"]:
                        resolve_pending_choice(gs, uid, opt_card)
                        if not gs.get("pending_choice") and all(len(h) == 0 for h in gs["hands"].values()):
                            best_p = max(players, key=lambda p: engine.calculate_score(p))
                            finish_and_settle_game(room_id, room, best_p)
                        await manager.broadcast_room_state(room_id)

                elif action == "go" and current_turn == uid and not pending:
                    gs["go_count"][uid] = gs.get("go_count", {}).get(uid, 0) + 1
                    gs["turn_idx"] = (gs["turn_idx"] + 1) % len(players)
                    gs["last_action"] = {"actor": uid, "pairs": [], "msg": f"{gs['go_count'][uid]}고(GO)를 외쳤습니다!", "ts": time.time()}
                    await manager.broadcast_room_state(room_id)

                elif action == "stop" and current_turn == uid and not pending:
                    finish_and_settle_game(room_id, room, uid)
                    await manager.broadcast_room_state(room_id)

    except WebSocketDisconnect:
        manager.disconnect(room_id, uid)
