import { expect, test, type Page } from '@playwright/test';

// One fresh citizen per test run, English UI. Covers the main citizen journeys end to end against the real API.
const user = `asha${Date.now().toString(36)}`;
const password = 'E2e@12345';

async function signIn(page: Page) {
  await page.addInitScript(() => {
    if (!localStorage.getItem('i18nextLng')) localStorage.setItem('i18nextLng', 'en');
    if (!localStorage.getItem('jv.prefs')) localStorage.setItem('jv.prefs', JSON.stringify({ state: { onboarded: true, lang: 'en' }, version: 1 }));
  });
  const r = await page.request.post('/api/v1/auth/login', { data: { username: user, password } });
  if (r.status() === 401) {
    const s = await page.request.post('/api/v1/auth/signup', { data: { username: user, password, name: 'Asha Verma' } });
    expect(s.status()).toBeLessThan(400);
  }
}

test.describe.configure({ mode: 'serial' });

test('sign up through the form', async ({ page }, info) => {
  test.skip(info.project.name !== 'desktop', 'one account is enough');
  await page.addInitScript(() => localStorage.setItem('i18nextLng', 'en'));
  await page.goto('/signup');
  await page.locator('#name').fill('Asha Verma');
  await page.locator('#username').fill(user);
  await page.locator('#password').fill(password);
  await page.locator('form button[type=submit]').click();
  await expect(page).toHaveURL(/\/(onboarding|app)/);   // new citizens see the 3-step onboarding first
  await expect(page.getByRole('heading', { name: 'Choose your language' })).toBeVisible();
});

test('feed: post, like, comment', async ({ page }) => {
  await signIn(page);
  await page.goto('/app');
  await expect(page.getByRole('heading').first()).toBeVisible();
  const r = await page.request.post('/api/v1/posts', {
    data: { kind: 'flagged', category: 'roads', text: `Pothole near the bus stop ${Date.now()}` },
  });
  expect(r.status(), await r.text()).toBeLessThan(400);
  const post = await r.json();
  const id = post.id ?? post.post?.id;
  await page.goto(`/app/posts/${id}`);
  await expect(page.getByText('Pothole near the bus stop')).toBeVisible();
  const like = await page.request.post(`/api/v1/posts/${id}/like`);
  expect(like.status()).toBeLessThan(400);
  const c = await page.request.post(`/api/v1/posts/${id}/comments`, { data: { text: 'Seen it too' } });
  expect(c.status()).toBeLessThan(400);
  await page.reload();
  await expect(page.getByText('Seen it too')).toBeVisible();
});

test('report a complaint by text', async ({ page }) => {
  await signIn(page);
  await page.goto('/app/report');
  await page.getByTestId('composer-input').fill('The street light near the bus stop has been off for a week, Kukatpally');
  await page.getByTestId('composer-send').click();
  const card = page.getByTestId('confirmation-card');
  for (let i = 0; i < 6 && !(await card.isVisible()); i++) {
    // Follow-up questions: answer "that's all" until the confirmation card shows.
    const input = page.getByTestId('composer-input');
    await page.waitForTimeout(1500);
    if (await card.isVisible()) break;
    if (await input.isEnabled()) {
      await input.fill("that's all");
      await page.getByTestId('composer-send').click();
    }
  }
  await expect(card).toBeVisible();
  await expect(page.getByTestId('routing-line')).toContainText(/street ?light/i);
  await page.getByTestId('confirm-submit').locator('visible=true').first().click();
  // Either a new complaint id, or (when the same issue was just reported) the duplicate sheet: tap "+1 / Me too".
  const filed = page.getByText(/GRV-\d{4}-\d{6}/).first();
  const sheet = page.getByTestId('duplicate-sheet');
  await expect(filed.or(sheet)).toBeVisible();
  if (await sheet.isVisible()) {
    await expect(sheet).toContainText(/(person|people) reported this/i);
    await page.getByTestId('dup-support-0').click();
    await expect(page.getByTestId('support-celebration')).toBeVisible();
  }
});

test('climate, map and scorecard pages load', async ({ page }) => {
  await signIn(page);
  await page.goto('/app/climate');
  await expect(page.getByTestId('aqi-model')).toBeVisible();
  await expect(page.getByText(/waterlogging/i).first()).toBeVisible();
  await page.goto('/app/map');
  await expect(page.locator('.leaflet-container')).toBeVisible();
  await page.goto('/app/scorecard');
  await expect(page.getByTestId('city-card')).toBeVisible();          // city score with mayor, deputy mayor, commissioner
  await expect(page.getByTestId('city-officials')).toContainText('Mayor');
  await expect(page.getByTestId('ward-row').first()).toBeVisible();   // ranked wards with their councillors
  await page.getByTestId('ward-row').first().click();
  await expect(page.getByTestId('ward-sheet')).toBeVisible();
  await expect(page.getByTestId('score-breakdown')).toBeVisible();
  await expect(page.getByTestId('open-data')).toBeVisible();          // CSV / GeoJSON / Open311 links
});

test('disaster tools: flood replay, ward heat, I need help', async ({ page }) => {
  await signIn(page);
  await page.goto('/app/climate');
  // replay of the July 2022 flood: lead time computed by the flood model from stored data (no network needed)
  await expect(page.getByTestId('replay-lead')).toContainText('2022');
  await page.getByTestId('replay-play').click();
  await expect(page.getByTestId('ward-heat')).toBeVisible();          // satellite ward heat list
  await expect(page.getByTestId('what-if')).toBeVisible();            // advanced sliders, collapsed by default
  // "I need help" reaches the staff list
  await page.getByTestId('need-help').click();
  await page.getByRole('button', { name: 'Older person' }).click();
  await page.getByRole('button', { name: /Medicine or doctor/ }).click();
  await page.getByPlaceholder('Area, street or landmark').fill('Near Malakpet bus depot');
  await page.getByTestId('help-submit').click();
  await expect(page.getByTestId('help-sent')).toBeVisible();
});

test('no horizontal scroll on main pages', async ({ page }) => {
  await signIn(page);
  for (const path of ['/app', '/app/report', '/app/climate', '/app/notifications', '/app/profile', '/app/map', '/app/scorecard']) {
    await page.goto(path);
    await page.waitForLoadState('networkidle');
    const [sw, w] = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
    expect(sw, `${path} overflows`).toBeLessThanOrEqual(w + 1);
  }
});

test('switch to Hindi', async ({ page }) => {
  await signIn(page);
  await page.goto('/app/climate');
  await expect(page.getByRole('heading', { name: 'Climate', exact: true })).toBeVisible();
  await page.getByRole('button', { name: /Language: English/ }).click();
  await page.getByRole('menuitem', { name: /हिन्दी/ }).click();
  await expect(page.getByRole('heading', { name: 'मौसम और जलवायु' })).toBeVisible();
  await page.getByRole('button', { name: /भाषा/ }).click();      // back to English for later runs
  await page.getByRole('menuitem', { name: /English/ }).click();
  await expect(page.getByRole('heading', { name: 'Climate', exact: true })).toBeVisible();
});
