// 顺序与等待。计时和补间都挂在场景上：场景一关（重开、换场景）它们就被清掉，
// 没走完的流程停在原地，不会把上一局的回调带进下一局。
export const REDUCED_MOTION = window.matchMedia
  && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

// 系统开了"减少动态效果"时，动画一律缩到很短（LS-12）
export const dur = (ms) => (REDUCED_MOTION ? Math.min(ms, 80) : ms);

export const wait = (scene, ms) => new Promise((resolve) => {
  scene.time.delayedCall(ms, resolve);
});

// 一个补间做完才结束的 Promise。duration 记得写，单位毫秒。
export const tweenDone = (scene, config) => new Promise((resolve) => {
  scene.tweens.add({ ...config, duration: dur(config.duration ?? 300), onComplete: resolve });
});
