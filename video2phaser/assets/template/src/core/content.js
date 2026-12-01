// 文案只来自 content.json，代码里不写台词（EN-01）。
// 按语言取键：加一门语言是加数据，不是改代码（LG-02）。
let content = null;
let lang = null;

// Boot 场景读完 content.json 后调用一次
export function initContent(scene) {
  content = scene.cache.json.get('content');
  const languages = content.languages || [content.defaultLanguage || 'zh-Hans'];
  const wanted = new URLSearchParams(location.search).get('lang');   // 地址后加 ?lang=en 可以临时切语言
  lang = languages.includes(wanted) ? wanted : (content.defaultLanguage || languages[0]);
  document.title = (content.title && content.title[lang]) || '游戏';
}

export const getLang = () => lang;

// 游戏标题（各语言一份）和关卡数据
export const title = () => (content.title && content.title[lang]) || '';
export const levels = () => content.levels || [];

// voice 为 none：这个游戏不配音（或还没配）。这时 say() 不报警，按字数估一个时长。
export const voiceEnabled = () => content.voice !== 'none';

// 取一句文案。键就是 assets.json 里语音文件的名字，所以台词、文字、语音用的是同一个键（EN-06）。
export function t(key) {
  const table = (content.strings && content.strings[lang]) || {};
  if (Object.prototype.hasOwnProperty.call(table, key)) return table[key];
  // 缺了就大声报出来，不悄悄换成别的语言（LG-01 不做无声回退）
  console.error(`[content] ${lang} 缺少文案键：${key}`);
  return key;
}
