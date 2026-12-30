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
  viewportMismatch: [
    "The step stopped. The task requested {expected} CSS pixels, but the page uses {actual}. Check the browser viewport in the task settings.",
    "已停止这一步。任务要求 {expected} CSS 像素，网页实际为 {actual}。请检查任务设置中的浏览器视口。",
  ],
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
  startTimeout: [
    "It is taking far longer than expected. Quit Coscribe from the tray and reopen it.",
    "启动时间远超预期。请从系统托盘退出 Coscribe，然后重新打开。",
  ],
  startExited: [
    "It stopped while starting. Quit Coscribe from the tray and reopen it.",
    "启动过程中意外停止。请从系统托盘退出 Coscribe，然后重新打开。",
  ],
  startLog: ["The log is in {path}", "日志文件：{path}"],
  reportOpen: ["Save a problem report…", "保存问题报告…"],
  reportTitle: ["Problem report", "问题报告"],
  reportInfo: [
    "The file tells whoever helps you which version you have and where Coscribe failed while starting. It leaves out keys, passwords, your conversations and your file names. Nothing is sent: you save the file and decide who gets it.",
    "文件会写明你用的版本，以及 Coscribe 启动时出错的位置，方便帮你解决问题的人查看。不包含密钥、密码、对话内容和你的文件名。文件不会自动发送，保存后由你决定交给谁。",
  ],
  reportWhole: ["The whole file, exactly as it will be saved", "文件的全部内容，保存的就是这些"],
  reportSave: ["Save report", "保存报告"],
  reportClose: ["Close", "关闭"],
  reportSaved: ["Report saved.", "报告已保存。"],
  reportNotSaved: ["The report couldn’t be saved. Try another folder.", "没能保存报告。请换一个文件夹再试。"],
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
