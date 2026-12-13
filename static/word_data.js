// 학년별 확장 가능한 영단어 매핑 테이블
const EDU_CURRICULUM = {
  grade1: {
    label: "초등학교 1학년 기초",
    alphabet: [
      { u: "A", l: "a", word: "Apple", kr: "사과", emoji: "🍎" },
      { u: "B", l: "b", word: "Bear", kr: "곰", emoji: "🐻" },
      { u: "C", l: "c", word: "Cat", kr: "고양이", emoji: "🐱" },
      { u: "D", l: "d", word: "Dog", kr: "강아지", emoji: "🐶" },
      { u: "E", l: "e", word: "Egg", kr: "달걀", emoji: "🥚" },
      { u: "F", l: "f", word: "Fish", kr: "물고기", emoji: "🐟" },
      { u: "G", l: "g", word: "Grape", kr: "포도", emoji: "🍇" },
      { u: "H", l: "h", word: "Hat", kr: "모자", emoji: "🧢" },
      { u: "I", l: "i", word: "Ice", kr: "얼음", emoji: "🧊" },
      { u: "J", l: "j", word: "Juice", kr: "주스", emoji: "🧃" },
      { u: "K", l: "k", word: "King", kr: "왕", emoji: "👑" },
      { u: "L", l: "l", word: "Lion", kr: "사자", emoji: "🦁" },
      { u: "M", l: "m", word: "Milk", kr: "우유", emoji: "🥛" },
      { u: "N", l: "n", word: "Nose", kr: "코", emoji: "👃" },
      { u: "O", l: "o", word: "Orange", kr: "오렌지", emoji: "🍊" },
      { u: "P", l: "p", word: "Pig", kr: "돼지", emoji: "🐷" },
      { u: "Q", l: "q", word: "Queen", kr: "여왕", emoji: "👸" },
      { u: "R", l: "r", word: "Rabbit", kr: "토끼", emoji: "🐰" },
      { u: "S", l: "s", word: "Sun", kr: "태양", emoji: "☀️" },
      { u: "T", l: "t", word: "Tiger", kr: "호랑이", emoji: "🐯" },
      { u: "U", l: "u", word: "Up", kr: "위쪽", emoji: "⬆️" },
      { u: "V", l: "v", word: "Van", kr: "승합차", emoji: "🚐" },
      { u: "W", l: "w", word: "Water", kr: "물", emoji: "💧" },
      { u: "X", l: "x", word: "Box", kr: "상자", emoji: "📦" },
      { u: "Y", l: "y", word: "Yellow", kr: "노란색", emoji: "💛" },
      { u: "Z", l: "z", word: "Zoo", kr: "동물원", emoji: "🦒" }
    ],
    wordCategories: {
      "🐾 동물": [
        { en: "Dog", kr: "강아지", emoji: "🐶" },
        { en: "Cat", kr: "고양이", emoji: "🐱" },
        { en: "Pig", kr: "돼지", emoji: "🐷" },
        { en: "Bear", kr: "곰", emoji: "🐻" },
        { en: "Lion", kr: "사자", emoji: "🦁" },
        { en: "Tiger", kr: "호랑이", emoji: "🐯" },
        { en: "Rabbit", kr: "토끼", emoji: "🐰" },
        { en: "Duck", kr: "오리", emoji: "🦆" },
        { en: "Fish", kr: "물고기", emoji: "🐟" },
        { en: "Bird", kr: "새", emoji: "🐦" }
      ],
      "🍎 과일·음식": [
        { en: "Apple", kr: "사과", emoji: "🍎" },
        { en: "Banana", kr: "바나나", emoji: "🍌" },
        { en: "Grape", kr: "포도", emoji: "🍇" },
        { en: "Orange", kr: "오렌지", emoji: "🍊" },
        { en: "Melon", kr: "멜론", emoji: "🍈" },
        { en: "Milk", kr: "우유", emoji: "🥛" },
        { en: "Bread", kr: "빵", emoji: "🍞" },
        { en: "Egg", kr: "달걀", emoji: "🥚" },
        { en: "Cake", kr: "케이크", emoji: "🎂" },
        { en: "Water", kr: "물", emoji: "💧" }
      ],
      "🌈 자연·색깔": [
        { en: "Sun", kr: "태양", emoji: "☀️" },
        { en: "Moon", kr: "달", emoji: "🌙" },
        { en: "Star", kr: "별", emoji: "⭐" },
        { en: "Tree", kr: "나무", emoji: "🌳" },
        { en: "Flower", kr: "꽃", emoji: "🌸" },
        { en: "Rain", kr: "비", emoji: "🌧️" },
        { en: "Snow", kr: "눈", emoji: "❄️" },
        { en: "Red", kr: "빨간색", emoji: "❤️" },
        { en: "Blue", kr: "파란색", emoji: "💙" },
        { en: "Yellow", kr: "노란색", emoji: "💛" }
      ],
      "🎒 생활·사물": [
        { en: "Book", kr: "책", emoji: "📘" },
        { en: "Bag", kr: "가방", emoji: "🎒" },
        { en: "Pen", kr: "펜", emoji: "🖊️" },
        { en: "Hat", kr: "모자", emoji: "🧢" },
        { en: "Bus", kr: "버스", emoji: "🚌" },
        { en: "Car", kr: "자동차", emoji: "🚗" },
        { en: "Cup", kr: "컵", emoji: "🥤" },
        { en: "Bed", kr: "침대", emoji: "🛏️" },
        { en: "Door", kr: "문", emoji: "🚪" },
        { en: "Ball", kr: "공", emoji: "⚽" }
      ]
    }
  }

  // 추후 2학년·3학년 추가 시 아래와 같이 확장 가능:
  // grade2: { label: "초등학교 2학년", alphabet: [...], wordCategories: { ... } }
};
