import { GAME } from './config.js';
import { RENDER_SCALE } from './core/ui.js';
import { Boot } from './scenes/Boot.js';
import { Preload } from './scenes/Preload.js';
import { Start } from './scenes/Start.js';
import { Play } from './scenes/Play.js';
import { End } from './scenes/End.js';

// ES 模块是延迟执行的，执行到这里时所有 import（也就是所有场景类）都已经就位，可以直接创建游戏。
// 挂到 window 上，方便在控制台和自动化脚本里查看场景状态。
window.game = new Phaser.Game({
  type: Phaser.AUTO,
  parent: document.body,
  backgroundColor: GAME.background,
  // FIT：窗口大小随便变，画面等比缩放、居中，游戏里永远按 GAME.width × GAME.height（设计分辨率）来算坐标。
  // 画布按"设计分辨率 × 渲染倍率"出图，镜头放大同样的倍数，开了系统缩放的屏幕上也是锐的（见 core/ui.js）。
  scale: {
    mode: Phaser.Scale.FIT,
    autoCenter: Phaser.Scale.CENTER_BOTH,
    width: GAME.width * RENDER_SCALE,
    height: GAME.height * RENDER_SCALE,
  },
  scene: [Boot, Preload, Start, Play, End],
});

// 调试时静音：地址后加 ?muted=1。声音照常"播完"，时序不变，只是听不见。
if (new URLSearchParams(location.search).get('muted') === '1') {
  window.game.events.once('ready', () => window.game.sound.setMute(true));
}

// 只开一根手指：默认就不监听第二根触点，双指同点只有第一下算数（EN-04）。需要多点时再 addPointer。
