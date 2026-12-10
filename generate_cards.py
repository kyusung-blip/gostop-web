import os
from PIL import Image, ImageDraw, ImageFont

os.makedirs("cards", exist_ok=True)

# 1~12월 데이터: (이름, 배경색, [패4장의 타입])
MONTH_DATA = {
    1: ("1월 송학", "#D32F2F", ["광", "홍단", "피", "피"]),
    2: ("2월 매조", "#E91E63", ["열끗(새)", "홍단", "피", "피"]),
    3: ("3월 벚꽃", "#F48FB1", ["광", "홍단", "피", "피"]),
    4: ("4월 흑싸리", "#424242", ["열끗(새)", "초단", "피", "피"]),
    5: ("5월 난초", "#388E3C", ["열끗", "초단", "피", "피"]),
    6: ("6월 모란", "#7B1FA2", ["열끗", "청단", "피", "피"]),
    7: ("7월 홍싸리", "#C62828", ["열끗", "초단", "피", "피"]),
    8: ("8월 공산", "#1976D2", ["광", "열끗(새)", "피", "피"]),
    9: ("9월 국화", "#FBC02D", ["열끗(쌍피가능)", "청단", "피", "피"]),
    10: ("10월 단풍", "#E64A19", ["열끗", "청단", "피", "피"]),
    11: ("11월 오동", "#212121", ["광", "쌍피", "피", "피"]),
    12: ("12월 비", "#00796B", ["비광", "열끗(새)", "비띠", "쌍피"]),
}

def create_cards():
    for month, (name, color, types) in MONTH_DATA.items():
        for idx, c_type in enumerate(types, 1):
            img = Image.new("RGB", (100, 150), color="#FFF8E7")
            draw = ImageDraw.Draw(img)
            
            # 테두리 및 상단 월 표시
            draw.rectangle([2, 2, 97, 147], outline=color, width=4)
            draw.rectangle([2, 2, 97, 35], fill=color)
            
            # 텍스트 그리기 (한글 폰트 경로가 없으면 기본 영문/숫자 표기 권장)
            draw.text((10, 10), f"{month}M - #{idx}", fill="white")
            draw.text((15, 65), f"[{c_type}]", fill="black")
            
            # 광/쌍피 강조 표시
            if "광" in c_type:
                draw.ellipse([35, 100, 65, 130], fill="gold", outline="red")
                draw.text((43, 108), "光", fill="red")
            elif "쌍피" in c_type:
                draw.text((30, 110), "x2", fill="red")

            img.save(f"cards/{month}_{idx}.png")
    print("48장 화투패 생성 완료!")

if __name__ == "__main__":
    create_cards()
