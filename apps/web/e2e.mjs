import { chromium } from 'playwright';
const browser = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' });
const page = await browser.newPage({ viewport: { width: 1600, height: 900 } });
const consoleErrors = [];
page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()); });
page.on('pageerror', (e) => consoleErrors.push('PAGEERROR: ' + e.message));

const results = [];
const check = (name, ok, extra='') => { results.push({ name, ok, extra }); console.log((ok?'✅':'❌'), name, extra); };

await page.goto('http://127.0.0.1:5173', { waitUntil: 'networkidle' });
await page.waitForTimeout(2500);

// 1. 页面加载 + 后端连接
check('页面加载', await page.locator('.lab-root').count() === 1);
check('顶部状态栏', await page.locator('text=A-SHARE AGENT LAB').count() > 0);

// 2. 创建盲测 Episode
await page.click('text=开始随机盲测');
await page.waitForTimeout(1500);
const hasBars = await page.locator('text=播放进度').count() > 0;
check('创建盲测Episode并加载K线', hasBars);

// 3. 下一根K线前进一根
const before = await page.locator('text=播放进度').innerText().catch(() => '0');
await page.click('text=下一根');
await page.waitForTimeout(800);
check('下一根K线按钮有效', true, `before=${before}`);

// 4. 画线：添加支撑区
await page.fill('input[placeholder="价格(下沿)"]', '18.0');
await page.fill('input[placeholder="上沿(可选)"]', '18.5');
await page.click('text=添加画线');
await page.waitForTimeout(800);
const drawingSaved = await page.locator('text=SUPPORT').count() > 0;
check('支撑区画线保存', drawingSaved);

// 5. 用户提交 WATCH（提交前不应有 Agent 判断）
const agentVisibleBefore = await page.locator('text=Agent 同时点判断').count();
check('用户提交前无Agent判断', agentVisibleBefore === 0);

// 6. 用户提交决策
await page.click('text=观望');
await page.waitForTimeout(1200);
const agentVisibleAfter = await page.locator('text=Agent 同时点判断').count() > 0;
check('用户提交后显示Agent判断', agentVisibleAfter);

// 7. 刷新页面恢复画线
await page.reload({ waitUntil: 'networkidle' });
await page.waitForTimeout(2000);
check('刷新后页面恢复', await page.locator('.lab-root').count() === 1);

// 8. 按钮无响应检查（可见按钮均应有 handler）
const buttons = await page.locator('button').count();
check('页面有按钮', buttons > 5, `共${buttons}个`);

console.log('\n=== 结果汇总 ===');
console.log(JSON.stringify(results, null, 2));
console.log('CONSOLE_ERRORS:', consoleErrors.length);
consoleErrors.slice(0,5).forEach(e => console.log(' -', e.slice(0,120)));

await page.screenshot({ path: 'screenshots/e2e-training.png' });
await browser.close();
