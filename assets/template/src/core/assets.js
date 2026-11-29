// 素材都登记在 assets.json。代码里只写 ID，不写文件名（EN-06）：
//   图片      → 以 ID 为键；按网格切的图用同一个键，第几格就是帧号
//   声音      → voice.<语言>.<台词键>、sfx.<ID>、music.<ID>
// 在 Preload 的 preload() 里调用一次，把清单上的文件全部排进加载队列。
export function queueAll(scene) {
  const manifest = scene.cache.json.get('assets') || {};
  for (const [id, item] of Object.entries(manifest.images || {})) {
    if (!item.file) continue;                                   // source 是 code 的图在运行时生成，没有文件
    if (item.grid) scene.load.spritesheet(id, item.file, { frameWidth: item.cell[0], frameHeight: item.cell[1] });
    else scene.load.image(id, item.file);
  }
  const audio = manifest.audio || {};
  for (const [code, lines] of Object.entries(audio.lines || {})) {
    for (const [key, line] of Object.entries(lines)) scene.load.audio(`voice.${code}.${key}`, line.file);
  }
  for (const [id, item] of Object.entries(audio.sfx || {})) scene.load.audio(`sfx.${id}`, item.file);
  for (const [id, item] of Object.entries(audio.music || {})) scene.load.audio(`music.${id}`, item.file);
}

// 用了自带字体文件时，先把字体载入再用它写字，否则第一帧会先画出回退字体
export async function loadFonts(scene) {
  const fonts = (scene.cache.json.get('assets') || {}).fonts || [];
  await Promise.all(fonts.map(async (font) => {
    const face = new FontFace(font.family, `url(${font.file})`);
    await face.load();
    document.fonts.add(face);
  }));
}
