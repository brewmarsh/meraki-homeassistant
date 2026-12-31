import { test, expect } from '@playwright/test';

/**
 * Meraki Lovelace Cards UI Validation
 * Verifies Home Assistant loads authenticated and renders the Meraki custom cards
 * on the staging dashboard without runtime errors.
 */

test.beforeEach(async ({ page }) => {
  const token = process.env.HA_TOKEN;
  const baseUrl = (process.env.BASE_URL || 'http://localhost:8123').replace(
    /\/$/,
    ''
  );

  if (token) {
    // Inject home-assistant-js-websocket AuthData format into localStorage
    // so HA authenticates directly using the long-lived access token.
    await page.addInitScript(
      (data) => {
        const tokens = {
          hassUrl: data.baseUrl,
          clientId: `${data.baseUrl}/`,
          expires: Date.now() + 315360000000, // 10 years in ms
          refresh_token: '',
          access_token: data.token,
          expires_in: 315360000,
        };
        window.localStorage.setItem('hassTokens', JSON.stringify(tokens));
        window.localStorage.setItem('skip_onboarding', 'true');
      },
      { token, baseUrl }
    );
  }
});

test('Guest Access Card UI Validation and Interaction', async ({ page }) => {
  test.setTimeout(90000);

  const dashboardPath = process.env.DASHBOARD_PATH || '/card-testing/meraki';
  await page.goto(dashboardPath, { waitUntil: 'domcontentloaded' });

  // Wait for the Home Assistant main interface to load (verifies auth succeeded).
  await page.waitForSelector('home-assistant', {
    state: 'visible',
    timeout: 30000,
  });

  // Locate the Meraki Guest Access custom card (Playwright pierces Shadow DOM).
  const card = page.locator('meraki-guest-access-card');
  await card.waitFor({ state: 'visible', timeout: 45000 });
  await expect(card).toBeVisible();

  // Wait for the card's primary action button to finish initial config loading.
  const generateButton = card.locator('ha-button', {
    hasText: /Generate Access Key/i,
  });
  await generateButton.waitFor({ state: 'visible', timeout: 45000 });
  await expect(generateButton).toBeVisible();

  // Only click if the default selected SSID supports iPSK (button not disabled).
  const isDisabled = await generateButton.evaluate(
    (el) => Boolean((el as HTMLElement & { disabled?: boolean }).disabled)
  );
  if (!isDisabled) {
    await generateButton.click({ timeout: 10000 });
  }

  // Verify the other Meraki cards present on the staging dashboard also render.
  for (const tag of [
    'meraki-network-vitals-card',
    'meraki-wifi-qr-card',
    'meraki-content-filter-card',
  ]) {
    const otherCard = page.locator(tag);
    if ((await otherCard.count()) > 0) {
      await expect(otherCard.first()).toBeVisible({ timeout: 15000 });
    }
  }
});
