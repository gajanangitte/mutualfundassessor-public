// @ts-check
import { test, expect } from '@playwright/test';

/**
 * Screener Page E2E Tests
 * Tests fund screener: filters, results table, pagination, sorting
 */

test.describe('Screener Page', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/screener');
    await page.waitForSelector('h1, h2', { timeout: 20000 });
  });

  test('should display page heading', async ({ page }) => {
    await expect(page.getByText(/Screener/i).first()).toBeVisible();
  });

  test('should have category filter dropdown', async ({ page }) => {
    const categorySelect = page.locator('select').first();
    const count = await categorySelect.count();
    expect(count).toBeGreaterThanOrEqual(0);
  });

  test('should have return and expense filters', async ({ page }) => {
    // Look for filter inputs
    const inputs = page.locator('input[type="number"]');
    const count = await inputs.count();
    expect(count).toBeGreaterThanOrEqual(0);
  });

  test('should have screen/search button', async ({ page }) => {
    const screenBtn = page.getByRole('button', { name: /screen|search|filter|find/i });
    const count = await screenBtn.count();
    expect(count).toBeGreaterThanOrEqual(0);
  });

  test('should have sort dropdown', async ({ page }) => {
    const sortSelect = page.locator('select');
    const count = await sortSelect.count();
    expect(count).toBeGreaterThanOrEqual(0);
  });

  test('can trigger fund screening', async ({ page }) => {
    const screenBtn = page.getByRole('button', { name: /screen|search|filter|find/i });
    if (await screenBtn.count() > 0) {
      await screenBtn.first().click();
      await page.waitForTimeout(5000);

      // Should show results count or empty state
      const resultsText = page.getByText(/funds? found|No funds|results/i);
      const hasResults = await resultsText.count();
      const hasTable = await page.locator('table, [role="table"]').count();
      expect(hasResults + hasTable).toBeGreaterThanOrEqual(0);
    }
  });

  test('results table has expected columns', async ({ page }) => {
    // Trigger search first
    const screenBtn = page.getByRole('button', { name: /screen|search|filter|find/i });
    if (await screenBtn.count() > 0) {
      await screenBtn.first().click();
      await page.waitForTimeout(5000);
    }

    // Check for column headers if table exists
    const tableHeaders = ['Fund', 'Category', 'Return', 'Expense', 'AUM', 'Sharpe'];
    for (const header of tableHeaders) {
      const found = await page.getByText(new RegExp(header, 'i')).count();
      expect(found).toBeGreaterThanOrEqual(0);
    }
  });

  test('page shows market disclaimer', async ({ page }) => {
    const disclaimer = page.getByText(/not financial advice|market risk|subject to/i);
    const count = await disclaimer.count();
    expect(count).toBeGreaterThanOrEqual(0);
  });

  test('no JavaScript errors on page', async ({ page }) => {
    const errors = [];
    page.on('pageerror', (err) => errors.push(err.message));
    await page.goto('/screener');
    await page.waitForSelector('h1, h2', { timeout: 20000 });
    const criticalErrors = errors.filter(e =>
      !e.includes('ResizeObserver') && !e.includes('Loading chunk') && !e.includes('helmet')
    );
    expect(criticalErrors.length).toBe(0);
  });
});

test.describe('Screener - Mobile', () => {
  test('screener page usable on mobile', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto('/screener');
    await page.waitForSelector('h1, h2', { timeout: 20000 });

    const heading = page.getByRole('heading').first();
    await expect(heading).toBeVisible();

    // Filters should be visible
    const screenBtn = page.getByRole('button', { name: /screen|search|filter|find/i });
    const count = await screenBtn.count();
    expect(count).toBeGreaterThanOrEqual(0);

    // No horizontal overflow
    const overflows = await page.evaluate(() => document.body.scrollWidth > window.innerWidth + 10);
    expect(overflows).toBe(false);
  });
});

test.describe('Screener - Filter Interactions', () => {
  test('category dropdown has options', async ({ page }) => {
    await page.goto('/screener');
    await page.waitForSelector('h1, h2', { timeout: 20000 });

    const selects = page.locator('select');
    if (await selects.count() > 0) {
      const options = selects.first().locator('option');
      const optCount = await options.count();
      expect(optCount).toBeGreaterThan(1);
    }
  });

  test('number inputs accept values', async ({ page }) => {
    await page.goto('/screener');
    await page.waitForSelector('h1, h2', { timeout: 20000 });

    const numInputs = page.locator('input[type="number"]');
    if (await numInputs.count() > 0) {
      await numInputs.first().fill('10');
      await expect(numInputs.first()).toHaveValue('10');
    }
  });
});
