import { levels, t } from '../core/content.js';
import { wait, tweenDone } from '../core/flow.js';
import { label, text, toHud, TEXT, designCamera } from '../core/ui.js';
import { GAME } from '../config.js';
import { createRng } from '../core/rng.js';
import { C, hex } from '../art/palette.js';
import { star, circle, roundRect, softDot } from '../art/shapes.js';

const ROUNDS_PER_LEVEL = 2;
const PRAISE = ['correct_1', 'correct_2', 'correct_3'];

// [DEMO] 一个完整的回合长什么样：指令 → 摆选项 → 等点按 → 判定与反馈 → 停顿 → 下一回合。
// 做自己的游戏时，把标了 [DEMO] 的回合逻辑整个换掉；挂状态、清场、重开这套骨架留着用。
export class Play extends Phaser.Scene {
  constructor() { super('Play'); }

  create() {
    this.audio = this.registry.get('audio');

    // 这一局的状态都挂在场景上：重开时场景重建，它们自动归零
    this.seed = this.registry.get('seed') ?? Date.now();
    this.registry.set('seed', this.seed);                    // 同一个种子重放出同一局（EN-02）
    this.roundIndex = 0;
    this.levelIndex = 0;
    this.stars = 0;
    this.wrong = 0;
    this.busy = true;
    this.items = [];
    this.answerItem = null;
    this.praise = createRng(this.seed + 99);
    this.total = levels().length * ROUNDS_PER_LEVEL;

    // 关场景时把没说完的话停掉；计时和补间挂在场景上，会一起被清掉
    this.events.once('shutdown', () => this.audio.stopSpeech());
    if (this.audio.has('music.bgm')) this.audio.playMusic('bgm');

    designCamera(this);
    this.cameras.main.setBackgroundColor(C.sky);

    // [DEMO] 进度：一颗星星加 "已得 / 总数"。代码画的图第一次用到时生成
    this.starKey = star(this, C.star);
    this.circleKey = circle(this, C.blue);
    this.squareKey = roundRect(this, C.coral);
    this.grapeKey = circle(this, C.grape);
    toHud(this,
      this.add.image(64, 56, this.starKey).setScale(0.45),
      this.hud = text(this, 104, 56, `0 / ${this.total}`, TEXT.hud).setOrigin(0, 0.5),
      this.subtitle = text(this, GAME.width / 2, 120, '', { ...TEXT.body, wordWrap: { width: GAME.width - 160 } }));   // 进度与字幕是界面：放进界面层，静音也能看懂

    // 一个到处复用的粒子发射器：哪里庆祝就在哪里炸一下
    this.particles = this.add.particles(0, 0, softDot(this), {
      speed: { min: 140, max: 300 },
      angle: { min: 0, max: 360 },
      scale: { start: 1, end: 0 },
      alpha: { start: 1, end: 0 },
      lifespan: 650,
      emitting: false,
    }).setDepth(10);

    this.run();
  }

  levelCfg() {
    return levels()[this.levelIndex] || { options: 3, moves: false };
  }

  // 选项的位置：一行排开，间距均匀
  spots(n) {
    const { width, height } = GAME;   // 设计分辨率
    const gap = Math.min(250, (width - 240) / Math.max(n - 1, 1));
    const x0 = width / 2 - (gap * (n - 1)) / 2;
    return Array.from({ length: n }, (_, i) => ({ x: x0 + i * gap, y: height / 2 + 60 }));
  }

  sayCue(key) {
    this.subtitle.setText(t(key));
    return this.audio.say(key);
  }

  async run() {
    await this.sayCue('intro');
    this.round();
  }

  async round() {
    this.roundIndex += 1;
    const cfg = this.levelCfg();
    const rng = createRng(this.seed + this.roundIndex * 7919);   // 每一回合的随机由种子决定
    const answer = rng.int(0, cfg.options - 1);
    const textures = [this.starKey, ...rng.shuffle([this.circleKey, this.squareKey, this.grapeKey])];

    await this.sayCue('prompt');                             // 1 指令：配音与字幕同步

    this.items = this.spots(cfg.options).map((p, i) =>      // 2 摆出选项，一个一个来：一次只有样东西在动（PX-08）
      this.add.image(p.x, p.y, textures[i]).setAlpha(0));
    // 一摆出来就登记成可点的。Phaser 的登记要到下一帧才生效：等动画播完、宣布"可以点了"再登记，
    // 帧率一低，最快的那一下会落空（点了没反应）。什么时候真的收，由下面的 busy 把门（onTap 开头）。
    // 这里 setInteractive() 不带参数：点击区就是整张贴图，正中间一定点得中。要固定大小的点击区（比图大一点，手指好点），
    // 用 core/ui.js 的 centeredHit(item, 宽, 高)；别写 setSize + new Phaser.Geom.Rectangle(0, 0, 宽, 高)——那是贴图像素，
    // 原点又跟着贴图走，换了贴图点击区就跑到左上角（pitfalls 第 76 条）。验收时每个场景跑一次 play.py 的 list，带 ⚠ 的修掉。
    this.items.forEach((item, i) => {
      item.setData('answer', i === answer);
      item.setInteractive();
      item.on('pointerdown', () => this.onTap(item));
    });
    for (const item of this.items) {
      item.setAlpha(1).setScale(0);
      await tweenDone(this, { targets: item, scaleX: 1, scaleY: 1, duration: 300, ease: 'Back.easeOut' });
      await wait(this, 120);
    }
    if (cfg.moves) {                                         // [DEMO] 第三关：选项慢慢漂
      this.items.forEach((item) => this.tweens.add({
        targets: item, x: item.x + rng.int(-80, 80), duration: rng.int(1500, 2300),
        yoyo: true, repeat: -1, ease: 'Sine.easeInOut', delay: rng.int(0, 400),
      }));
    }
    this.answerItem = this.items[answer];
    this.wrong = 0;
    this.busy = false;                                       // 3 现在可以点了
  }

