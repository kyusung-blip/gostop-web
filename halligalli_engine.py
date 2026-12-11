import random
from typing import List, Dict

FRUITS = ["strawberry", "banana", "lime", "plum"]
# 표준 할리갈리 56장 구성 (각 과일별 1개x5장, 2개x3장, 3개x3장, 4개x2장, 5개x1장 = 14장 x 4종)
COUNTS_PER_FRUIT = [1, 1, 1, 1, 1, 2, 2, 2, 3, 3, 3, 4, 4, 5]


class HalliGalliEngine:
    def __init__(self, players: List[str]):
        self.players = list(players)
        self.deck = self._build_deck()
        random.shuffle(self.deck)

        self.closed_piles: Dict[str, List[dict]] = {p: [] for p in self.players}
        self.open_piles: Dict[str, List[dict]] = {p: [] for p in self.players}
        self.penalties: Dict[str, int] = {p: 0 for p in self.players}

        # 인원수대로 56장 균등 분배
        for idx, card in enumerate(self.deck):
            p = self.players[idx % len(self.players)]
            self.closed_piles[p].append(card)

    def _build_deck(self) -> List[dict]:
        cards = []
        cid = 1
        for fruit in FRUITS:
            for cnt in COUNTS_PER_FRUIT:
                cards.append({"id": cid, "fruit": fruit, "count": cnt})
                cid += 1
        return cards

    def get_top_fruits(self) -> Dict[str, int]:
        """각 플레이어의 맨 위 공개된 카드만 합산하여 과일별 총 개수 반환"""
        totals = {f: 0 for f in FRUITS}
        for p in self.players:
            if self.open_piles[p]:
                top = self.open_piles[p][-1]
                totals[top["fruit"]] += top["count"]
        return totals

    def has_five_of_any_fruit(self) -> bool:
        totals = self.get_top_fruits()
        return any(cnt == 5 for cnt in totals.values())

    def collect_all_open_cards(self, winner: str) -> int:
        """종을 정확히 친 플레이어가 모든 오픈 카드를 가져가 자신의 뒷면 더미 맨 아래에 넣음"""
        collected = []
        for p in self.players:
            collected.extend(self.open_piles[p])
            self.open_piles[p] = []
        random.shuffle(collected)
        # pop()이 맨 위를 뽑으므로, 맨 아래에 넣기 위해 리스트 앞쪽에 추가
        self.closed_piles[winner] = collected + self.closed_piles[winner]
        return len(collected)

    def calculate_final_scores(self) -> Dict[str, dict]:
        """최종 점수 = (보유 총 카드 수) - (잘못 종 친 횟수 x 1점)"""
        results = {}
        for p in self.players:
            total_cards = len(self.closed_piles[p]) + len(self.open_piles[p])
            pen = self.penalties.get(p, 0)
            final_score = total_cards - pen
            results[p] = {
                "cards": total_cards,
                "penalties": pen,
                "score": final_score
            }
        return results
