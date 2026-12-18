import { getLang, voiceEnabled, t } from './content.js';

// 三个通道的默认起始音量（可按游戏听感与受众调整；低龄送审档参考 LS-01：0.4 / 0.15 / 0.4）。
// 说话时自动压低音乐，说完恢复。
export const DEFAULT_VOLUME = { music: 0.4, musicWhileTalking: 0.15, sfx: 0.4 };

// 没有语音文件时按字数估一个说话时长，让流程照样往下走
const estimateMs = (text) => Math.max(900, [...text].length * 260);

// 游戏级的声音管理：换场景、重开都不重建，所以背景音乐不会断，也不会叠两份。
export class GameAudio {
  constructor(game, volume = {}) {
    this.game = game;
    this.volume = { ...DEFAULT_VOLUME, ...volume };
    this.speech = null;
    this.music = null;
    this.fallback = null;
    this.warned = new Set();
  }

  has(key) {
    return this.game.cache.audio.exists(key);
  }

  // 说一句台词，说完才结束。调用方 await 它：说完再推进下一步（PX-08）。
  say(key) {
    if (!voiceEnabled()) return this._fallback(key);
    const soundKey = `voice.${getLang()}.${key}`;
    if (!this.has(soundKey)) {
      this._warnOnce(`还没有这句的语音文件：${soundKey}`);
      return this._fallback(key);
    }
    this.stopSpeech();                                   // 新台词打断旧台词
    this._duck(true);
    return new Promise((resolve) => {
      const sound = this.game.sound.add(soundKey);
      this.speech = sound;
      const finish = () => {
        if (this.speech !== sound) return;
        this.speech = null;
        this._duck(false);
        sound.destroy();
        resolve();
      };
      sound.once('complete', finish);
      sound.once('stop', finish);
      sound.play();
    });
  }

  stopSpeech() {
    clearTimeout(this.fallback);
    if (this.speech) this.speech.stop();                  // 触发上面的 finish
  }

  sfx(id) {
    const key = `sfx.${id}`;
    if (!this.has(key)) return this._warnOnce(`还没有这个音效：${key}`);
    this.game.sound.play(key, { volume: this.volume.sfx });    // 播完自动销毁
  }

  // 背景音乐循环播放；已经在播的同一首不重复起
  playMusic(id) {
    const key = `music.${id}`;
    if (this.music && this.music.key === key) return;
    this.stopMusic();
    if (!this.has(key)) return this._warnOnce(`还没有这段音乐：${key}`);
    this.music = this.game.sound.add(key, { loop: true, volume: this.volume.music });
    this.music.play();
  }

  stopMusic() {
    if (!this.music) return;
    this.music.stop();
    this.music.destroy();
    this.music = null;
  }

  _duck(on) {
    if (this.music) this.music.setVolume(on ? this.volume.musicWhileTalking : this.volume.music);
  }

  // 跨场景的纯占位延时（没有 scene 引用）；每次 stopSpeech / 场景 shutdown 会 clearTimeout
  _fallback(key) {
    this.stopSpeech();
    return new Promise((resolve) => {
      this.fallback = setTimeout(resolve, estimateMs(t(key)));
    });
  }

  _warnOnce(message) {
    const line = `[audio] ${message}`;
    if (this.warned.has(line)) return;
    this.warned.add(line);
    console.warn(line);
  }
}
