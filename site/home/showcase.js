(() => {
  const $ = selector => document.querySelector(selector);
  const modes = [...document.querySelectorAll(".drawing")];
  const board = $("#flow-board"), route = $("#route");
  const primary = $("#simulate"), alternative = $("#alternative");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const narrow = matchMedia("(max-width: 745px)");
  const t = (zh, en) => document.documentElement.lang === "zh-CN" ? zh : en;
  const columns = 6;
  const sales = () => t("东村卖了 $1,045，默里山卖了 $880，合计 $1,925。","Gross sales came to $1,045 in East Village and $880 in Murray Hill.");
  const refunds = () => t("东村退款 $55，默里山没有退款。","East Village refunded $55. Murray Hill had no refunds.");
  const net = () => t("销售额 $1,925 减去退款 $55，净收入 $1,870。","Subtract $55 in refunds from $1,925 to get $1,870.");

  // The simulation uses the same two stores throughout. Figures are fictional.
  function fixedSteps() {
    return {
      request: t("下载两家店的订单。金额都填了就算净收入，有遗漏就列给我。",
        "Check both stores’ orders. Total the net sales or list the missing amounts."),
      option: t("漏报两笔金额", "Omit two amounts"),
      result: option ? t("待补清单已交给店长。东村 18 号、默里山 27 号订单缺少金额。", "Sent the managers a list of missing amounts for East Village #18 and Murray Hill #27.") :
        t("收款核对无误。两家店的净收入合计 $1,870。", "Receipts match. The two stores netted $1,870."),
      steps: [
        step("check", 2, 2, "test", t("金额齐吗？","Complete?"),
          option ? t("东村和默里山各缺一笔金额，走下方分支。","One amount is missing per store. Follow the lower branch.") :
            t("金额齐全。同时汇总销售额和退款额。","All amounts are present. Sum sales and refunds in parallel."), ["source"]),
        step("sales", 3, 1, "sum", t("销售额","Sales"), sales(), ["check"], !option, t("齐全","Yes")),
        step("refunds", 3, 2, "sum", t("退款额","Refunds"), refunds(), ["check"], !option),
        step("net", 4, 1, "sum", t("算净收入","Net sales"), net(), ["sales","refunds"], !option),
        step("verify", 5, 1, "test", t("核对收款","Reconcile"), t("收款记录也是 $1,870，差额为零。","The register also shows $1,870. No difference."), ["net"], !option),
        step("report", 6, 1, "file", t("保存日报","Daily report"), t("把两家店的收入分开列在表格里。","Save a spreadsheet with a row for each store."), ["verify"], !option),
        step("flag", 3, 3, "list", t("标出空项","Flag gaps"), t("只标出空白金额，零元订单照常保留。","Flag blanks and keep orders with zero amounts."), ["check"], option, t("缺项","No")),
        step("group", 4, 3, "split", t("逐店整理","By store"), t("把缺项按门店和订单号分组。","Group missing entries by store and order number."), ["flag"], option),
        step("list", 5, 3, "file", t("待补清单","Gap list"), t("需要补填东村 18 号和默里山 27 号订单。","Check order 18 in East Village and order 27 in Murray Hill."), ["group"], option),
        step("notify", 6, 3, "file", t("交给店长","Notify stores"), t("已把待补清单交给店长。金额补齐后可以再跑日报。","The managers have the list. Run the report again when the amounts are available."), ["list"], option)
      ]
    };
  }

  function withSummary() {
    const message = option ? t("退了 $55，可我还没收到。","I still haven’t received my $55 refund.") :
      t("$55 已经到账，谢谢！","The $55 came through. Thanks!");
    const summary = option ?
      t("两店净收 $1,870。东村有位顾客没收到 $55 退款，请店长核对到账情况。",
        "Net sales were $1,870. An East Village customer is waiting for $55. Ask the manager to check the refund.") :
      t("两店净收 $1,870。东村顾客已确认收到 $55 退款，无需跟进。",
        "Net sales were $1,870. The East Village customer confirmed the $55 refund. No follow-up needed.");
    return {
      request: t("算好两家店的账。请 AI 读顾客留言，写摘要，判断要不要请店长跟进。",
        "Total both stores’ sales. Let AI read the message, write a summary and decide if the manager should follow up."),
      option: t("顾客催退款","Refund overdue"),
      result: summary,
      steps: [
        step("sales", 2, 1, "sum", t("销售额","Sales"), sales(), ["source"]),
        step("refunds", 2, 2, "sum", t("退款额","Refunds"), refunds(), ["source"]),
        step("note", 2, 3, "file", t("顾客留言","Message"), message, ["source"]),
        step("net", 3, 1, "sum", t("算净收入","Net sales"), net(), ["sales","refunds"]),
        step("read", 3, 3, "ai", t("AI 读留言","AI reads"), message, ["note"]),
        step("judge", 4, 2, "ai", t("AI 判断","AI decides"), option ?
          t("账上已退款，顾客却说没到账。请店长核实，不重复扣款。","The refund is recorded, but the customer hasn’t received it. Flag it without deducting it twice.") :
          t("顾客确认款项已到账，与退款记录一致。日报可以直接归档。","The customer’s message matches the refund record. File the report."), ["net","read"]),
        step("summary", 5, 2, "ai", t("AI 写摘要","AI summary"), summary, ["judge"]),
        step("archive", 6, 1, "file", t("归档日报","File report"), summary, ["summary"], !option, t("已解决","Resolved")),
        step("follow", 6, 3, "review", t("店长跟进","Follow up"), summary, ["summary"], option, t("待核实","Check"))
      ]
    };
  }

  function investigate() {
    return {
      request: t("找出哪家店收入降了，查清原因。遇到问题自己换个办法，把依据写进简报。",
        "Find where sales fell. Try another route if needed and write a brief with the evidence."),
      option: t("允许查退款单","Allow refund lookup"),
      result: option ? t("已存入简报。少卖 10 片，另有 $55 退款，合计少收 $110。","Brief saved. Ten fewer slices and $55 in refunds explain the $110 drop.") :
        t("已保存初步判断。少卖了 10 片，还有 $55 的差额待核实。","Preliminary brief saved. Ten fewer slices explain $55. Another $55 remains open."),
      steps: [
        step("change", 2, 2, "ai", t("AI 找异动","Find a drop"), t("东村从 $1,100 降至 $990，默里山持平。","East Village fell from $1,100 to $990. Murray Hill held steady."), ["source"]),
        step("volume", 3, 1, "search", t("查销量","Volume"), t("从 200 片降到 190 片。按每片 $5.50 算，少收 $55。","At $5.50 per slice, the drop from 200 to 190 slices cost $55."), ["change"]),
        step("price", 3, 2, "search", t("比单价","Pricing"), t("两周单价都是 $5.50。","The price stayed at $5.50 in both weeks."), ["change"]),
        step("proof", 3, 3, option ? "search" : "lock", t("查退款单","Refunds"), option ?
          t("本周东村退了 $55，上周没有退款。","East Village refunded $55 this week and nothing last week.") :
          t("尚未授权。打开「允许查退款单」可补查这笔差额。","Turn on refund lookup to investigate the remaining difference."), ["change"], option),
        step("explain", 4, 2, "ai", t("AI 列依据","Evidence"), option ?
          t("销量少了 $55，退款增加 $55，正好是 $110。","Lower volume cost $55 and refunds another $55. That accounts for $110.") :
          t("销量只解释了 $55 的差额。未查看退款单，余下原因未知。","Lower volume accounts for $55. The remaining $55 is unexplained."), option ? ["volume","price","proof"] : ["volume","price"]),
        step("check", 5, 2, "ai", t("AI 核实","AI checks"), option ?
          t("两笔差额与收入降幅吻合，写入简报。","Both differences add up to the drop in net sales.") :
          t("只写已核实的原因。未获授权，保留 $55 的待查项。","Only report verified causes. Leave $55 open without access to refunds."), ["explain"]),
        step("save", 6, 1, "file", t("完整简报","Full brief"), t("简报列出销量和退款的影响。","The brief covers volume and refunds."), ["check"], option, t("已查清","Verified")),
        step("draft", 6, 3, "file", t("初步简报","Draft brief"), t("列出已核实的数字和未查清的差额。","List verified findings and the outstanding difference."), ["check"], !option, t("待核实","Open"))
      ]
    };
  }

  function step(id, column, lane, icon, label, info, inputs, enabled = true, badge = "") {
    return {id, column, lane, icon, label, info, inputs, enabled, badge};
  }

  const examples = [fixedSteps, withSummary, investigate];
  let mode = 0, option = false, downloadIssue = false, repaired = false;
  let phase = "preview", column = 0, selected = "", playing = false, timer;
  const nodes = new Map();
  let edges = [], graph;

  function downloadStep() {
    const source = (icon, label, info, badge) => step("source", 1, 2, icon, label, info, [], true, badge);
    if (phase === "fault") {
      const info = mode === 2 ?
        t("下载链接失效，订单还没拿到。AI 将自动尝试其他方式。",
          "The link failed. AI will try another way to get the orders.") :
        t("原来的下载入口不可用。还没拿到订单，后续步骤没有运行。",
          "The download link failed. No orders were retrieved and no later steps ran.");
      return source("error", t("下载订单","Get orders"), info, t("失败","Failed"));
    }
    if (phase === "repair") {
      return source("repair", t("AI 找入口","AI retries"),
        t("AI 正在订单页查找其他导出方式，只调整第一步。",
          "AI is looking for another export option on the orders page. Only step one changes."), t("修复中","Repairing"));
    }
    if (repaired) {
      return source("repair", t("导出订单","Export"),
        t("AI 已改用「导出 → Excel」，成功取得两家店的订单。","AI used Export → Excel to retrieve both stores’ orders."), t("已修复","Fixed"));
    }
    return source("download", t("下载订单","Get orders"),
      t("读取东村和默里山两家披萨店的订单。","Read orders from the East Village and Murray Hill counters."));
  }

  function describe() {
    graph = examples[mode]();
    graph.steps.unshift(downloadStep());
  }

  const icons = {
    lock: "M5 10H19V21H5Z M8 10V6A4 4 0 0 1 16 6V10 M12 14V17",
    split: "M3 12H9Q12 12 12 8V6H21M18 3L21 6 18 9M9 12Q12 12 12 16V18H21M18 15L21 18 18 21",
    download: "M12 3V15 M7 10L12 15 17 10 M4 15V20H20V15",
    test: "M12 2L22 12 12 22 2 12Z M9 12L11 14 15 10",
    list: "M8 5H21 M8 12H21 M8 19H21 M3 5H4 M3 12H4 M3 19H4",
    sum: "M18 7V4H5L13 12 5 20H18V17",
    search: "M17 10A7 7 0 1 1 3 10A7 7 0 0 1 17 10 M15 15L21 21",
    review: "M12 2A10 10 0 1 0 12 22A10 10 0 1 0 12 2 M7 12L11 16 17 9",
    file: "M5 2H14L19 7V22H5Z M13 2V8H19 M9 12H15 M9 16H13",
    ai: "M10 3Q11 12 20 13Q11 14 10 23Q9 14 1 13Q9 12 10 3Z M19 2V8 M16 5H22",
    error: "M12 3L22 20H2Z M12 9V13 M12 16V17",
    repair: "M5 8H17L14 5 M19 16H7L10 19"
  };

  function svgElement(tag) {
    return document.createElementNS("http://www.w3.org/2000/svg", tag);
  }

  const wires = svgElement("svg");
  wires.classList.add("wires");
  wires.setAttribute("aria-hidden", "true");
  route.append(wires);

  function card(id) {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.id = id;
    button.setAttribute("aria-controls", "outcome");
    const icon = svgElement("svg");
    icon.setAttribute("viewBox", "0 0 24 24");
    icon.setAttribute("aria-hidden", "true");
    icon.append(svgElement("path"));
    button.append(icon, document.createElement("span"), document.createElement("small"));
    button.onclick = () => {
      playing = false;
      selected = selected === id ? "" : id;
      render();
    };
    return button;
  }

  // Reuse buttons so that inspecting a step never drops keyboard focus.
  function draw() {
    const keep = new Set(graph.steps.map(step => step.id));
    for (const [id, button] of nodes) {
      if (keep.has(id)) continue;
      button.remove();
      nodes.delete(id);
    }
    const current = new Set(graph.steps.filter(step => step.column === column && step.enabled).map(step => step.id));
    const blocked = phase === "fault" || phase === "repair";
    // Show both possible exits until the decision has actually run.
    const decided = column >= [2, 4, 5][mode];
    graph.steps.forEach((step,i) => {
      const {id, label, icon, badge, enabled, lane} = step;
      if (!nodes.has(id)) nodes.set(id, card(id));
      const button = nodes.get(id);
      if (route.children[i+1] !== button) route.insertBefore(button, route.children[i+1] || null);
      button.style.setProperty("--step", step.column);
      button.style.setProperty("--lane", lane);
      button.className = "node " + icon;
      button.classList.toggle("end", step.column === columns);
      button.setAttribute("aria-pressed", selected === id);
      button.querySelector("path").setAttribute("d", icons[icon]);
      button.querySelector("span").textContent = label;
      const mark = button.querySelector("small");
      mark.hidden = !badge;
      mark.textContent = badge;
      button.disabled = blocked;
      button.classList.toggle("off", decided && !enabled);
      button.classList.toggle("lit", !blocked && enabled && step.column <= column);
      button.classList.toggle("active", phase === "run" && current.has(id));
    });
    edges = graph.steps.flatMap(to => to.inputs.map(id => {
      const line = svgElement("path");
      const enabled = to.enabled && !nodes.get(id).classList.contains("off");
      if (blocked || (decided && !enabled)) line.classList.add("off");
      if (enabled && to.column <= column) line.classList.add("lit");
      if (selected === id || selected === to.id) line.classList.add("trace");
      if (!reduced.matches && playing && to.column === column && enabled) line.classList.add("moving");
      return {from: id, to: to.id, line};
    }));
    wires.replaceChildren(...edges.map(edge => edge.line));
    connect();
  }

  function connect() {
    const down = narrow.matches;
    const point = (a,b) => down ? b + "," + a : a + "," + b;
    const ports = new Map();
    for (const [id,button] of nodes) {
      const {offsetLeft:x, offsetTop:y, offsetWidth:w, offsetHeight:h} = button;
      ports.set(id, down ? [y, y+h, x+w/2] : [x, x+w, y+h/2]);
    }
    for (const {from, to, line} of edges) {
      const [,start,a] = ports.get(from), [end,,b] = ports.get(to);
      const mid = (start + end)/2;
      line.setAttribute("d", "M"+point(start,a)+" C"+point(mid,a)+" "+point(mid,b)+" "+point(end,b));
    }
  }

  function describeRun(active) {
    if (mode === 1 && column === 2) {
      return t("东村有一笔 $55 退款。顾客留言：“","East Village issued a $55 refund. Customer message: “") +
        graph.steps.find(step => step.id === "note").info + "”";
    }
    if (mode === 1 && column === 3) {
      return option ? t("两店净收 $1,870。AI 读到顾客还在等退款。","Net sales were $1,870. AI sees that the customer is still waiting.") :
        t("两店净收 $1,870。AI 读到顾客确认退款已到账。","Net sales were $1,870. AI sees that the customer received the refund.");
    }
    if (active.length === 1) return active[0].info;
    return mode === 0 ? t("销售额 $1,925，退款 $55。两项算完后再计算净收入。", "Sales total $1,925 and refunds total $55. Combine them to get net sales.") :
      t("同时核查已获准查看的记录，逐项解释收入差额。","Check the permitted records in parallel to explain the difference.");
  }

  function needsRepairClick() {
    return phase === "fault" && mode !== 2;
  }

  function controls() {
    const next = t("下一步","Next step");
    const single = t("逐步运行","Step through");
    const play = playing ? t("暂停","Pause") : t("继续运行","Resume");
    const position = column + " / " + columns + "   ";
    const source = graph.steps[0];
    const active = graph.steps.filter(step => step.column === column && step.enabled);
    const labels = active.map(step => step.label).join(" + ");
    const ready = downloadIssue ?
      t("运行后，第一步会遇到下载问题。看看接下来会发生什么。","The first download will fail. Run the workflow to see what happens.") :
      t("可以直接运行，也可以先改一个条件。点开任意步骤查看详情。","Run it as is or change a condition. Select a step to explore it.");
    const statuses = {
      preview: [t("准备就绪","Ready"), ready, t("运行工作流","Run workflow"), single],
      run: [position + labels, phase === "run" && describeRun(active), play, next],
      fault: [position + t("无法下载订单","Download failed"), source.info, play, next],
      repair: [position + (mode === 2 ? t("AI 自动修复","AI is fixing the download") : t("AI 修复下载","AI is repairing step one")), source.info, play, next],
      done: [t("运行完成","Run complete") + " · " + labels, graph.result, t("再运行一次","Run again"), single]
    };
    let [title, detail, action, other] = statuses[phase];
    primary.classList.toggle("fix", needsRepairClick());
    if (needsRepairClick()) {
      action = t("让 AI 修复","Let AI fix it");
      other = t("取消运行","Cancel run");
    }
    if (phase === "run" && column === 1 && repaired) {
      title = position + t("下载已修复","Download restored");
    }
    const step = graph.steps.find(s => s.id === selected);
    if (step) {
      title = step.label;
      detail = step.info;
      if (mode === 0 && !step.enabled) {
        detail = option ? t("金额补齐后才进入这条路径。","This path requires complete orders.") :
          t("只有缺少金额时才会走这条路径。","This path handles missing amounts.");
      }
      action = t("返回流程","Back to flow");
      other = "";
    }
    $("#stage").textContent = title;
    $("#outcome").textContent = detail;
    primary.textContent = action;
    alternative.hidden = !other;
    alternative.textContent = other;
  }

  function render() {
    clearTimeout(timer);
    describe();
    board.dataset.phase = phase;
    $("#request").textContent = "“" + graph.request + "”";
    $("#scenario").textContent = graph.option;
    $("#scenario").setAttribute("aria-pressed", option);
    $("#download-issue").setAttribute("aria-pressed", downloadIssue);
    modes.forEach((button,i) => button.setAttribute("aria-pressed", i === mode));
    draw();
    controls();
    if (playing) {
      const hold = phase === "fault" || phase === "repair" || (mode === 1 && column === 5);
      timer = setTimeout(advance, hold ? 2400 : 1750);
    }
  }

  function enter(next, at, auto) {
    selected = "";
    phase = next;
    column = at;
    playing = auto;
    render();
  }

  // A condition sets up the next run. It cannot fail a workflow that hasn't started.
  function preview() {
    repaired = false;
    enter("preview", 0, false);
  }

  function run(auto) {
    repaired = false;
    if (!downloadIssue) enter("run", 1, auto);
    else enter("fault", 1, mode === 2 && auto);

    // On a phone the first step may be above the screen when Run is tapped.
    // Bring it back once, only if the controls will stay in view.
    if (narrow.matches) {
      const top = route.getBoundingClientRect().top;
      const inset = parseFloat(getComputedStyle(route).scrollMarginTop);
      if (top < 0 && board.getBoundingClientRect().bottom - top + inset <= innerHeight) {
        route.scrollIntoView({block: "start"});
      }
    }
  }

  function advance() {
    if (phase === "fault" && mode === 2) return enter("repair", 1, playing);
    if (phase === "repair") {
      repaired = true;
      return enter("run", 1, playing);
    }
    if (phase !== "run") return;
    if (column + 1 === columns) return enter("done", columns, false);
    enter("run", column + 1, playing);
  }

  primary.onclick = () => {
    if (selected) {
      nodes.get(selected).focus({preventScroll:true});
      selected = "";
      return render();
    }
    if (needsRepairClick()) return enter("repair", 1, true);
    if (phase === "preview" || phase === "done") return run(true);
    playing = !playing;
    render();
  };
  alternative.onclick = () => {
    playing = false;
    if (needsRepairClick()) return preview();
    if (phase === "preview" || phase === "done") return run(false);
    advance();
  };
  $("#scenario").onclick = () => {
    option = !option;
    preview();
  };
  $("#download-issue").onclick = () => {
    downloadIssue = !downloadIssue;
    preview();
  };
  $("#restart").onclick = () => {
    downloadIssue = option = false;
    preview();
  };
  modes.forEach((button,i) => button.addEventListener("click", () => {
    if (mode === i) return;
    mode = i;
    option = false;
    preview();
  }));
  document.addEventListener("languagechange", render);
  reduced.addEventListener("change", render);
  preview();
  new ResizeObserver(connect).observe(route);
})();
