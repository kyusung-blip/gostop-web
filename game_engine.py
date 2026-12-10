import random

class GoStopEngine:
    def __init__(self, players, point_value, use_bonus=True):
        self.players = players
        self.is_matgo = (len(players) == 2)  # 2명이면 자동으로 '맞고' 모드
        self.point_value = point_value
        
        # 기본 48장 덱 생성
        self.deck = [f"{m}_{i}" for m in range(1, 13) for i in range(1, 5)]
        
        # 맞고일 경우 보너스 쌍피 2장 추가 (선택 사항)
        if self.is_matgo and use_bonus:
            self.deck.extend(["bonus_2", "bonus_3"])
            
        random.shuffle(self.deck)
        
        self.hands = {p: [] for p in players}
        self.captured = {p: {"광": [], "열끗": [], "띠": [], "피": []} for p in players}
        self.board = []
        self.turn_idx = 0
        self.go_count = {p: 0 for p in players}
        self.shake_count = {p: 0 for p in players}  # 흔들기/폭탄 배수
        self.deal_cards()

    def deal_cards(self):
        # 맞고: 각 10장, 바닥 8장 / 3인 고스톱: 각 7장, 바닥 6장
        hand_count = 10 if self.is_matgo else 7
        board_count = 8 if self.is_matgo else 6
        
        for _ in range(hand_count):
            for p in self.players:
                self.hands[p].append(self.deck.pop())
        for _ in range(board_count):
            self.board.append(self.deck.pop())

    def get_stop_score(self):
        """스톱 가능한 최소 점수 (맞고 7점, 고스톱 3점)"""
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
        
        # 4. 피 점수 (쌍피 2장, 쓰리피 3장 계산)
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
            
        # 고(Go) 점수 합산
        score += self.go_count[player]
        
        # 배수 적용 (3고 이상 2배씩 + 흔들기/폭탄 배수)
        multiplier = 1
        if self.go_count[player] >= 3:
            multiplier *= (2 ** (self.go_count[player] - 2))
        if self.shake_count[player] > 0:
            multiplier *= (2 ** self.shake_count[player])
            
        return score * multiplier

    def settle_money(self, winner):
        """게임 종료 후 정산 금액 계산 (맞고/고스톱 피박 기준 자동 분기)"""
        final_score = self.calculate_score(winner)
        results = {p: 0 for p in self.players}
        
        # 피박 기준: 맞고는 7장 이하, 3인 고스톱은 5장 이하
        pibak_limit = 7 if self.is_matgo else 5
        
        for p in self.players:
            if p == winner:
                continue
            multiplier = 1
            
            # 패자의 피 개수 계산
            loser_pi = sum(
                3 if c == "bonus_3" else (2 if c in ["11_2", "12_4", "9_1", "bonus_2"] else 1)
                for c in self.captured[p]["피"]
            )
            if loser_pi <= pibak_limit:
                multiplier *= 2
                
            # 광박 체크
            if len(self.captured[winner]["광"]) >= 3 and len(self.captured[p]["광"]) == 0:
                multiplier *= 2
                
            pay = final_score * self.point_value * multiplier
            results[p] -= pay
            results[winner] += pay
            
        return results
