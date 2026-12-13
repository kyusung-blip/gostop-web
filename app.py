import os
import json
import time
import uuid
import asyncio
from datetime import datetime, timezone, timedelta
import random
from typing import Dict, List
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

from github_db import load_json, save_json
from game_engine import GoStopEngine
from halligalli_engine import HalliGalliEngine

app = FastAPI(title="온라인 맞고 · 고스톱 & 할리갈리 서버")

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

FRUIT_KR = {
    "strawberry": "딸기🍓",
    "banana": "바나나🍌",
    "lime": "라임🍈",
    "plum": "자두🍇"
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
    game_type: str = "gostop"
    mode: str
    point: int = 500
    max_players: int = 2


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
    if card_str in ("bonus_2", "bonus_3", "11_4", "12_4", "9_1"):
        return 35
    c_type = CARD_TYPES.get(card_str, "피")
    if c_type == "광":
        return 50
    if c_type == "열끗":
        return 40 if card_str in ("2_1", "4_1", "8_2") else 30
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

    room["status"] = "playing"
    room["last_result"] = None
    room["rematch_votes"] = {}

    if room.get("game_type") == "halligalli":
        hg = HalliGalliEngine(players)
        room["game_state"] = {
            "players": players,
            "closed_piles": hg.closed_piles,
            "open_piles": hg.open_piles,
            "penalties": hg.penalties,
            "turn_idx": 0,
            "bell_round": 0,
            "last_event": {"msg": "게임을 시작합니다! 순서대로 카드를 뒤집어 주세요.", "type": "info", "ts": time.time()}
        }
    else:
        mode = room["mode"]
        engine = GoStopEngine(players, room["point"], mode=mode)
        first_bonuses = engine.captured[players[0]]["피"]
        init_action = None
        if first_bonuses:
            init_action = {
                "actor": players[0],
                "pairs": [],
                "msg": f"🎁 바닥에 깔린 보너스 패 {len(first_bonuses)}장을 선({players[0]})이 획득하고 덱에서 보충했습니다!",
                "ts": time.time()
            }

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
            "last_action": init_action
        }