  // 4 判定与反馈。按下的这一下就给反馈：声音立刻响，动画从这一帧开始（PX-04）
  async onTap(item) {
    // 忙时用 this.busy 把门即可，不必反反复复 disableInteractive / setInteractive（pitfalls「点击什么时候生效」）。
    if (this.busy) return;
    this.busy = true;

    if (item.getData('answer')) {
      this.audio.sfx('correct');
      this.particles.setParticleTint(hex(C.star)).explode(18, item.x, item.y);
      await tweenDone(this, { targets: item, scaleX: 1.35, scaleY: 1.35, duration: 120, ease: 'Quad.easeOut', yoyo: true });
      this.tweens.killTweensOf(this.items);                  // 停下漂移，别和退场抢位置
      this.stars += 1;
      this.hud.setText(`${this.stars} / ${this.total}`);
      await this.sayCue(this.praise.pick(PRAISE));           // 奖励落在还看着的地方（PX-09）
      await wait(this, 400);                                 // 呼吸：庆祝播完再往下走（PX-12）
      await this.clearBoard();
      if (this.stars % ROUNDS_PER_LEVEL === 0) await this.levelUp();
      else await this.round();
    } else {
      this.wrong += 1;                                       // 答错：温和地示意"再试试"，不扣分、不红叉（PX-06）
      this.audio.sfx('wrong');
      await tweenDone(this, { targets: item, x: item.x + 14, duration: 60, yoyo: true, repeat: 3, ease: 'Sine.easeInOut' });
      await this.sayCue('try_again');
      if (this.wrong >= 2) await this.showHelp();            // 答错两次就把答案指出来（PX-07）
      // this.items 在创建时已 setInteractive()，这里只需打开 busy 闸门即可接收点击（pitfalls「点击什么时候生效」）。
      this.busy = false;
    }
  }

  async showHelp() {
    const answer = this.answerItem;
    const baseX = answer.scaleX;
    const baseY = answer.scaleY;
    const ring = this.add.circle(answer.x, answer.y, 96).setStrokeStyle(8, 0xffffff, 0.95).setAlpha(0).setScale(1.5);
    this.tweens.add({ targets: ring, alpha: 1, scaleX: 1, scaleY: 1, duration: 300, ease: 'Back.easeOut' });
    const pulse = this.tweens.add({ targets: answer, scaleX: baseX * 1.18, scaleY: baseY * 1.18, duration: 420, yoyo: true, repeat: -1, ease: 'Sine.easeInOut' });
    await this.sayCue('help');
    pulse.stop();
    this.tweens.add({ targets: ring, alpha: 0, duration: 250, onComplete: () => ring.destroy() });
    answer.setScale(baseX, baseY);
  }

  async clearBoard() {
    await Promise.all(this.items.map((item, i) =>
      tweenDone(this, { targets: item, alpha: 0, scaleX: 0, scaleY: 0, duration: 220, delay: i * 50, ease: 'Back.easeIn' })
        .then(() => item.destroy())));
    this.items = [];
  }

  async levelUp() {
    this.levelIndex += 1;
    if (this.levelIndex >= levels().length) {
      this.scene.start('End', { stars: this.stars });
      return;
    }
    this.audio.sfx('win');
    const { width, height } = GAME;   // 设计分辨率
    const banner = label(this, width / 2, height / 2, 'level_up', TEXT.banner).setAlpha(0).setScale(0.6).setDepth(20);
    await tweenDone(this, { targets: banner, alpha: 1, scaleX: 1, scaleY: 1, duration: 350, ease: 'Back.easeOut' });
    await this.sayCue('level_up');
    await wait(this, 400);
    await tweenDone(this, { targets: banner, alpha: 0, duration: 250 });
    banner.destroy();
    await this.round();
  }
}
