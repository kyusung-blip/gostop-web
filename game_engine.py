import random

class GoStopEngine:
    def __init__(self, players, point_value, mode="고스톱"):
        self.players = players
        self.mode = mode
        self.is_matgo = (mode == "맞고")
        self.point_value = point_value
        
        # 기본 48장 덱 생성
        self.deck = [f"{m}_{i}" for m in range(1, 13) for i in range(1, 5)]
        
        # 맞고 모드일 때 보너스 패 2장 추가
        if self.is_matgo:
            self.deck.extend(["bonus_2", "bonus_3"])
            
        random.shuffle(self.deck)
        
        self.hands = {p: [] for p in players}
        self.captured = {p: {"광": [], "열끗": [], "띠": [], "피": []} for p in players}
        self.board = []
        self.turn_idx = 0
        self.go_count = {p: 0 for p in players}
        self.shake_count = {p: 0 for p in players}
        self.deal_cards()

    def deal_cards(self):
        hand_count = 10 if self.is_matgo else 7
        board_count = 8 if self.is_matgo else 6
        
        for _ in range(hand_count):
            for p in self.players:
                self.hands[p].append(self.deck.pop())
        for _ in range(board_count):
            self.board.append(self.deck.pop())

    def get_stop_score(self):
        return 7 if self.is_matgo else 3

    def calculate_score(self, player):
        cap = self.captured[player]
        score = 0
        
        # 1. 광 점수
        kwang = cap["광"]
        if len(kwang) == 5:
            score += 15
        elif len(kwang) == 4:
            score += 4
        elif len(kwang) == 3:
            score += 2 if "12_1" in kwang else 3
            
        # 2. 열끗 점수 + 고도리
        yeol = cap["열끗"]
        if len(yeol) >= 5:
            score += len(yeol) - 4
        if {"2_1", "4_1", "8_2"}.issubset(set(yeol)):
            score += 5
            
        # 3. 띠 점수 + 홍단/청단/초단
        tti = cap["띠"]
        if len(tti) >= 5:
            score += len(tti) - 4
        if {"1_2", "2_2", "3_2"}.issubset(set(tti)): score += 3
        if {"6_2", "9_2", "10_2"}.issubset(set(tti)): score += 3
        if {"4_2", "5_2", "7_2"}.issubset(set(tti)): score += 3
        
        # 4. 피 점수
        pi_count = 0
        for c in cap["피"]:
            if c == "bonus_3":
                pi_count += 3
            elif c in ["11_2", "12_4", "9_1", "bonus_2"]:
                pi_count += 2
            else:
                pi_count += 1
                
        if pi_count >= 10:
            score += pi_count - 9
            
        score += self.go_count[player]
        
        multiplier = 1
        if self.go_count[player] >= 3:
            multiplier *= (2 ** (self.go_count[player] - 2))
        if self.shake_count[player] > 0:
            multiplier *= (2 ** self.shake_count[player])
            
        return score * multiplier

    def settle_money(self, winner):
        final_score = self.calculate_score(winner)
        results = {p: 0 for p in self.players}
        pibak_limit = 7 if self.is_matgo else 5
        
        for p in self.players:
            if p == winner:
                continue
            multiplier = 1
            loser_pi = sum(
                3 if c == "bonus_3" else (2 if c in ["11_2", "12_4", "9_1", "bonus_2"] else 1)
                for c in self.captured[p]["피"]
            )
            if loser_pi <= pibak_limit:
                multiplier *= 2
            if len(self.captured[winner]["광"]) >= 3 and len(self.captured[p]["광"]) == 0:
                multiplier *= 2
                
            pay = final_score * self.point_value * multiplier
            results[p] -= pay
            results[winner] += pay
            
        return results