def build_player_payload(room_id: str, room: dict, uid: str) -> dict:
    game_type = room.get("game_type", "gostop")
    spectators = room.get("spectators", [])
    is_spectator = (uid not in room["players"])

    base = {
        "room_id": room_id,
        "game_type": game_type,
        "host": room["host"],
        "mode": room["mode"],
        "max_players": room["max_players"],
        "players": room["players"],
        "spectators": spectators,
        "is_spectator": is_spectator,
        "point": room["point"],
        "status": room["status"],
        "last_result": room.get("last_result"),
        "rematch_votes": room.get("rematch_votes", {}),
        "chat_messages": room.get("chat_messages", [])[-40:]
    }
    if room["status"] not in ("playing", "finished") or not room.get("game_state"):
        return base

    gs = room["game_state"]
    players = gs["players"]
    current_turn = players[gs["turn_idx"]]
    is_my_turn = (not is_spectator) and (current_turn == uid) and (room["status"] == "playing")

    if game_type == "halligalli":
        anchor_uid = uid if (uid in players) else players[0]
        my_idx = players.index(anchor_uid)
        clockwise_players = players[my_idx:] + players[:my_idx]
        seats = {}
        for p in players:
            top_card = gs["open_piles"][p][-1] if gs["open_piles"][p] else None
            seats[p] = {
                "closedCount": len(gs["closed_piles"][p]),
                "openCount": len(gs["open_piles"][p]),
                "topCard": top_card,
                "penalties": gs["penalties"].get(p, 0)
            }
        base["halligalli"] = {
            "uid": uid,
            "anchorUid": anchor_uid,
            "isSpectator": is_spectator,
            "clockwisePlayers": clockwise_players,
            "currentTurn": current_turn,
            "isMyTurn": is_my_turn,
            "seats": seats,
            "lastEvent": gs.get("last_event")
        }
        return base

    # 고스톱 페이로드 (관전자는 손패 비공개 처리)
    mode = room["mode"]
    stop_target = 7 if mode == "맞고" else 3
    pending = gs.get("pending_choice")
    awaiting_gostop = gs.get("awaiting_gostop", False)
    scores = {p: calc_player_score(room, gs, p) for p in players}

    if is_spectator:
        opponents = list(players)
        my_hand = []
    else:
        my_idx = players.index(uid)
        opponents = players[my_idx + 1:] + players[:my_idx]
        my_hand = gs["hands"].get(uid, [])

    base["game"] = {
        "uid": uid,
        "isSpectator": is_spectator,
        "players": players,
        "opponents": opponents,
        "currentTurn": current_turn,
        "isMyTurn": is_my_turn,
        "stopTarget": stop_target,
        "scores": scores,
        "goCount": gs.get("go_count", {p: 0 for p in players}),
        "myHand": my_hand,
        "oppHandCounts": {o: len(gs["hands"].get(o, [])) for o in opponents},
        "board": gs["board"],
        "deckCount": len(gs["deck"]),
        "captured": gs["captured"],
        "pending": pending if (not is_spectator and pending and pending["player"] == uid and room["status"] == "playing") else None,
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


@app.get("/gostop")
async def serve_gostop():
    return FileResponse("static/gostop.html")


@app.get("/halligalli")
async def serve_halligalli():
    return FileResponse("static/halligalli.html")


@app.get("/education")
async def serve_education():
    return FileResponse("static/education.html")


@app.post("/api/login")
async def api_login(req: AuthRequest):
    uid = req.uid.strip()
    users, _ = load_json("data/users.json")
    if uid in users and users[uid]["pw"] == req.pw:
        ONLINE_USERS[uid] = time.time()
        return {
            "ok": True,
            "uid": uid,
            "money": users[uid].get("money", 100000),
            "halli_wins": users[uid].get("halli_wins", 0)
        }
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
        "halli_wins": 0,
        "friends": [],
        "invite": None,
        "last_seen": time.time()
    }
    save_json("data/users.json", users, sha, f"Create user: {uid}")
    ONLINE_USERS[uid] = time.time()
    return {"ok": True, "uid": uid, "money": 100000, "halli_wins": 0}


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

    room_list = []
    for rid, r in ROOMS.items():
        room_list.append({
            "room_id": rid,
            "game_type": r.get("game_type", "gostop"),
            "host": r["host"],
            "mode": r["mode"],
            "point": r["point"],
            "curr_players": len(r["players"]),
            "max_players": r["max_players"],
            "players": r["players"],
            "spectator_count": len(r.get("spectators", [])),
            "status": r["status"]
        })

    return {
        "money": me.get("money", 100000),
        "halli_wins": me.get("halli_wins", 0),
        "friends": friends_status,
        "invite": invite,
        "rooms": room_list
    }


