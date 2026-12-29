// The shell must be able to explain a startup failure before the renderer can load.
const messages = {
  file: ["File", "文件"],
  newSession: ["New Session", "新建对话"],
  openFile: ["Open File…", "打开文件…"],
  environment: ["Choose Environment…", "选择工作区…"],
  settings: ["Settings…", "设置…"],
  closeSession: ["Close Session", "关闭对话"],
  exit: ["Exit", "退出"],
  edit: ["Edit", "编辑"],
  undo: ["Undo", "撤销"],
  redo: ["Redo", "重做"],
  cut: ["Cut", "剪切"],
  copy: ["Copy", "复制"],
  paste: ["Paste", "粘贴"],
  delete: ["Delete", "删除"],
  selectAll: ["Select All", "全选"],
  find: ["Find…", "查找…"],
  findNext: ["Find Next", "查找下一个"],
  findPrevious: ["Find Previous", "查找上一个"],
  view: ["View", "视图"],
  reload: ["Reload", "重新加载"],
  forceReload: ["Force Reload", "强制重新加载"],
  toggleDevTools: ["Toggle Developer Tools", "切换开发者工具"],
  resetZoom: ["Actual Size", "实际大小"],
  zoomIn: ["Zoom In", "放大"],
  zoomOut: ["Zoom Out", "缩小"],
  toggleFullScreen: ["Toggle Full Screen", "切换全屏"],
  go: ["Go", "前往"],
  back: ["Back", "后退"],
  forward: ["Forward", "前进"],
  help: ["Help", "帮助"],
  shortcuts: ["Keyboard Shortcuts", "键盘快捷键"],
  github: ["Coscribe on GitHub", "在 GitHub 上查看 Coscribe"],
  openCoscribe: ["Open Coscribe", "打开 Coscribe"],
  updateAvailable: ["Coscribe update available:", "Coscribe 有新版本："],
  updateDetails: ["Open the release page for details.", "打开发布页面查看详情。"],
  quit: ["Quit", "退出"],
  saveScreenshot: ["Save screenshot…", "保存截图…"],
  screenshot: ["screenshot", "截图"],
  saveAs: ["Save As", "另存为"],
  save: ["Save", "保存"],
  png: ["PNG image", "PNG 图像"],
  desktopSite: ["AI works on {site} at desktop width", "让 AI 用电脑版布局浏览 {site}"],
  desktop: ["AI works on this site at desktop width", "让 AI 用电脑版布局浏览此网站"],
  closeOthers: ["Close other tabs", "关闭其他标签页"],
  openLinks: ["Open links in built-in browser", "在内置浏览器中打开链接"],
  manageSites: ["Manage allowed sites…", "管理允许访问的网站…"],
  clearData: ["Clear browsing data…", "清除浏览数据…"],
  clear: ["Clear", "清除"],
  cancel: ["Cancel", "取消"],
  clearQuestion: ["Clear Coscribe's browsing data?", "要清除 Coscribe 的浏览数据吗？"],
  clearDetail: [
    "This signs you out of every site in Coscribe's browser by clearing its cookies and site data. Your own browser isn't affected.",
    "清除内置浏览器的网站数据后，你需要在 Coscribe 中重新登录所有网站。你自己的浏览器不受影响。",
  ],
  startFailure: ["Coscribe couldn't start", "Coscribe 无法启动"],
  restart: ["Quit Coscribe and reopen it.", "请退出 Coscribe 后重新打开。"],
} satisfies Record<string, [string, string]>;

let language: "en" | "zh-CN" = "en";

export function setUiLanguage(value: unknown): boolean {
  if ((value !== "en" && value !== "zh-CN") || value === language) return false;
  language = value;
  return true;
}

export function t(key: keyof typeof messages): string {
  return messages[key][language === "zh-CN" ? 1 : 0];
}
