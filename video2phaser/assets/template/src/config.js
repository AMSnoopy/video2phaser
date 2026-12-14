// 游戏的基本设定。分辨率跟参考视频走（new_game.py 已按比例填好）；标题、台词、语言都在 content.json 里。
// width、height 是设计分辨率：游戏里的坐标、布局、字号都按它算。
// 画布实际按"设计分辨率 × 渲染倍率"出图（见 core/ui.js 的 RENDER_SCALE），屏幕上看到的大小不变。
export const GAME = {
  width: 1280,
  height: 720,
  background: '#1b2a4a',   // 画布底色：加载中、留黑边时看得到
};
