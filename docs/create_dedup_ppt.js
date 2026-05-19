const pptxgen = require("pptxgenjs");
const React = require("react");
const ReactDOMServer = require("react-dom/server");
const sharp = require("sharp");
const { FaRoute, FaBrain, FaCut, FaMobileAlt, FaSearchPlus, FaLayerGroup } = require("react-icons/fa");
const { MdCompare } = require("react-icons/md");

// ── Color Palette: Ocean Gradient ──
const C = {
  navy: "065A82",
  teal: "1C7293",
  midnight: "21295C",
  white: "FFFFFF",
  offWhite: "F0F4F8",
  lightGray: "E2E8F0",
  darkText: "1E293B",
  bodyText: "334155",
  muted: "64748B",
  accent: "0EA5E9",
  green: "10B981",
  red: "EF4444",
  cardBg: "FFFFFF",
};

function renderIconSvg(IconComponent, color = "#000000", size = 256) {
  return ReactDOMServer.renderToStaticMarkup(
    React.createElement(IconComponent, { color, size: String(size) })
  );
}

async function iconToBase64Png(IconComponent, color, size = 256) {
  const svg = renderIconSvg(IconComponent, color, size);
  const pngBuffer = await sharp(Buffer.from(svg)).png().toBuffer();
  return "image/png;base64," + pngBuffer.toString("base64");
}

function makeShadow() {
  return { type: "outer", blur: 6, offset: 2, angle: 135, color: "000000", opacity: 0.1 };
}