@app.post("/api/invite")
async def api_invite(req: InviteRequest):
    if req.room_id not in ROOMS:
        raise HTTPException(status_code=404, detail="방이 존재하지 않습니다.")
    room = ROOMS[req.room_id]
    PENDING_INVITES[req.to_uid] = {
        "from": req.from_uid,
        "room_id": req.room_id,
        "game_type": room.get("game_type", "gostop"),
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
    if req.game_type == "halligalli":
        max_p = max(2, min(4, req.max_players))
        mode_name = f"할리갈리 {max_p}인"
    else:
        max_p = 2 if req.mode == "맞고" else 3
        mode_name = req.mode

    ROOMS[room_id] = {
        "game_type": req.game_type,
        "host": req.uid,
        "mode": mode_name,
        "max_players": max_p,
        "players": [req.uid],
        "spectators": [],
        "point": req.point,
        "status": "waiting",
        "game_state": None,
        "last_result": None,
        "rematch_votes": {},
        "chat_messages": []
    }
    return {"ok": True, "room_id": room_id}


@app.post("/api/rooms/join")
async def api_join_room(req: JoinRoomRequest):
    rid = req.room_id.strip().upper()
    if rid not in ROOMS:
        raise HTTPException(status_code=404, detail="유효하지 않은 방 코드입니다.")
    room = ROOMS[rid]
    if req.uid in room.get("spectators", []):
        room["spectators"].remove(req.uid)

    if req.uid not in room["players"]:
        if room["status"] != "waiting":
            raise HTTPException(status_code=400, detail="이미 게임이 진행 중인 방입니다. 관람하기를 이용해 주세요.")
        if len(room["players"]) >= room["max_players"]:
            raise HTTPException(status_code=400, detail="방 정원이 가득 찼습니다. 관람하기를 이용해 주세요.")
        room["players"].append(req.uid)

    PENDING_INVITES.pop(req.uid, None)
    await manager.broadcast_room_state(rid)
    return {"ok": True, "room_id": rid, "game_type": room.get("game_type", "gostop")}


@app.post("/api/rooms/spectate")
async def api_spectate_room(req: JoinRoomRequest):
    rid = req.room_id.strip().upper()
    if rid not in ROOMS:
        raise HTTPException(status_code=404, detail="유효하지 않은 방 코드입니다.")
    room = ROOMS[rid]
    if req.uid not in room["players"] and req.uid not in room.setdefault("spectators", []):
        room["spectators"].append(req.uid)
    PENDING_INVITES.pop(req.uid, None)
    await manager.broadcast_room_state(rid)
    return {"ok": True, "room_id": rid, "game_type": room.get("game_type", "gostop")}
# =========================================
# ◀ 여기부터 영어 교육 진도 및 연속 학습일(스트릭) API 추가
# =========================================
KST = timezone(timedelta(hours=9))


class EduCompleteRequest(BaseModel):
    uid: str
    mode: str  # "alphabet" 또는 "words"


def get_kst_today_str() -> str:
    return datetime.now(KST).strftime("%Y-%m-%d")


def get_kst_yesterday_str() -> str:
    return (datetime.now(KST) - timedelta(days=1)).strftime("%Y-%m-%d")


def compute_effective_streak(edu_data: dict) -> tuple[int, bool]:
    """오늘 학습 완료 여부와 현재 유효한 연속 학습일수 반환"""
    today = get_kst_today_str()
    yesterday = get_kst_yesterday_str()
    last_date = edu_data.get("last_date")
    streak = edu_data.get("streak", 0)

    if last_date == today:
        return streak, True
    elif last_date == yesterday:
        return streak, False
    else:
        return 0, False


@app.get("/api/edu/{uid}")
async def api_get_edu(uid: str):
    users, _ = load_json("data/users.json")
    if uid not in users:
        raise HTTPException(status_code=404, detail="사용자를 찾을 수 없습니다.")

    edu = users[uid].setdefault("edu", {"streak": 0, "last_date": None, "total_days": 0})
    eff_streak, completed_today = compute_effective_streak(edu)
    return {
        "uid": uid,
        "streak": eff_streak,
        "completed_today": completed_today,
        "last_date": edu.get("last_date"),
        "total_days": edu.get("total_days", 0)
    }


@app.post("/api/edu/complete")
async def api_complete_edu(req: EduCompleteRequest):
    uid = req.uid.strip()
    users, sha = load_json("data/users.json")
    if uid not in users:
        raise HTTPException(status_code=404, detail="사용자를 찾을 수 없습니다.")

    edu = users[uid].setdefault("edu", {"streak": 0, "last_date": None, "total_days": 0})
    today = get_kst_today_str()
    yesterday = get_kst_yesterday_str()
    last_date = edu.get("last_date")

    if last_date != today:
        if last_date == yesterday:
            edu["streak"] = edu.get("streak", 0) + 1
        else:
            edu["streak"] = 1
        edu["last_date"] = today
        edu["total_days"] = edu.get("total_days", 0) + 1
        save_json("data/users.json", users, sha, f"Edu complete ({req.mode}): {uid} -> {edu['streak']}d")

    return {
        "ok": True,
        "streak": edu["streak"],
        "completed_today": True,
        "total_days": edu["total_days"]
    }


# -----------------------------------------
# 할리갈리 게임 엔진 처리
# -----------------------------------------
def halli_check_five(gs: dict) -> bool:
    totals = {"strawberry": 0, "banana": 0, "lime": 0, "plum": 0}
    for p in gs["players"]:
        if gs["open_piles"][p]:
            top = gs["open_piles"][p][-1]
            totals[top["fruit"]] += top["count"]
    return any(cnt == 5 for cnt in totals.values())


def halli_next_turn(room_id: str, room: dict):
    gs = room["game_state"]
    players = gs["players"]
    n = len(players)

    for step in range(1, n + 1):
        cand_idx = (gs["turn_idx"] + step) % n
        cand_p = players[cand_idx]
        if len(gs["closed_piles"][cand_p]) > 0:
            gs["turn_idx"] = cand_idx
            return

    finish_halligalli_game(room_id, room)


def finish_halligalli_game(room_id: str, room: dict):
    gs = room["game_state"]
    players = gs["players"]

    score_map = {}
    for p in players:
        total_cards = len(gs["closed_piles"][p]) + len(gs["open_piles"][p])
        pen = gs["penalties"].get(p, 0)
        score_map[p] = {
            "cards": total_cards,
            "penalties": pen,
            "final_score": total_cards - pen
        }

    max_score = max(v["final_score"] for v in score_map.values())
    top_players = [p for p, v in score_map.items() if v["final_score"] == max_score]

    users, u_sha = load_json("data/users.json")
    has_user_update = False

    if len(top_players) == 1:
        winner = top_players[0]
        is_draw = False
        winner_label = f"{winner} 최종 우승!"
        LAST_WINNERS[room_id] = winner
        if not is_ai(winner) and winner in users:
            users[winner]["halli_wins"] = users[winner].get("halli_wins", 0) + 1
            has_user_update = True
    else:
        winner = None
        is_draw = True
        winner_label = f"공동 1위 ({', '.join(top_players)})"

    if has_user_update:
        save_json("data/users.json", users, u_sha, f"HalliGalli win: {winner}")

    wins_map = {
        p: ("∞" if is_ai(p) else users[p].get("halli_wins", 0) if p in users else 0)
        for p in players
    }

    room["last_result"] = {
        "game_type": "halligalli",
        "is_draw": is_draw,
        "winner": winner,
        "winner_label": winner_label,
        "details": score_map,
        "wins": wins_map,
        "summary": "최종 점수 = 획득 카드 수 - 실수 패널티(1회당 -1점)"
    }
    room["rematch_votes"] = {p: ("yes" if is_ai(p) else "pending") for p in players}
    room["status"] = "finished"


async def handle_halli_ring_bell(room_id: str, room: dict, ringer: str):
    gs = room["game_state"]
    gs["bell_round"] = gs.get("bell_round", 0) + 1

    if halli_check_five(gs):
        collected = []
        for p in gs["players"]:
            collected.extend(gs["open_piles"][p])
            gs["open_piles"][p] = []
        random.shuffle(collected)
        gs["closed_piles"][ringer] = collected + gs["closed_piles"][ringer]
        gs["last_event"] = {
            "msg": f"🔔 정답! {ringer}님이 가장 먼저 종을 쳐서 카드 {len(collected)}장을 획득했습니다!",
            "type": "bell_ok",
            "actor": ringer,
            "ts": time.time()
        }
        gs["turn_idx"] = gs["players"].index(ringer)
        active_with_cards = [p for p in gs["players"] if len(gs["closed_piles"][p]) > 0]
        if len(active_with_cards) <= 1:
            finish_halligalli_game(room_id, room)
    else:
        gs["penalties"][ringer] = gs["penalties"].get(ringer, 0) + 1
        gs["last_event"] = {
            "msg": f"❌ 땡! 5개가 아닙니다! {ringer}님 패널티 -1점 누적 (총 {gs['penalties'][ringer]}회 실수)",
            "type": "bell_fail",
            "actor": ringer,
            "ts": time.time()
        }


async def schedule_halli_ai_bell_if_five(room_id: str, expected_round: int):
    if room_id not in ROOMS:
        return
    room = ROOMS[room_id]
    if room.get("game_type") != "halligalli" or room["status"] != "playing":
        return

    gs = room["game_state"]
    ai_players = [p for p in gs["players"] if is_ai(p)]
    if not ai_players or not halli_check_five(gs):
        return

    await asyncio.sleep(random.uniform(1.15, 1.65))
    if room_id not in ROOMS or ROOMS[room_id]["status"] != "playing":
        return

    gs = ROOMS[room_id]["game_state"]
    if gs.get("bell_round") == expected_round and halli_check_five(gs):
        chosen_ai = random.choice(ai_players)
        await handle_halli_ring_bell(room_id, ROOMS[room_id], chosen_ai)
        await manager.broadcast_room_state(room_id)
        if ROOMS[room_id]["status"] == "playing":
            asyncio.create_task(process_halli_ai_turns(room_id))


async def process_halli_ai_turns(room_id: str):
    while room_id in ROOMS:
        room = ROOMS[room_id]
        if room.get("game_type") != "halligalli" or room["status"] != "playing":
            break

        gs = room["game_state"]
        curr_uid = gs["players"][gs["turn_idx"]]
        if not is_ai(curr_uid):
            break

        if halli_check_five(gs):
            await asyncio.sleep(1.3)
            if room_id not in ROOMS or ROOMS[room_id]["status"] != "playing":
                break
            gs = ROOMS[room_id]["game_state"]
            curr_uid = gs["players"][gs["turn_idx"]]
            if not is_ai(curr_uid):
                break

        await asyncio.sleep(0.95)
        if room_id not in ROOMS or ROOMS[room_id]["status"] != "playing":
            break

        gs = ROOMS[room_id]["game_state"]
        curr_uid = gs["players"][gs["turn_idx"]]
        if not is_ai(curr_uid):
            break

        if gs["closed_piles"][curr_uid]:
            card = gs["closed_piles"][curr_uid].pop()
            gs["open_piles"][curr_uid].append(card)
            gs["bell_round"] = gs.get("bell_round", 0) + 1
            gs["last_event"] = {
                "msg": f"🃏 {curr_uid}님이 [{FRUIT_KR[card['fruit']]} {card['count']}개] 오픈!",
                "type": "flip",
                "actor": curr_uid,
                "ts": time.time()
            }
            halli_next_turn(room_id, room)
            await manager.broadcast_room_state(room_id)

            if room["status"] == "playing" and halli_check_five(gs):
                asyncio.create_task(schedule_halli_ai_bell_if_five(room_id, gs["bell_round"]))
        else:
            halli_next_turn(room_id, room)
            await manager.broadcast_room_state(room_id)


# -----------------------------------------
# 고스톱 규칙 진행 헬퍼 함수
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
        gs["last_action"]["msg"] = "보너스 피를 획득하고 패를 1장 보충했습니다!"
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
    while drawn.startswith("bonus"):
        add_to_captured(gs["captured"], uid, [drawn])
        gs["last_action"]["msg"] += " + 덱에서 보너스 패 획득!"
        if not gs["deck"]:
            advance_turn_or_ask_gostop(room_id, room, uid)
            return
        drawn = gs["deck"].pop()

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
        if engine.get_total_pi_value(winner) >= 10:
            for loser in players:
                if loser != winner and engine.get_total_pi_value(loser) <= 5:
                    badges.append(f"{loser} 피박")

        badge_txt = f" ({', '.join(badges)})" if badges else ""
        summary_lines = [
            f"승자 {winner}님 기본 {winner_score}점{badge_txt} · 점당 {room['point']:,}원 정산"
        ]

        has_human_change = False
        for p_id, diff in money_changes.items():
            if not is_ai(p_id) and p_id in users:
                users[p_id]["money"] = users[p_id].get("money", 100000) + diff
                has_human_change = True
        if has_human_change:
            save_json("data/users.json", users, u_sha, f"Settle {mode}: winner {winner}")

        LAST_WINNERS[room_id] = winner
        winner_label = f"{winner} 승리!"

    balances = {
        p: ("∞" if is_ai(p) else (users[p].get("money", 100000) if p in users else 0))
        for p in players
    }

    room["last_result"] = {
        "game_type": "gostop",
        "is_draw": (winner is None),
        "winner": winner,
        "winner_label": winner_label,
        "winner_score": winner_score,
        "scores": all_scores,
        "changes": money_changes,
        "balances": balances,
        "summary": " / ".join(summary_lines)
    }
    room["rematch_votes"] = {p: ("yes" if is_ai(p) else "pending") for p in players}
    room["status"] = "finished"


def choose_ai_hand_card(gs: dict, ai_uid: str) -> str:
    hand = gs["hands"][ai_uid]
    for c in hand:
        if c.startswith("bonus"):
            return c

    board_months = {get_month(c): [b for b in gs["board"] if get_month(b) == get_month(c)] for c in gs["board"]}
    matching_cards = [c for c in hand if get_month(c) in board_months]

    if matching_cards:
        def match_gain(card):
            targets = board_months[get_month(card)]
            best_target_val = max(card_priority(t) for t in targets)
            return card_priority(card) + best_target_val + (20 if len(targets) == 3 else 0)
        return max(matching_cards, key=match_gain)

    return min(hand, key=card_priority)


async def process_ai_turns_if_needed(room_id: str):
    if room_id in ROOMS and ROOMS[room_id].get("game_type") == "halligalli":
        await process_halli_ai_turns(room_id)
        return

    while room_id in ROOMS:
        room = ROOMS[room_id]
        if room["status"] != "playing" or not room.get("game_state"):
            break

        gs = room["game_state"]
        players = gs["players"]
        curr_uid = players[gs["turn_idx"]]
        pending = gs.get("pending_choice")

        actor = pending["player"] if pending else curr_uid
        if not is_ai(actor):
            break

        await asyncio.sleep(0.9)
        if room_id not in ROOMS or ROOMS[room_id]["status"] != "playing":
            break

        gs = room["game_state"]
        pending = gs.get("pending_choice")
        awaiting_gostop = gs.get("awaiting_gostop", False)

        if pending and pending["player"] == actor:
            best_opt = max(pending["options"], key=card_priority)
            resolve_pending_choice(room_id, room, actor, best_opt)
            await manager.broadcast_room_state(room_id)

        elif awaiting_gostop and curr_uid == actor:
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
# 실시간 WebSocket 게임 & 관전 & 채팅 엔드포인트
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
            is_spectator = (uid not in room["players"])

            # 채팅은 플레이어와 관전자 모두 사용 가능
            if action == "chat":
                text = str(data.get("text", "")).strip()
                if text:
                    sender_label = f"👁️{uid}" if is_spectator else uid
                    room.setdefault("chat_messages", []).append({
                        "id": str(uuid.uuid4())[:8],
                        "sender": sender_label,
                        "raw_uid": uid,
                        "text": text[:120],
                        "ts": time.time()
                    })
                    if len(room["chat_messages"]) > 60:
                        room["chat_messages"] = room["chat_messages"][-60:]
                    await manager.broadcast_room_state(room_id)

            # 관전자가 대기중인 빈자리로 합류하기
            elif action == "join_seat" and is_spectator:
                if room["status"] == "waiting" and len(room["players"]) < room["max_players"]:
                    if uid in room.get("spectators", []):
                        room["spectators"].remove(uid)
                    room["players"].append(uid)
                    await manager.broadcast_room_state(room_id)

            elif action == "leave":
                if is_spectator:
                    if uid in room.get("spectators", []):
                        room["spectators"].remove(uid)
                    await manager.broadcast_room_state(room_id)
                    break

                human_players = [p for p in room["players"] if not is_ai(p) and p != uid]
                if room["host"] == uid or len(human_players) == 0:
                    del ROOMS[room_id]
                else:
                    if uid in room["players"]:
                        room["players"].remove(uid)
                    room["players"] = [p for p in room["players"] if not is_ai(p)]
                    room["status"] = "waiting"
                    room["game_state"] = None
                    room["rematch_votes"] = {}
                await manager.broadcast_room_state(room_id)
                break

            # 이하 액션은 실제 플레이어만 허용 (관전자 차단)
            elif is_spectator:
                continue

            elif action == "fill_ai_and_start" and uid == room["host"] and room["status"] == "waiting":
                needed = room["max_players"] - len(room["players"])
                for i in range(1, needed + 1):
                    ai_name = f"{AI_PREFIX}{i}"
                    while ai_name in room["players"]:
                        i += 1
                        ai_name = f"{AI_PREFIX}{i}"
                    room["players"].append(ai_name)
                init_new_game(room_id, room)
                await manager.broadcast_room_state(room_id)
                asyncio.create_task(process_ai_turns_if_needed(room_id))

            elif action == "rematch" and room["status"] == "finished":
                if uid in room.get("rematch_votes", {}):
                    room["rematch_votes"][uid] = "yes"
                    if all(room["rematch_votes"].get(p) == "yes" for p in room["players"]):
                        init_new_game(room_id, room)
                        await manager.broadcast_room_state(room_id)
                        asyncio.create_task(process_ai_turns_if_needed(room_id))
                    else:
                        await manager.broadcast_room_state(room_id)

            elif action == "start" and uid == room["host"] and len(room["players"]) == room["max_players"]:
                init_new_game(room_id, room)
                await manager.broadcast_room_state(room_id)
                asyncio.create_task(process_ai_turns_if_needed(room_id))

            # 할리갈리 실시간 액션
            elif room.get("game_type") == "halligalli" and room["status"] == "playing" and room.get("game_state"):
                gs = room["game_state"]
                players = gs["players"]
                current_turn = players[gs["turn_idx"]]

                if action == "halli_flip" and current_turn == uid:
                    if gs["closed_piles"][uid]:
                        card = gs["closed_piles"][uid].pop()
                        gs["open_piles"][uid].append(card)
                        gs["bell_round"] = gs.get("bell_round", 0) + 1
                        gs["last_event"] = {
                            "msg": f"🃏 {uid}님이 [{FRUIT_KR[card['fruit']]} {card['count']}개] 오픈!",
                            "type": "flip",
                            "actor": uid,
                            "ts": time.time()
                        }
                        halli_next_turn(room_id, room)
                        await manager.broadcast_room_state(room_id)

                        if room["status"] == "playing":
                            if halli_check_five(gs):
                                asyncio.create_task(schedule_halli_ai_bell_if_five(room_id, gs["bell_round"]))
                            asyncio.create_task(process_halli_ai_turns(room_id))

                elif action == "halli_bell" and uid in players:
                    await handle_halli_ring_bell(room_id, room, uid)
                    await manager.broadcast_room_state(room_id)
                    if room["status"] == "playing":
                        asyncio.create_task(process_halli_ai_turns(room_id))

            # 고스톱 실시간 액션
            elif room.get("game_type", "gostop") == "gostop" and room["status"] == "playing" and room.get("game_state"):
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
        if room_id in ROOMS and uid in ROOMS[room_id].get("spectators", []):
            ROOMS[room_id]["spectators"].remove(uid)
            await manager.broadcast_room_state(room_id)
