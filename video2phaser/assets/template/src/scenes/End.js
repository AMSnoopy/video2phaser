import { wait, tweenDone } from '../core/flow.js';
import { label, button, toHud, TEXT, designCamera } from '../core/ui.js';
import { GAME } from '../config.js';
import { C } from '../art/palette.js';
import { star } from '../art/shapes.js';

// 结束界面：先把这一局的成果摆出来、说完，再给"再玩一次"（PX-12、PX-13）。
// 重开 = scene.start('Play')：Play 场景重建，上一局的东西一样不留。
export class End extends Phaser.Scene {
  constructor() { super('End'); }

  init(data) {
    this.stars = (data && data.stars) || 0;
  }

  create() {
    this.audio = this.registry.get('audio');
    this.events.once('shutdown', () => this.audio.stopSpeech());
    designCamera(this);
    this.cameras.main.setBackgroundColor(C.sky);

    const { width, height } = GAME;   // 设计分辨率
    const cx = width / 2;
    const cy = height / 2;
    label(this, cx, cy - 190, 'finished', TEXT.banner);
    this.showStars(cx, cy);
  }

  async showStars(cx, cy) {
    // 成果一颗一颗亮起来
    const key = star(this, C.star);
    const gap = Math.min(110, (GAME.width - 200) / Math.max(this.stars, 1));
    const x0 = cx - (gap * (this.stars - 1)) / 2;
    const stars = [];
    for (let i = 0; i < this.stars; i++) {
      stars.push(this.add.image(x0 + i * gap, cy - 20, key).setScale(0));
    }
    for (const s of stars) {
      this.audio.sfx('tap');
      await tweenDone(this, { targets: s, scaleX: 0.9, scaleY: 0.9, duration: 260, ease: 'Back.easeOut' });
      await wait(this, 120);
    }
    await this.audio.say('finished');
    toHud(this, button(this, { x: cx, y: cy + 180, text: 'play_again', onClick: () => this.scene.start('Play') }));
  }
}
