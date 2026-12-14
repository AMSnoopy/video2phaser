import { GAME } from '../config.js';
import { t } from './content.js';
import { dur } from './flow.js';

// 文字样式集中在这里。用系统字体：不用带字体文件，中文也不缺字。
const FONT = '"PingFang SC", "Microsoft YaHei", "Noto Sans SC", "Helvetica Neue", Arial, sans-serif';
const base = { fontFamily: FONT, align: 'center', stroke: '#1b2a4a', strokeThickness: 6 };
export const TEXT = {
  title: { ...base, fontSize: '72px', fontStyle: 'bold', color: '#ffffff', strokeThickness: 8 },
  banner: { ...base, fontSize: '52px', fontStyle: 'bold', color: '#ffffff', strokeThickness: 7 },
  body: { ...base, fontSize: '36px', color: '#ffffff' },
  hud: { ...base, fontSize: '32px', fontStyle: 'bold', color: '#ffffff' },
};

// 渲染倍率：画布按"设计分辨率 × RENDER_SCALE"出图，镜头放大同样的倍数（designCamera），游戏里的坐标照旧用设计分辨率。
// 屏幕的像素密度大于 1（系统缩放 125%、150%、200%），或者窗口比设计分辨率大的时候，
// 只按设计分辨率出图会被屏幕拉伸，字和圆角发虚。只在启动时算一次；上限 2，再高像素太多，帧率会掉。
function pickRenderScale() {
  const w = document.documentElement.clientWidth || GAME.width;
  const h = document.documentElement.clientHeight || GAME.height;
  const fit = Math.min(w / GAME.width, h / GAME.height);
  const need = (window.devicePixelRatio || 1) * fit;
  return need >= 1.75 ? 2 : need >= 1.25 ? 1.5 : 1;
}
export const RENDER_SCALE = pickRenderScale();

// 每个场景的镜头：放大到渲染倍率，对准设计画面的中心。在场景 create() 的开头调用一次，返回这个镜头。
// 它的基准缩放是 RENDER_SCALE，不是 1：拉近、推远在它上面乘（cam.zoomTo(RENDER_SCALE * 1.4, 600)），
// 回到原样用 cam.setZoom(RENDER_SCALE)，别写 setZoom(1)。
export function designCamera(scene) {
  const cam = scene.cameras.main;
  cam.setZoom(RENDER_SCALE).centerOn(GAME.width / 2, GAME.height / 2);
  return cam;
}

// 图片的点击区：以图片中心为原点，宽高按"显示出来的像素"给（设计分辨率里的像素，跟着图片的缩放走）。
// 别写 setSize(w, h) + setInteractive(new Phaser.Geom.Rectangle(0, 0, w, h))：
// 那个矩形是按贴图像素量的，没乘缩放（512 的贴图缩到 0.4，写 220 实际只有 88 像素宽），原点又是贴图的左上角。
// 一换贴图，尺寸和原点就被重置成新贴图的一半（setTexture / setFrame 都会），矩形整个挪到左上角：
// 看得见一大块，点得中的只剩一小块，正中间点了没反应。
// 要点击区比图片大（手指好点），把宽高写大一点；和别的可点的东西叠着，叠住的那块归层数高的。
export function centeredHit(img, width, height) {
  const rect = new Phaser.Geom.Rectangle(-width / 2, -height / 2, width, height);
  // lx、ly 是贴图像素，从贴图左上角量起：减去原点就是离中心的距离，再乘缩放换成显示出来的像素
  const inside = (r, lx, ly, o) => r.contains((lx - o.displayOriginX) * o.scaleX, (ly - o.displayOriginY) * o.scaleY);
  img.setInteractive(rect, inside);
  return img;
}

const INK = 0x1b2a4a;

// 文字都按渲染倍率出图（setResolution）：小字才不糊。自己 add.text 的也要加。
// 写一句文案（键来自 content.json）
export const label = (scene, x, y, key, style = TEXT.body) =>
  scene.add.text(x, y, t(key), style).setOrigin(0.5).setResolution(RENDER_SCALE);

// 写一个算出来的字符串：分数、第几关这类数字
export const text = (scene, x, y, str, style = TEXT.body) =>
  scene.add.text(x, y, String(str), style).setOrigin(0.5).setResolution(RENDER_SCALE);

