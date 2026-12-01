// 代码画的图：几何图形、贴纸式的小物件、粒子点。每个函数返回贴图的键，用完登记进 assets.json（source: code）。
// 同一个键只画一次。
function makeTexture(scene, key, width, height, draw) {
  if (scene.textures.exists(key)) return key;
  const g = scene.make.graphics({ add: false });
  draw(g);
  g.generateTexture(key, width, height);
  g.destroy();
  return key;
}

// 一圈白边：贴纸感，放在深底浅底上都看得清
const STROKE = 6;

export const circle = (scene, color, radius = 56) =>
  makeTexture(scene, `shape-circle-${color}-${radius}`, radius * 2, radius * 2, (g) => {
    g.fillStyle(color, 1);
    g.fillCircle(radius, radius, radius);
    g.lineStyle(STROKE, 0xffffff, 0.9);
    g.strokeCircle(radius, radius, radius - STROKE / 2);
  });

export const roundRect = (scene, color, size = 100) =>
  makeTexture(scene, `shape-square-${color}-${size}`, size, size, (g) => {
    g.fillStyle(color, 1);
    g.fillRoundedRect(0, 0, size, size, size * 0.22);
    g.lineStyle(STROKE, 0xffffff, 0.9);
    g.strokeRoundedRect(STROKE / 2, STROKE / 2, size - STROKE, size - STROKE, size * 0.2);
  });

export const star = (scene, color, outer = 58) => {
  const pad = STROKE + 4;
  const c = outer + pad;
  return makeTexture(scene, `shape-star-${color}-${outer}`, outer * 2 + pad * 2, outer * 2 + pad * 2, (g) => {
    const points = [];
    for (let i = 0; i < 10; i++) {
      const r = i % 2 === 0 ? outer : outer * 0.46;
      const a = -Math.PI / 2 + (i * Math.PI) / 5;
      points.push({ x: c + Math.cos(a) * r, y: c + Math.sin(a) * r });
    }
    g.fillStyle(color, 1);
    g.fillPoints(points, true);
    g.lineStyle(STROKE, 0xffffff, 0.9);
    g.strokePoints(points, true, true);
  });
};

// 粒子用的小圆点：中间实、边缘淡
export const softDot = (scene, color = 0xffffff, radius = 12) =>
  makeTexture(scene, `particle-dot-${color}-${radius}`, radius * 2, radius * 2, (g) => {
    g.fillStyle(color, 0.4);
    g.fillCircle(radius, radius, radius);
    g.fillStyle(color, 1);
    g.fillCircle(radius, radius, radius * 0.62);
  });
