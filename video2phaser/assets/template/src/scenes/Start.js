import { button, designCamera, toHud, text, TEXT } from '../core/ui.js';
import { GAME } from '../config.js';
import { title } from '../core/content.js';
import { C } from '../art/palette.js';
import { star } from '../art/shapes.js';

// 开始界面。它的存在还有一个用处：浏览器要等第一次真实触摸才肯出声，
// 而"点开始"就是那一下——所以这里不放任何声音，点了开始才说话（pitfalls）。
export class Start extends Phaser.Scene {
  constructor() { super('Start'); }

  create() {
    designCamera(this);
    this.cameras.main.setBackgroundColor(C.sky);
    const { width, height } = GAME;   // 设计分辨率
    const cx = width / 2;
    const cy = height / 2;

    const titleText = text(this, cx, cy - 150, title(), TEXT.title).setAlpha(0);
    this.tweens.add({ targets: titleText, alpha: 1, duration: 400, ease: 'Sine.easeOut' });

    // [DEMO] 引导角色示例（这里用一颗星星代替）：滑入之后轻柔呼吸。按你的角色性格和受众调整幅度与节奏。
    const buddy = this.add.image(cx, cy - 380, star(this, C.star)).setScale(1.4);
    this.tweens.add({ targets: buddy, y: cy + 10, duration: 600, ease: 'Sine.easeOut' });
    this.tweens.add({
      targets: buddy, scaleX: 1.4 * 1.04, scaleY: 1.4 * 0.96,
      duration: 1400, yoyo: true, repeat: -1, ease: 'Sine.easeInOut', delay: 600,
    });

    const start = button(this, { x: cx, y: cy + 190, text: 'start', onClick: () => this.scene.start('Play') });
    toHud(this, start);                       // 开始按钮是界面：镜头怎么动它都留在原位
  }
}
