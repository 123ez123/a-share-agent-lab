import { chromium } from 'playwright';
const browser = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' });
const page = await browser.newPage({ viewport: { width: 1600, height: 900 } });
const consoleErrors = [];
page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()); });
const results = [];
const check = (n, ok) => { results.push({n, ok}); console.log((ok?'✅':'❌'), n); };

await page.goto('http://127.0.0.1:5173', { waitUntil: 'networkidle' });
await page.waitForTimeout(2500);

// 1. 导航到 Episode 历史
await page.click('text=Episode 历史/复盘');
await page.waitForTimeout(1200);
check('Episode历史页加载', await page.locator('text=Episode 历史').count() > 0);

// 2. 导航到对比统计
await page.click('text=对比统计');
await page.waitForTimeout(1200);
check('对比统计页加载', await page.locator('text=用户 vs Agent 对比统计').count() > 0);

// 3. 导航到参数页
await page.click('text=我的交易方法');
await page.waitForTimeout(1200);
check('参数页加载', await page.locator('text=我的交易方法').count() > 0);
check('参数来源标签', await page.locator('text=PROVISIONAL_ENGINEERING_DEFAULT').count() > 0);

// 4. 返回训练台
await page.click('text=历史训练');
await page.waitForTimeout(1200);
check('返回训练台', await page.locator('text=开始随机盲测').count() > 0);

console.log('\n结果:', JSON.stringify(results));
console.log('CONSOLE_ERRORS:', consoleErrors.length);
consoleErrors.slice(0,5).forEach(e => console.log(' -', e.slice(0,120)));
await page.screenshot({ path: 'screenshots/e2e2-panels.png' });
await browser.close();
