import { queueAll, loadFonts } from '../core/assets.js';
import { initContent } from '../core/content.js';

// 第一步只读两个数据文件：后面加载什么，由它们说了算
export class Boot extends Phaser.Scene {
  constructor() { super('Boot'); }

  preload() {
    this.load.json('content', 'content.json');
    this.load.json('assets', 'assets.json');
  }

  async create() {
    initContent(this);
    await loadFonts(this);
    this.scene.start('Preload');
  }
}
