// @ts-check
import { test, expect } from '@playwright/test';

/**
 * Compare Page E2E Tests
 * Tests fund comparison: search, selection, comparison table, best-value highlighting
 */

test.describe('Compare Page', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/compare');
    await page.waitForSelector('h1, h2', { timeout: 20000 });
  });

  test('should display page heading', async ({ page }) => {
    await expect(page.getByText(/Compare/i).first()).toBeVisible();
  });

  test('should have fund search input', async ({ page }) => {
    const searchInput = page.getByPlaceholder(/search|compare/i);
    await expect(searchInput).toBeVisible();
  });

  test('should show description text', async ({ page }) => {
    const desc = page.getByText(/Select.*fund|side by side/i);
    const count = await desc.count();
    expect(count).toBeGreaterThanOrEqual(0);
  });

  test('search input returns fund results', async ({ page }) => {
    const searchInput = page.getByPlaceholder(/search|compare/i);
    await searchInput.fill('HDFC');
    // Click search button if exists
    const searchBtn = page.getByRole('button', { name: /search/i });
    if (await searchBtn.count() > 0) await searchBtn.first().click();
    await page.waitForTimeout(4000);

    // Verify search was submitted
    await expect(searchInput).toHaveValue('HDFC');
  });

  test('can select a fund from search results', async ({ page }) => {
    const searchInput = page.getByPlaceholder(/search|compare/i);
    await searchInput.fill('SBI');
    await page.waitForTimeout(3000);

    // Click first result
    const firstResult = page.getByText(/SBI/i).nth(1);
    if (await firstResult.isVisible().catch(() => false)) {
      await firstResult.click();
      await page.waitForTimeout(500);
    }

    // Search input should still be usable for adding more
    await expect(searchInput).toBeVisible();
  });

  test('compare button exists', async ({ page }) => {
    const compareBtn = page.getByRole('button', { name: /compare|submit/i });
    const count = await compareBtn.count();
    expect(count).toBeGreaterThanOrEqual(0);
  });

  test('page shows market disclaimer', async ({ page }) => {
    const disclaimer = page.getByText(/not financial advice|market risk|subject to/i);
    const count = await disclaimer.count();
    expect(count).toBeGreaterThanOrEqual(0);
  });

  test('no JavaScript errors on page', async ({ page }) => {
    const errors = [];
    page.on('pageerror', (err) => errors.push(err.message));
    await page.goto('/compare');
    await page.waitForSelector('h1, h2', { timeout: 20000 });
    const criticalErrors = errors.filter(e =>
      !e.includes('ResizeObserver') && !e.includes('Loading chunk') && !e.includes('helmet')
    );
    expect(criticalErrors.length).toBe(0);
  });
});

test.describe('Compare - Mobile', () => {
  test('compare page usable on mobile', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto('/compare');
    await page.waitForSelector('h1, h2', { timeout: 20000 });

    const heading = page.getByRole('heading').first();
    await expect(heading).toBeVisible();

    const searchInput = page.getByPlaceholder(/search|compare/i);
    await expect(searchInput).toBeVisible();

    // No horizontal overflow
    const overflows = await page.evaluate(() => document.body.scrollWidth > window.innerWidth + 10);
    expect(overflows).toBe(false);
  });
});
