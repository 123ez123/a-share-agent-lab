import { chromium } from 'playwright';
const browser = await chromium.launch({ executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe' });
const page = await browser.newPage({ viewport: { width: 1600, height: 900 } });
const errors = [];
page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text().slice(0,150)); });
page.on('pageerror', (e) => errors.push('PAGEERROR: ' + e.message.slice(0,150)));

await page.goto('http://127.0.0.1:5173', { waitUntil: 'domcontentloaded' });
await page.waitForTimeout(3000);
console.log('页面加载完成');

// 逐个点击按钮，记录响应
const buttons = ['随机新局', '下一根', '让 AI 分析', '前进5根'];
for (const label of buttons) {
  const t0 = Date.now();
  try {
    await page.click(`text=${label}`, { timeout: 8000 });
    await page.waitForTimeout(1200);
    console.log(`✅ ${label}: ${Date.now()-t0}ms`);
  } catch (e) {
    console.log(`❌ ${label}: 卡住或失败 ${e.message.slice(0,80)}`);
  }
}

console.log('console错误:', errors.length);
errors.slice(0,8).forEach(e => console.log(' -', e));
await browser.close();
