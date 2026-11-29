// 全部颜色集中在这里。代码画的图和界面都用它；生成的图进来后，也照它的调子调——美术统一从这一张表开始。
// 改这里的数值，整个游戏的配色跟着变。
export const C = {
  sky: 0x8ed1f5,      // 天空、底色
  grass: 0x8bd450,
  sun: 0xffd166,
  star: 0xffd166,
  coral: 0xff6b6b,
  blue: 0x4d96ff,
  mint: 0x6ee7b7,
  grape: 0x9b5de5,
  ink: 0x1b2a4a,      // 描边、阴影
  paper: 0xfff8e7,
  button: 0xffb703,
};

// 0xRRGGBB → '#rrggbb'，给需要字符串颜色的地方用
export const hex = (n) => `#${n.toString(16).padStart(6, '0')}`;
