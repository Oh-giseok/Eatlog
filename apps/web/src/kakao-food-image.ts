// Only generic illustrations. Never build a URL from an external place name or ID.
type Rule = readonly [RegExp, ...string[]];

// Import only URLs. Vite gives each production image a content hash.
const photosByPath = import.meta.glob<string>('./food-examples/*.webp', {
  eager: true, query: '?url', import: 'default',
});

const dishes: Rule[] = [
  [/순대국|순댓국|순대/, 'menu-special-1'],
  [/국밥|해장국|설렁탕|곰탕|갈비탕/, 'menu-special-0', 'menu-special-1'],
  [/수육|보쌈|족발/, 'menu-special-2'],
  [/삼계탕|백숙/, 'batch-asian-6'],
  [/찌개|순두부|두부전골/, 'batch-asian-1'],
  [/비빔밥|나물밥/, 'batch-asian-0'],
  [/냉면|막국수/, 'batch-asian-4'],
  [/떡볶이|분식|김밥/, 'batch-asian-5'],
  [/초밥|스시|오마카세/, 'menu-special-3'],
  [/횟집|사시미|이자카야|해산물|해물회/, 'batch-asian-7'],
  [/덮밥|카이센동/, 'batch-asian-8'],
  [/라멘|라면/, 'batch-asian-12'],
  [/소바|모밀/, 'batch-asian-11'],
  [/우동|칼국수|국수/, 'batch-asian-10', 'batch-asian-13'],
  [/짜장|자장면/, 'menu-chinese-0'],
  [/짬뽕/, 'menu-chinese-1'],
  [/볶음밥/, 'menu-chinese-2'],
  [/탕수육/, 'menu-chinese-3'],
  [/마파두부/, 'batch-asian-16'],
  [/만두|딤섬/, 'batch-asian-17', 'batch-asian-18'],
  [/볶음면|야키소바|팟타이/, 'batch-asian-14'],
  [/파스타|스파게티/, 'batch-western-0', 'batch-western-16'],
  [/피자/, 'batch-western-1', 'batch-western-7'],
  [/버거/, 'batch-western-4', 'batch-western-10'],
  [/샐러드|포케/, 'batch-western-5', 'batch-western-11'],
  [/브런치|토스트|샌드위치/, 'batch-western-9', 'batch-western-15'],
  [/치킨|통닭/, 'suwon-western-01-2'],
  [/불고기/, 'batch-asian-2'],
  [/스테이크|한우|삼겹|갈비|구이|고깃집|육류/, 'batch-western-2', 'menu-special-4'],
];

const cuisines: Rule[] = [
  [/호프|주점|술집|맥주|포차/, 'suwon-western-01-2', 'batch-asian-17'],
  [/중식|중국|반점|중화/, 'menu-chinese-0', 'menu-chinese-1', 'menu-chinese-3'],
  [/일식|일본/, 'batch-asian-8', 'batch-asian-12', 'menu-special-3'],
  [/양식|이탈리|레스토랑/, 'batch-western-0', 'batch-western-2', 'batch-western-16'],
  [/한식|백반|정식/, 'batch-asian-0', 'batch-asian-1', 'batch-asian-2'],
];

export function kakaoFoodImage(id: string, name: string, category: string | null): string {
  const labels = [...(category ?? '').split('>').reverse(), name].map(s => s.replace(/\s+/g, ''));
  for (const rules of [dishes, cuisines]) {
    for (const label of labels) {
      const match = rules.find(([pattern]) => pattern.test(label));
      if (!match) continue;
      const [, ...photos] = match;
      let hash = 0;
      for (const char of id) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
      return photosByPath[`./food-examples/${photos[hash % photos.length]}.webp`] ?? '/images/eatlog-banner-01.webp';
    }
  }
  return '/images/eatlog-banner-01.webp';
}