// 按钮 = 圆角底 + 字。按下就缩一下、响一声；松开才触发。
// 点击区域不小于 80×80：画面上再小的按钮，手指也点得到（EN-03）。
export function button(scene, { x, y, width = 260, height = 96, text: key, onClick, fill = 0xffb703, color = '#3b2a00' }) {
  const keyBg = `ui-button-${fill}-${width}-${height}`;
  if (!scene.textures.exists(keyBg)) {
    const g = scene.make.graphics({ add: false });
    g.fillStyle(INK, 0.35); g.fillRoundedRect(0, 10, width, height, height * 0.35);      // 底部一道深色：立体感
    g.fillStyle(fill, 1); g.fillRoundedRect(0, 0, width, height, height * 0.35);
    g.generateTexture(keyBg, width, height + 10);
    g.destroy();
  }
  const audio = scene.registry.get('audio');
  const bg = scene.add.image(0, 0, keyBg);
  const txt = scene.add.text(0, -2, t(key), { ...TEXT.body, color, stroke: undefined, strokeThickness: 0 })
    .setOrigin(0.5).setResolution(RENDER_SCALE);
  const c = scene.add.container(x, y, [bg, txt]);
  const hitW = Math.max(width, 80);
  const hitH = Math.max(height, 80);
  // 命中区用左上原点：Phaser 判定时会把局部点加上 displayOrigin（setSize 之后居中，正好是宽高的一半）。
  // 写成居中的矩形，按钮就只有左上那一块点得到。
  const hitArea = new Phaser.Geom.Rectangle(0, 0, hitW, hitH);
  const insideRect = new Phaser.Geom.Rectangle(-hitW / 2, -hitH / 2, hitW, hitH);
  c.setSize(hitW, hitH);
  c.setInteractive(hitArea, Phaser.Geom.Rectangle.Contains);

  let enabled = true;
  // 松开时指针还在按钮里吗：和 Phaser 自己的判定是同一套算法，镜头缩放、平移、放进界面层都对得上
  const inside = (pointer) => {
    const cam = scene.cameras.main;
    const sx = cam.scrollX * c.scrollFactorX - cam.scrollX;
    const sy = cam.scrollY * c.scrollFactorY - cam.scrollY;
    const p = c.getWorldTransformMatrix().applyInverse(pointer.worldX + sx, pointer.worldY + sy);
    return Phaser.Geom.Rectangle.Contains(insideRect, p.x, p.y);
  };
  c.on('pointerdown', () => {
    if (!enabled) return;
    audio.sfx('tap');
    scene.tweens.add({ targets: c, scaleX: 0.92, scaleY: 0.92, duration: dur(60), ease: 'Quad.easeOut' });
    scene.input.once('pointerup', (pointer) => {
      scene.tweens.add({ targets: c, scaleX: 1, scaleY: 1, duration: dur(140), ease: 'Back.easeOut' });
      if (enabled && inside(pointer)) onClick();
    });
  });

  return Object.assign(c, {
    // 看得见和点得了是两回事：禁用要同时管住点击（pitfalls）
    setEnabled: (on) => {
      enabled = on;
      if (on) c.setInteractive(hitArea, Phaser.Geom.Rectangle.Contains);
      else c.disableInteractive();
      c.setAlpha(on ? 1 : 0.5);
    },
    setLabel: (newKey) => txt.setText(t(newKey)),
  });
}

// 界面层：按钮、分数、标题这些"钉在屏幕上"的东西都放进来（用下面的 toHud）。
// 镜头拉近、平移时场景跟着变，界面层每帧做反向补偿，留在屏幕原位、大小不变。
// 只写 setScrollFactor(0) 是不够的：它只挡得住平移，挡不住缩放。
export function hud(scene) {
  if (scene.hudInner) return scene.hudInner;
  const { width, height } = scene.scale;       // 画布尺寸：设计分辨率 × 渲染倍率
  const cam = scene.cameras.main;
  const layer = scene.add.container(0, 0).setScrollFactor(0).setDepth(1000);
  // 里面再套一层，按渲染倍率放大：放进去的元素照旧按设计分辨率摆放
  const inner = scene.add.container(0, 0).setScale(RENDER_SCALE).setScrollFactor(0);
  layer.add(inner);
  const fix = () => {
    const z = cam.zoom || 1;
    layer.setScale(1 / z).setPosition(width / 2 * (1 - 1 / z), height / 2 * (1 - 1 / z));
  };
  fix();
  scene.events.on('update', fix);              // 挂在场景的事件上，重开时随场景清掉
  scene.events.once('shutdown', () => { scene.hudLayer = null; scene.hudInner = null; });
  scene.hudLayer = layer;
  scene.hudInner = inner;
  return inner;
}

// 把界面元素放进界面层：button() 的返回值、文字、图片都行。放进去的元素按设计分辨率摆放。
// 里面的元素也要设 scrollFactor 0：Phaser 判定点击时按元素自己的 scrollFactor 抵消镜头平移，
// 只有容器是 0 的话，镜头一动点击位置就对不上。
export function toHud(scene, ...objs) {
  const layer = hud(scene);
  objs.forEach((obj) => layer.add(obj.setScrollFactor(0)));
  return objs.length === 1 ? objs[0] : objs;
}