async function main() {
  const pres = new pptxgen();
  pres.layout = "LAYOUT_16x9";
  pres.author = "AutoGLM Team";

  // Pre-render icons
  const iconRoute = await iconToBase64Png(FaRoute, "#0EA5E9");
  const iconBrain = await iconToBase64Png(FaBrain, "#1C7293");
  const iconCut = await iconToBase64Png(FaCut, "#10B981");
  const iconMobile = await iconToBase64Png(FaMobileAlt, "#065A82");
  const iconCompare = await iconToBase64Png(MdCompare, "#0EA5E9");
  const iconLayer = await iconToBase64Png(FaLayerGroup, "#1C7293");

  // ═══════════════════════════════════════════
  // SLIDE 1 — Feature Overview
  // ═══════════════════════════════════════════
  const slide1 = pres.addSlide();
  slide1.background = { color: C.offWhite };

  // Left accent bar
  slide1.addShape(pres.shapes.RECTANGLE, {
    x: 0, y: 0, w: 0.06, h: 5.625,
    fill: { color: C.teal },
  });

  // Title area
  slide1.addText("测试路径去冗余", {
    x: 0.6, y: 0.3, w: 9, h: 0.7,
    fontSize: 36, fontFace: "Microsoft YaHei",
    color: C.midnight, bold: true, margin: 0,
  });
  slide1.addText("基于 LLM 多模态视觉对比的智能路径精简方案", {
    x: 0.6, y: 0.95, w: 9, h: 0.4,
    fontSize: 14, fontFace: "Microsoft YaHei",
    color: C.muted, margin: 0,
  });

  // Divider line
  slide1.addShape(pres.shapes.LINE, {
    x: 0.6, y: 1.45, w: 9.0, h: 0,
    line: { color: C.lightGray, width: 1 },
  });

  // ── Problem Section ──
  slide1.addImage({ data: iconRoute, x: 0.6, y: 1.7, w: 0.35, h: 0.35 });
  slide1.addText("问题背景", {
    x: 1.1, y: 1.7, w: 2, h: 0.35,
    fontSize: 16, fontFace: "Microsoft YaHei",
    color: C.navy, bold: true, margin: 0, valign: "middle",
  });
  slide1.addText(
    "AI Agent 执行测试任务时，操作路径中存在大量冗余步骤——例如来回滑动后回到相同页面、重复点击同一区域等。冗余路径导致 Hapray 脚本体积膨胀、测试效率下降。",
    {
      x: 0.6, y: 2.15, w: 4.2, h: 0.9,
      fontSize: 11, fontFace: "Microsoft YaHei",
      color: C.bodyText, margin: 0, lineSpacingMultiple: 1.3,
    }
  );

  // ── Solution Section ──
  slide1.addImage({ data: iconBrain, x: 0.6, y: 3.15, w: 0.35, h: 0.35 });
  slide1.addText("解决方案", {
    x: 1.1, y: 3.15, w: 2, h: 0.35,
    fontSize: 16, fontFace: "Microsoft YaHei",
    color: C.navy, bold: true, margin: 0, valign: "middle",
  });
  slide1.addText(
    "利用 LLM 多模态能力，将每一步操作的截图两两对比，判断页面状态是否相同。相同状态的中间路径即为冗余，可安全删除，生成更精简的 Hapray 性能测试脚本。",
    {
      x: 0.6, y: 3.55, w: 4.2, h: 0.9,
      fontSize: 11, fontFace: "Microsoft YaHei",
      color: C.bodyText, margin: 0, lineSpacingMultiple: 1.3,
    }
  );

  // ── Flow Diagram (Right Side) ──
  slide1.addImage({ data: iconMobile, x: 5.2, y: 1.6, w: 0.3, h: 0.3 });
  slide1.addText("核心流程", {
    x: 5.65, y: 1.6, w: 2, h: 0.3,
    fontSize: 14, fontFace: "Microsoft YaHei",
    color: C.navy, bold: true, margin: 0, valign: "middle",
  });

  // Flow cards
  const flowSteps = [
    { num: "1", title: "执行路径采集", desc: "Agent 完成测试任务\n生成 events.ndjson" },
    { num: "2", title: "截图逐帧提取", desc: "每一步操作前截图\nBase64 编码存储" },
    { num: "3", title: "LLM 视觉对比", desc: "多模态模型判断\n页面状态是否相同" },
    { num: "4", title: "路径精简输出", desc: "去除冗余步骤\n生成优化路径" },
  ];

  const flowCardW = 2.1;
  const flowCardH = 0.95;
  const flowGap = 0.18;
  const flowStartY = 2.05;

  for (let i = 0; i < flowSteps.length; i++) {
    const s = flowSteps[i];
    const x = 5.2;
    const y = flowStartY + i * (flowCardH + flowGap);

    // Card background
    slide1.addShape(pres.shapes.RECTANGLE, {
      x, y, w: flowCardW, h: flowCardH,
      fill: { color: C.cardBg },
      shadow: makeShadow(),
    });

    // Number circle
    slide1.addShape(pres.shapes.OVAL, {
      x: x + 0.12, y: y + 0.15, w: 0.32, h: 0.32,
      fill: { color: i % 2 === 0 ? C.teal : C.accent },
    });
    slide1.addText(s.num, {
      x: x + 0.12, y: y + 0.15, w: 0.32, h: 0.32,
      fontSize: 13, fontFace: "Microsoft YaHei",
      color: C.white, bold: true, align: "center", valign: "middle", margin: 0,
    });

    // Title
    slide1.addText(s.title, {
      x: x + 0.55, y: y + 0.1, w: 1.4, h: 0.3,
      fontSize: 12, fontFace: "Microsoft YaHei",
      color: C.darkText, bold: true, margin: 0, valign: "middle",
    });

    // Description
    slide1.addText(s.desc, {
      x: x + 0.55, y: y + 0.42, w: 1.45, h: 0.5,
      fontSize: 9, fontFace: "Microsoft YaHei",
      color: C.muted, margin: 0, lineSpacingMultiple: 1.3,
    });

    // Arrow between cards
    if (i < flowSteps.length - 1) {
      const arrowY = y + flowCardH + 0.02;
      slide1.addText("\u25BC", {
        x: x + 0.9, y: arrowY, w: 0.3, h: 0.16,
        fontSize: 9, color: C.teal, align: "center", margin: 0,
      });
    }
  }

  // ── Key Metrics Bar (Bottom) ──
  slide1.addShape(pres.shapes.RECTANGLE, {
    x: 0.6, y: 4.75, w: 9.0, h: 0.7,
    fill: { color: C.midnight },
  });

  const metrics = [
    { label: "逆向扫描算法", value: "O(n\u00B2) 最坏" },
    { label: "双 Prompt 策略", value: "相邻/非相邻分离" },
    { label: "流式进度输出", value: "NDJSON 实时反馈" },
    { label: "错误容错", value: "API 异常安全降级" },
  ];

  const metricW = 9.0 / metrics.length;
  for (let i = 0; i < metrics.length; i++) {
    const m = metrics[i];
    slide1.addText(m.value, {
      x: 0.6 + i * metricW, y: 4.78, w: metricW, h: 0.35,
      fontSize: 12, fontFace: "Microsoft YaHei",
      color: C.white, bold: true, align: "center", margin: 0, valign: "middle",
    });
    slide1.addText(m.label, {
      x: 0.6 + i * metricW, y: 5.08, w: metricW, h: 0.3,
      fontSize: 9, fontFace: "Microsoft YaHei",
      color: "94A3B8", align: "center", margin: 0, valign: "middle",
    });
  }

  // ═══════════════════════════════════════════
  // SLIDE 2 — Technical Details
  // ═══════════════════════════════════════════
  const slide2 = pres.addSlide();
  slide2.background = { color: C.offWhite };

  // Left accent bar
  slide2.addShape(pres.shapes.RECTANGLE, {
    x: 0, y: 0, w: 0.06, h: 5.625,
    fill: { color: C.teal },
  });

  // Title
  slide2.addText("技术实现细节", {
    x: 0.6, y: 0.3, w: 9, h: 0.6,
    fontSize: 32, fontFace: "Microsoft YaHei",
    color: C.midnight, bold: true, margin: 0,
  });

  slide2.addShape(pres.shapes.LINE, {
    x: 0.6, y: 0.95, w: 9.0, h: 0,
    line: { color: C.lightGray, width: 1 },
  });

  // ── Left Column: Algorithm ──
  slide2.addImage({ data: iconCompare, x: 0.6, y: 1.15, w: 0.3, h: 0.3 });
  slide2.addText("逆向扫描去冗余算法", {
    x: 1.05, y: 1.15, w: 4, h: 0.3,
    fontSize: 15, fontFace: "Microsoft YaHei",
    color: C.navy, bold: true, margin: 0, valign: "middle",
  });

  const algoSteps = [
    "从最后一步开始，向前逐一扫描",
    "将步骤截图两两发送给 LLM 多模态模型",
    "若 step A 与 step C 页面状态相同，删除 A\u200B~\u200BC-1",
    "第一步（Launch）永久保留，不被删除",
    "未匹配的步骤继续向前扫描，直到遍历完毕",
  ];

  slide2.addText(
    algoSteps.map((s, i) => ({
      text: `${i + 1}. ${s}`,
      options: { bullet: false, breakLine: i < algoSteps.length - 1, fontSize: 11 },
    })),
    {
      x: 0.8, y: 1.55, w: 4.5, h: 1.6,
      fontFace: "Microsoft YaHei",
      color: C.bodyText, margin: 0, lineSpacingMultiple: 1.5,
    }
  );

  // ── Right Column: Dual Prompt ──
  slide2.addImage({ data: iconLayer, x: 5.5, y: 1.15, w: 0.3, h: 0.3 });
  slide2.addText("双 Prompt 策略", {
    x: 5.95, y: 1.15, w: 4, h: 0.3,
    fontSize: 15, fontFace: "Microsoft YaHei",
    color: C.navy, bold: true, margin: 0, valign: "middle",
  });

  // Non-adjacent card
  slide2.addShape(pres.shapes.RECTANGLE, {
    x: 5.5, y: 1.55, w: 4.2, h: 0.7,
    fill: { color: C.cardBg }, shadow: makeShadow(),
  });
  slide2.addShape(pres.shapes.RECTANGLE, {
    x: 5.5, y: 1.55, w: 0.07, h: 0.7,
    fill: { color: C.teal },
  });
  slide2.addText("非相邻步骤", {
    x: 5.75, y: 1.55, w: 3.8, h: 0.3,
    fontSize: 12, fontFace: "Microsoft YaHei",
    color: C.darkText, bold: true, margin: 0, valign: "middle",
  });
  slide2.addText("发送两张截图 + 操作描述，LLM 判断页面状态是否一致", {
    x: 5.75, y: 1.85, w: 3.8, h: 0.35,
    fontSize: 10, fontFace: "Microsoft YaHei",
    color: C.muted, margin: 0, valign: "middle",
  });

  // Adjacent card
  slide2.addShape(pres.shapes.RECTANGLE, {
    x: 5.5, y: 2.4, w: 4.2, h: 0.7,
    fill: { color: C.cardBg }, shadow: makeShadow(),
  });
  slide2.addShape(pres.shapes.RECTANGLE, {
    x: 5.5, y: 2.4, w: 0.07, h: 0.7,
    fill: { color: C.accent },
  });
  slide2.addText("相邻步骤", {
    x: 5.75, y: 2.4, w: 3.8, h: 0.3,
    fontSize: 12, fontFace: "Microsoft YaHei",
    color: C.darkText, bold: true, margin: 0, valign: "middle",
  });
  slide2.addText("额外注入模型 Thinking 上下文，精准判断操作是否产生有效页面变化", {
    x: 5.75, y: 2.7, w: 3.8, h: 0.35,
    fontSize: 10, fontFace: "Microsoft YaHei",
    color: C.muted, margin: 0, valign: "middle",
  });

  // ── Bottom: Integration & Features ──
  slide2.addImage({ data: iconCut, x: 0.6, y: 3.4, w: 0.3, h: 0.3 });
  slide2.addText("工程特性", {
    x: 1.05, y: 3.4, w: 2, h: 0.3,
    fontSize: 15, fontFace: "Microsoft YaHei",
    color: C.navy, bold: true, margin: 0, valign: "middle",
  });

  const features = [
    { title: "错误容错", desc: "LLM API 调用异常时安全降级，默认判定为不同，避免误删有效步骤" },
    { title: "时间统计", desc: "每步对比记录耗时，结果输出总耗时，便于性能监控与优化" },
    { title: "流式进度", desc: "NDJSON 实时推送对比进度（step X vs Y），Web 端实时展示" },
    { title: "Hapray 集成", desc: "优化路径可直接生成精简版 Hapray 脚本，减少无效操作" },
  ];

  const featCols = 2;
  const featRows = 2;
  const featCardW = 4.55;
  const featCardH = 0.6;
  const featGapX = 0.2;
  const featGapY = 0.15;
  const featStartX = 0.6;
  const featStartY = 3.8;

  for (let i = 0; i < features.length; i++) {
    const f = features[i];
    const col = i % featCols;
    const row = Math.floor(i / featCols);
    const x = featStartX + col * (featCardW + featGapX);
    const y = featStartY + row * (featCardH + featGapY);

    slide2.addShape(pres.shapes.RECTANGLE, {
      x, y, w: featCardW, h: featCardH,
      fill: { color: C.cardBg }, shadow: makeShadow(),
    });

    slide2.addText(f.title, {
      x: x + 0.15, y: y + 0.05, w: 4.2, h: 0.25,
      fontSize: 11, fontFace: "Microsoft YaHei",
      color: C.darkText, bold: true, margin: 0, valign: "middle",
    });
    slide2.addText(f.desc, {
      x: x + 0.15, y: y + 0.3, w: 4.2, h: 0.25,
      fontSize: 9, fontFace: "Microsoft YaHei",
      color: C.muted, margin: 0, valign: "middle",
    });
  }

  // ── Bottom bar: File list ──
  slide2.addShape(pres.shapes.RECTANGLE, {
    x: 0.6, y: 5.05, w: 9.0, h: 0.45,
    fill: { color: C.midnight },
  });
  slide2.addText("涉及文件:  path_dedup.py  |  events_to_hypium.py  |  dedup/route.ts  |  hypium/route.ts  |  [runId]/page.tsx", {
    x: 0.8, y: 5.05, w: 8.6, h: 0.45,
    fontSize: 10, fontFace: "Consolas",
    color: "94A3B8", margin: 0, valign: "middle",
  });

  // ── Save ──
  await pres.writeFile({ fileName: "D:\\autoglm\\autoglm\\docs\\路径去冗余.pptx" });
  console.log("Done! Saved to docs/路径去冗余.pptx");
}

main().catch(console.error);
