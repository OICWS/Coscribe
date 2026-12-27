const assert = require('node:assert/strict');
const { isDeepStrictEqual } = require('node:util');

// The image and the input must share a coordinate system. See NOTICE.md
// for the MIT source of this port. The budgets apply only to the lab.
function targetImageSize(width, height) {
  if (![width, height].every(value => Number.isSafeInteger(value) && value > 0)) {
    throw new Error('Invalid screenshot dimensions.');
  }
  if (height > width) return targetImageSize(height, width).reverse();
  const fits = (w, h) => w <= 1568 && Math.ceil(w / 28) * Math.ceil(h / 28) <= 1568;
  if (fits(width, height)) return [width, height];
  const aspect = width / height;
  const scaled = w => {
    const h = w / aspect;
    // Python round() chooses the even integer at a tie.
    return Math.max(h % 2 === 0.5 ? Math.floor(h) : Math.round(h), 1);
  };
  let low = 1, high = width;
  while (high - low > 1) {
    const mid = Math.floor((low + high) / 2);
    if (fits(mid, scaled(mid))) low = mid;
    else high = mid;
  }
  return [low, scaled(low)];
}

function imagePoint({ width, height, view }, currentView, x, y) {
  if (!isDeepStrictEqual(view, currentView)) throw new Error('The screenshot is stale.');
  if (![x, y].every(Number.isInteger) || x < 0 || y < 0 || x >= width || y >= height) {
    throw new Error('The point is outside the screenshot.');
  }
  return { x: x * view.width / width, y: y * view.height / height };
}

async function observe(page, cdp, viewport) {
  const [w, h] = targetImageSize(viewport.width, viewport.height);
  const geometry = () => page.evaluate(() => ({
    width: innerWidth, height: innerHeight, scale: devicePixelRatio, scrollX, scrollY,
    document: performance.timeOrigin,
  }));
  const view = await geometry();
  assert.equal(view.width, viewport.width);
  assert.equal(view.height, viewport.height);
  const { data } = await cdp.send('Page.captureScreenshot', {
    format: 'png', clip: { x: 0, y: 0, ...viewport, scale: w / viewport.width },
  });
  const png = Buffer.from(data, 'base64');
  // Chromium can round one dimension down. Anchor coordinates to the actual PNG.
  const width = png.readUInt32BE(16), height = png.readUInt32BE(20);
  assert.ok(width === w && Math.abs(height - h) <= 1);
  const target = async ({ x, y }) => {
    const px = Math.floor(x * width / viewport.width), py = Math.floor(y * height / viewport.height);
    return imagePoint({ width, height, view }, await geometry(), px, py);
  };
  return { width, height, target, png };
}

module.exports = { imagePoint, observe, targetImageSize };
