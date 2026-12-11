import random
from typing import List, Dict

# 표준 50장 화투패 구성
ALL_CARDS = [
    f"{m}_{i}" for m in range(1, 13) for i in range(1, 5)
] + ["bonus_2", "bonus_3"]


class GoStopEngine:
    def __init__(self, players: List[str], point_value: int = 500, mode: str = "맞고"):
        self.players = players
        self.point_value = point_value
        self.mode = mode  # "맞고" (2인) 또는 "고스톱" (3인)

        self.deck = ALL_CARDS.copy()
        random.shuffle(self.deck)

        self.hands: Dict[str, List[str]] = {p: [] for p in players}
        self.board: List[str] = []
        self.captured: Dict[str, Dict[str, List[str]]] = {
            p: {"광": [], "열끗": [], "띠": [], "피": []} for p in players
        }
        self.go_count: Dict[str, int] = {p: 0 for p in players}

        self._deal_cards()

    def _deal_cards(self):
        if self.mode == "맞고" and len(self.players) == 2:
            # 2인 맞고: 각 10장씩 분배, 바닥 8장
            for _ in range(10):
                for p in self.players:
                    self.hands[p].append(self.deck.pop())
            for _ in range(8):
                self.board.append(self.deck.pop())
        else:
            # 3인 고스톱: 각 7장씩 분배, 바닥 6장
            for _ in range(7):
                for p in self.players:
                    self.hands[p].append(self.deck.pop())
            for _ in range(6):
                self.board.append(self.deck.pop())

        # 패 분배 직후: 바닥 장판에 보너스 패가 깔려 있으면 선(players[0])에게 주고 덱에서 보충
        first_player = self.players[0]
        while True:
            board_bonuses = [c for c in self.board if c.startswith("bonus")]
            if not board_bonuses:
                break
            for b_card in board_bonuses:
                self.board.remove(b_card)
                self.captured[first_player]["피"].append(b_card)
                if self.deck:
                    self.board.append(self.deck.pop())

    def calculate_score(self, player: str) -> int:
        cap = self.captured[player]
        score = 0

        # 1. 광 점수 계산 (비광 12_1 포함 여부 체크)
        gwangs = cap["광"]
        g_cnt = len(gwangs)
        if g_cnt == 5:
            score += 15
        elif g_cnt == 4:
            score += 4
        elif g_cnt == 3:
            score += 2 if "12_1" in gwangs else 3

        # 2. 열끗 점수 및 고도리(2_1, 4_1, 8_2) 체크
        animals = cap["열끗"]
        if len(animals) >= 5:
            score += (len(animals) - 4)
        if {"2_1", "4_1", "8_2"}.issubset(set(animals)):
            score += 5

        # 3. 띠 점수 및 홍단/청단/초단 체크
        ribbons = cap["띠"]
        if len(ribbons) >= 5:
            score += (len(ribbons) - 4)
        r_set = set(ribbons)
        if {"1_2", "2_2", "3_2"}.issubset(r_set):  # 홍단
            score += 3
        if {"6_2", "9_2", "10_2"}.issubset(r_set):  # 청단
            score += 3
        if {"4_2", "5_2", "7_2"}.issubset(r_set):  # 초단 (12_3 비띠 제외)
            score += 3

        # 4. 피 점수 (쌍피 2장, bonus_3 쓰리피 3장 계산)
        pi_cards = cap["피"]
        pi_val = 0
        for c in pi_cards:
            if c == "bonus_3":
                pi_val += 3
            elif c in ("11_4", "12_4", "9_1", "bonus_2"):
                pi_val += 2
            else:
                pi_val += 1

        if pi_val >= 10:
            score += (pi_val - 9)

        # 5. 고(GO) 기본 추가 점수
        gos = self.go_count[player]
        if gos >= 1:
            score += gos

        return score

    def get_total_pi_value(self, player: str) -> int:
        pi_val = 0
        for c in self.captured[player]["피"]:
            if c == "bonus_3":
                pi_val += 3
            elif c in ("11_4", "12_4", "9_1", "bonus_2"):
                pi_val += 2
            else:
                pi_val += 1
        return pi_val

    def settle_money(self, winner: str) -> Dict[str, int]:
        """승자 기준 점수 및 고박/광박/피박/멍따 배수를 적용하여 정산 금액 계산"""
        base_score = self.calculate_score(winner)
        gos = self.go_count[winner]

        # 3고 이상 배수 (3고: 2배, 4고: 4배, 5고: 8배...)
        mult = 1
        if gos >= 3:
            mult *= (2 ** (gos - 2))

        # 멍따 (열끗 7장 이상 2배)
        if len(self.captured[winner]["열끗"]) >= 7:
            mult *= 2

        changes = {p: 0 for p in self.players}
        winner_gwang_cnt = len(self.captured[winner]["광"])
        winner_pi_val = self.get_total_pi_value(winner)

        for p in self.players:
            if p == winner:
                continue
            p_mult = mult
            # 광박: 승자가 3광 이상이고 패자가 0광일 때 2배
            if winner_gwang_cnt >= 3 and len(self.captured[p]["광"]) == 0:
                p_mult *= 2
            # 피박: 승자가 10피 이상이고 패자가 5피 이하일 때 2배
            if winner_pi_val >= 10 and self.get_total_pi_value(p) <= 5:
                p_mult *= 2

            pay = base_score * p_mult * self.point_value
            changes[p] -= pay
            changes[winner] += pay

        return changes
