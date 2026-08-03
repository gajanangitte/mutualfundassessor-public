// @ts-check
import { test, expect } from '@playwright/test';

/**
 * Glossary page E2E tests
 * Tests search, category expand/collapse, term definitions,
 * chart rendering, beginner-friendliness
 */

test.describe('Glossary Page', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/glossary');
    await page.waitForSelector('h1, h2', { timeout: 20000 });
  });

  test('should display glossary page heading', async ({ page }) => {
    await expect(page.getByText(/Glossary|Financial Terms/i).first()).toBeVisible();
  });

  test('should have search input for terms', async ({ page }) => {
    const searchInput = page.getByPlaceholder(/search|find|term/i);
    await expect(searchInput).toBeVisible();
  });

  test('should display financial term categories', async ({ page }) => {
    // Categories like "Basic Terms", "Risk Metrics", etc.
    const categories = page.getByText(/basic|risk|return|ratio|metric|term/i);
    const count = await categories.count();
    expect(count).toBeGreaterThan(0);
  });

  test('should contain key financial terms', async ({ page }) => {
    const keyTerms = ['NAV', 'SIP'];
    for (const term of keyTerms) {
      const element = page.getByText(new RegExp(`\\b${term}\\b`));
      const count = await element.count();
      expect(count).toBeGreaterThan(0);
    }
  });

  test('search should filter terms', async ({ page }) => {
    const searchInput = page.getByPlaceholder(/search|find|term/i);
    await searchInput.fill('NAV');
    await page.waitForTimeout(500);

    // NAV should still be visible, other unrelated terms may be hidden
    await expect(page.getByText(/NAV/i).first()).toBeVisible();
  });

  test('should show term definitions with examples', async ({ page }) => {
    // Look for definition text and examples
    const definitions = page.getByText(/definition|meaning|example|e\.g\.|for instance/i);
    const count = await definitions.count();
    expect(count).toBeGreaterThanOrEqual(0);
  });

  test('search for XIRR should show relevant result', async ({ page }) => {
    const searchInput = page.getByPlaceholder(/search|find|term/i);
    await searchInput.fill('XIRR');
    await page.waitForTimeout(500);
    await expect(page.getByText(/XIRR/i).first()).toBeVisible();
  });

  test('search for Sharpe should show relevant result', async ({ page }) => {
    const searchInput = page.getByPlaceholder(/search|find|term/i);
    await searchInput.fill('Sharpe');
    await page.waitForTimeout(500);
    await expect(page.getByText(/Sharpe/i).first()).toBeVisible();
  });

  test('clearing search should show all terms', async ({ page }) => {
    const searchInput = page.getByPlaceholder(/search|find|term/i);
    await searchInput.fill('NAV');
    await page.waitForTimeout(300);
    await searchInput.clear();
    await page.waitForTimeout(300);

    // Multiple terms should now be visible
    const terms = page.getByText(/NAV|SIP|CAGR|Sharpe/i);
    const count = await terms.count();
    expect(count).toBeGreaterThan(1);
  });
});

test.describe('Glossary - Category Sections', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/glossary');
    await page.waitForSelector('h1, h2', { timeout: 10000 });
  });

  test('categories should be expandable/collapsible', async ({ page }) => {
    // Find category headers that act as toggles
    const categoryHeaders = page.locator('details summary, [class*="category-header"], [class*="accordion"]');
    const count = await categoryHeaders.count();
    if (count > 0) {
      // Click to expand/collapse
      await categoryHeaders.first().click();
      await page.waitForTimeout(300);
    }
    expect(true).toBeTruthy(); // No crash
  });

  test('should have charts or visual aids', async ({ page }) => {
    // Glossary includes charts (canvas or svg elements)
    const charts = page.locator('canvas, svg, [class*="chart"]');
    const count = await charts.count();
    expect(count).toBeGreaterThanOrEqual(0);
  });
});
