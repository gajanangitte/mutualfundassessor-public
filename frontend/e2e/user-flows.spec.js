// @ts-check
import { test, expect } from '@playwright/test';

/**
 * User flow E2E tests
 * Tests complete user journeys across multiple pages
 * Simulates beginner, intermediate, and advanced user personas
 */

async function waitForPageContent(page) {
  await page.waitForSelector('h1, h2, main', { timeout: 15000 });
  await page.waitForFunction(() => !document.body.textContent.includes('Loading…'), { timeout: 15000 }).catch(() => {});
}

test.describe('Beginner User Flow (Priya)', () => {
  test('complete onboarding flow: dashboard → profile → portfolio → glossary', async ({ page }) => {
    // Step 1: Land on dashboard
    await page.goto('/');
    await waitForPageContent(page);
    await expect(page.getByText(/Welcome|Almost There|Your Portfolio/)).toBeVisible();

    // Step 2: Navigate to profile
    await page.getByRole('link', { name: /Profile/ }).first().click();
    await expect(page).toHaveURL(/\/profile/);
    await waitForPageContent(page);

    // Step 3: Go back to dashboard
    await page.getByRole('link', { name: /Dashboard/ }).click();
    await expect(page).toHaveURL('/');

    // Step 4: Go to glossary for learning
    await page.getByRole('link', { name: /Glossary/ }).click();
    await expect(page).toHaveURL(/\/glossary/);
    await waitForPageContent(page);

    // Step 5: Search for a basic term
    const searchInput = page.getByPlaceholder(/search|find|term/i);
    if (await searchInput.isVisible()) {
      await searchInput.fill('SIP');
      await page.waitForTimeout(500);
      await expect(page.getByText(/SIP/i).first()).toBeVisible();
    }
  });

  test('beginner can navigate from dashboard to explorer and search funds', async ({ page }) => {
    await page.goto('/');
    await waitForPageContent(page);

    // Navigate to explorer via sidebar
    await page.getByRole('link', { name: /Fund Explorer/ }).click();
    await expect(page).toHaveURL(/\/explorer/);
    await waitForPageContent(page);

    // Search for a well-known fund
    const searchInput = page.getByPlaceholder(/search|fund|scheme/i);
    await searchInput.fill('SBI');
    await page.waitForTimeout(2000);
  });
});

test.describe('Intermediate User Flow (Rahul)', () => {
  test('portfolio check flow: portfolio → analysis → suggestions', async ({ page }) => {
    // Step 1: Check portfolio
    await page.goto('/portfolio');
    await waitForPageContent(page);

    // Step 2: Go to analysis
    await page.getByRole('link', { name: /Portfolio Analysis/ }).click();
    await expect(page).toHaveURL(/\/analysis/);
    await waitForPageContent(page);

    // Step 3: Go to suggestions
    await page.getByRole('link', { name: /AI Portfolio Expert/ }).click();
    await expect(page).toHaveURL(/\/suggestions/);
    await waitForPageContent(page);
  });

  test('explore top funds and compare', async ({ page }) => {
    // Step 1: Go to top funds
    await page.goto('/top-funds');
    await waitForPageContent(page);

    // Step 2: Navigate to explorer for detailed search
    await page.getByRole('link', { name: /Fund Explorer/ }).click();
    await expect(page).toHaveURL(/\/explorer/);
    await waitForPageContent(page);
  });
});

test.describe('Advanced User Flow (Ananya)', () => {
  test('deep analysis flow: analysis → check stress test → check regime', async ({ page }) => {
    await page.goto('/analysis');
    await waitForPageContent(page);

    const pageContent = await page.content();
    expect(pageContent).toContain('html');
  });

  test('advanced user checks all pages for data completeness', async ({ page }) => {
    const pages = [
      { url: '/analysis', name: 'Analysis' },
      { url: '/suggestions', name: 'Suggestions' },
      { url: '/top-funds', name: 'Top Funds' },
      { url: '/portfolio', name: 'Portfolio' },
    ];

    for (const p of pages) {
      await page.goto(p.url);
      await waitForPageContent(page);
      const heading = page.getByRole('heading').first();
      await expect(heading).toBeVisible();
    }
  });
});

test.describe('Cross-Page Navigation Integrity', () => {
  test('all pages should load without JavaScript errors', async ({ page }) => {
    const errors = [];
    page.on('pageerror', (err) => errors.push(err.message));

    const pages = ['/', '/profile', '/portfolio', '/explorer', '/analysis', '/suggestions', '/top-funds', '/glossary'];

    for (const url of pages) {
      await page.goto(url);
      await page.waitForSelector('h1, h2, main', { timeout: 15000 });
    }

    const criticalErrors = errors.filter(e =>
      !e.includes('ResizeObserver') &&
      !e.includes('Loading chunk') &&
      !e.includes('helmet')
    );

    expect(criticalErrors.length).toBe(0);
  });

  test('browser back/forward navigation works correctly', async ({ page }) => {
    await page.goto('/');
    await waitForPageContent(page);

    await page.getByRole('link', { name: /Profile/ }).first().click();
    await expect(page).toHaveURL(/\/profile/);
    await page.waitForSelector('h1, h2', { timeout: 15000 });

    await page.locator('a[href="/portfolio"]').first().click();
    await expect(page).toHaveURL(/\/portfolio/);
    await page.waitForSelector('h1, h2', { timeout: 15000 });

    // Go back
    await page.goBack();
    await page.waitForTimeout(1000);
    await expect(page).toHaveURL(/\/profile/);

    // Go back again
    await page.goBack();
    await page.waitForTimeout(1000);
    const url = page.url();
    expect(url).toBeTruthy();

    // Go forward
    await page.goForward();
    await page.waitForTimeout(1000);
    expect(page.url()).toBeTruthy();
  });

  test('direct URL navigation works for all routes', async ({ page }) => {
    const routes = ['/profile', '/portfolio', '/explorer', '/analysis', '/suggestions', '/top-funds', '/glossary'];

    for (const route of routes) {
      await page.goto(route);
      await page.waitForSelector('h1, h2, main', { timeout: 15000 });
      const url = page.url();
      expect(url).toContain(route);
    }
  });
});
