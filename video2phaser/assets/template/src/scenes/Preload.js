import { queueAll } from '../core/assets.js';
import { GameAudio } from '../core/audio.js';
import { GAME } from '../config.js';
import { designCamera } from '../core/ui.js';

// 按 assets.json 把图和声音全部加载进来，然后进开始界面
export class Preload extends Phaser.Scene {
  constructor() { super('Preload'); }

  preload() {
    designCamera(this);                                    // 加载条按设计分辨率摆
    const { width, height } = GAME;                        // 设计分辨率
    const w = Math.min(420, width * 0.5);
    const h = 18;
    const x = (width - w) / 2;
    const y = height / 2;
    this.add.rectangle(x + w / 2, y, w + 8, h + 8, 0x1b2a4a, 0.6);
    this.bar = this.add.rectangle(x, y, w, h, 0xffb703).setOrigin(0, 0.5).setScale(0, 1);

    queueAll(this);
    this.load.on('progress', (p) => this.bar.setScale(p, 1));
  }

  create() {
    // 声音管理挂在 registry 上：所有场景共用一份，背景音乐才不会断、不会叠
    this.registry.set('audio', new GameAudio(this.game));
    this.scene.start('Start');
  }
}
