// Temporary: submission screenshots (deleted after use).
import { chromium } from 'playwright';
import path from 'node:path';

const OUT = path.resolve(process.cwd(), '..', '..', 'submission_screenshots');
const B = 'http://localhost:5173';
const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, locale: 'en-IN' });
await ctx.addInitScript(() => {
  if (!localStorage.getItem('jv.prefs')) localStorage.setItem('jv.prefs', JSON.stringify({ state: { onboarded: true }, version: 1 }));
});
const page = await ctx.newPage();

async function login(user) {
  await page.goto(B + '/');
  await page.evaluate(async (u) => {
    await fetch('/api/v1/auth/logout', { method: 'POST', credentials: 'include' }).catch(() => {});
    await fetch('/api/v1/auth/login', {
      method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: u, password: u }),
    });
  }, user);
}
const shot = (name) => page.screenshot({ path: path.join(OUT, name) });
async function section(sel, name, wait = 1500) {
  const el = page.locator(sel).first();
  await el.scrollIntoViewIfNeeded();
  await page.waitForTimeout(wait);
  await el.screenshot({ path: path.join(OUT, name) });
}
const settle = (ms = 4000) => page.waitForLoadState('networkidle').catch(() => {}).then(() => page.waitForTimeout(ms));

await login('lakshmi');
await page.goto(B + '/app'); await settle();
await shot('01_community_feed.png');

await page.goto(B + '/app/report?mode=text'); await settle(2000);
await page.getByPlaceholder('Describe the problem…').fill('चारमीनार के पास 3 दिन से नाली जाम है और गंदा पानी पूरी सड़क पर बह रहा है');
await page.keyboard.press('Enter'); await page.waitForTimeout(9000);
await page.getByRole('button', { name: 'Skip' }).last().click().catch(() => {}); await page.waitForTimeout(9000);
await shot('02_report_in_hindi_ai_routing.png');

await page.goto(B + '/app/climate'); await settle(9000);
await shot('03_climate_weather_air_quality.png');
await section('#waterlogging', '04_waterlogging_hotspots_map.png', 3000);
await section('#ward-heat', '05_satellite_ward_heat.png');
await section('#floods', '06_flood_forecast_with_reasons.png');
const replay = page.locator('#flood-replay');
await replay.scrollIntoViewIfNeeded();
await replay.getByRole('slider').first().focus();
await page.keyboard.press('End'); await page.waitForTimeout(1500);
await replay.screenshot({ path: path.join(OUT, '07_flood_replay_july_2022.png') });

await page.goto(B + '/app/scorecard'); await settle(5000);
await shot('08_ward_scorecard.png');
await page.goto(B + '/app/map'); await settle(6000);
await shot('09_city_complaints_map.png');

await login('admin');
await page.goto(B + '/admin'); await settle(9000);
await shot('10_admin_command_center.png');
await page.goto(B + '/admin/analytics'); await settle(6000);
await shot('11_admin_analytics.png');
await page.goto(B + '/admin/help'); await settle(3000);
await shot('12_people_who_need_help.png');

await login('ravi.roads');
await page.goto(B + '/officer/case/GRV-2026-000666'); await settle(5000);
await shot('13_officer_ai_fix_check.png');

await browser.close();
console.log('saved to', OUT);
