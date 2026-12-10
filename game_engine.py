import random

class GoStopEngine:
    def __init__(self, players, point_value):
        self.players = players  # [방장ID, 참여자1, (참여자2)]
        self.point_value = point_value  # 500, 1000, 5000
        self.deck = [f"{m}_{i}" for m in range(1, 13) for i in range(1, 5)]
        random.shuffle(self.deck)
        
        self.hands = {p: [] for p in players}
        self.captured = {p: {"광": [], "열끗": [], "띠": [], "피": []} for p in players}
        self.board = []
        self.turn_idx = 0  # 맨 처음은 방 생성자(0번 인덱스) 시작
        self.go_count = {p: 0 for p in players}
        self.deal_cards()

    def deal_cards(self):
        # 2인 맞고: 각 10장, 바닥 8장 / 3인 고스톱: 각 7장, 바닥 6장
        hand_count = 10 if len(self.players) == 2 else 7
        board_count = 8 if len(self.players) == 2 else 6
        
        for _ in range(hand_count):
            for p in self.players:
                self.hands[p].append(self.deck.pop())
        for _ in range(board_count):
            self.board.append(self.deck.pop())

    def calculate_score(self, player):
        cap = self.captured[player]
        score = 0
        
        # 1. 광 점수 (3광 3점, 비광 포함 3광 2점, 4광 4점, 5광 15점)
        kwang = cap["광"]
        if len(kwang) == 5:
            score += 15
        elif len(kwang) == 4:
            score += 4
        elif len(kwang) == 3:
            score += 2 if "12_1" in kwang else 3
            
        # 2. 열끗 점수 (5장부터 1점씩 + 고도리 5점)
        yeol = cap["열끗"]
        if len(yeol) >= 5:
            score += len(yeol) - 4
        if {"2_1", "4_1", "8_2"}.issubset(set(yeol)):  # 2월, 4월, 8월 새
            score += 5
            
        # 3. 띠 점수 (5장부터 1점씩 + 홍단/청단/초단 각 3점)
        tti = cap["띠"]
        if len(tti) >= 5:
            score += len(tti) - 4
        if {"1_2", "2_2", "3_2"}.issubset(set(tti)): score += 3  # 홍단
        if {"6_2", "9_2", "10_2"}.issubset(set(tti)): score += 3 # 청단
        if {"4_2", "5_2", "7_2"}.issubset(set(tti)): score += 3  # 초단
        
        # 4. 피 점수 (쌍피는 2장으로 계산, 10장부터 1점씩)
        pi_count = sum(2 if c in ["11_2", "12_4", "9_1"] else 1 for c in cap["피"])
        if pi_count >= 10:
            score += pi_count - 9
            
        # 고(Go) 보너스
        score += self.go_count[player]
        if self.go_count[player] >= 3:
            score *= (2 ** (self.go_count[player] - 2))
            
        return score

    def settle_money(self, winner):
        """게임 종료 후 정산 금액 계산 (피박/광박 포함)"""
        base_score = self.calculate_score(winner)
        results = {p: 0 for p in self.players}
        
        for p in self.players:
            if p == winner:
                continue
            multiplier = 1
            # 피박 체크 (승자가 피로 점수 냈는데 패자가 피 5장 이하)
            loser_pi = len(self.captured[p]["피"])
            if loser_pi <= 5:
                multiplier *= 2
            # 광박 체크 (승자가 광으로 점수 냈는데 패자가 광 0장)
            if len(self.captured[winner]["광"]) >= 3 and len(self.captured[p]["광"]) == 0:
                multiplier *= 2
                
            pay = base_score * self.point_value * multiplier
            results[p] -= pay
            results[winner] += pay
            
        return results
