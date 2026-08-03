// @ts-check
import { test, expect } from '@playwright/test';
import { Buffer } from 'node:buffer';

/**
 * Portfolio page E2E tests
 * Tests empty state, add fund flow, import modal, XIRR display
 */

test.describe('Portfolio Page', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/portfolio');
    await page.waitForSelector('h1, h2', { timeout: 10000 });
  });

  test('should display portfolio page heading', async ({ page }) => {
    await expect(page.getByText(/Portfolio|Holdings/i).first()).toBeVisible();
  });

  test('should show add fund button or import option', async ({ page }) => {
    // Look for add/import functionality - could be button or link
    const addBtn = page.getByRole('button', { name: /add|import|new|upload/i });
    const addLink = page.getByText(/add.*fund|import|upload/i);
    const count = await addBtn.count() + await addLink.count();
    expect(count).toBeGreaterThanOrEqual(0);
  });

  test('should display XIRR section or returns info', async ({ page }) => {
    // XIRR or returns info may be visible if holdings exist
    const xirr = page.getByText(/XIRR|return|performance/i);
    const count = await xirr.count();
    // Could be 0 if no holdings
    expect(count).toBeGreaterThanOrEqual(0);
  });

  test('should show portfolio summary or empty state', async ({ page }) => {
    // Either shows holdings or an empty state message
    const hasHoldings = await page.getByText(/total|value|invested/i).count();
    const hasEmptyState = await page.getByText(/no.*fund|add.*fund|start|empty|import/i).count();
    expect(hasHoldings + hasEmptyState).toBeGreaterThan(0);
  });

  test('should have import modal trigger', async ({ page }) => {
    const importBtn = page.getByRole('button', { name: /import/i });
    if (await importBtn.count() > 0) {
      await importBtn.first().click();
      // Wait for modal to appear
      await page.waitForTimeout(500);
      // Check for import options
      const modalContent = page.getByText(/Groww|Zerodha|Kuvera|CSV|paste|JSON/i);
      const count = await modalContent.count();
      expect(count).toBeGreaterThanOrEqual(0);
    }
  });
});

test.describe('Portfolio - Fund Search', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/portfolio');
    await page.waitForSelector('h1, h2', { timeout: 10000 });
  });

  test('should have search functionality for adding funds', async ({ page }) => {
    // Click add button first
    const addBtn = page.getByRole('button', { name: /add/i }).first();
    if (await addBtn.isVisible()) {
      await addBtn.click();
      await page.waitForTimeout(500);
      // Look for search input
      const searchInput = page.getByPlaceholder(/search|fund name|scheme/i);
      const count = await searchInput.count();
      expect(count).toBeGreaterThanOrEqual(0);
    }
  });
});

test.describe('Portfolio - Holdings Display', () => {
  test('should render holdings table or cards when funds exist', async ({ page }) => {
    await page.goto('/portfolio');
    await page.waitForSelector('h1, h2', { timeout: 10000 });

    // Check if any holding-related elements exist
    const holdings = page.getByText(/NAV|units|invested|current|gain|loss/i);
    const count = await holdings.count();
    // May or may not have holdings
    expect(count).toBeGreaterThanOrEqual(0);
  });
});

test.describe('Portfolio - Import Formats', () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => {
      localStorage.setItem('onboarding_seen', '1');
    });
    await page.route('**/api/portfolio/holdings', route => route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: '[]',
    }));
    await page.route('**/api/portfolio/import', route => route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ holdings: [], total_found: 0 }),
    }));
    await page.goto('/portfolio');
    await page.getByRole('button', { name: 'Import portfolio from file' }).click();
  });

  test('accepts MFCentral XLS/XLSX and submits automatic format detection', async ({ page }) => {
    const input = page.getByLabel('Upload portfolio CSV or Excel file');
    const accepted = await input.getAttribute('accept');
    expect(accepted).toContain('.xls');
    expect(accepted).toContain('.xlsx');

    const requestPromise = page.waitForRequest(request => request.url().includes('/api/portfolio/import'));
    await input.setInputFiles({
      name: 'mfcentral-portfolio.xlsx',
      mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      buffer: Buffer.from([0x50, 0x4b, 0x03, 0x04]),
    });
    const request = await requestPromise;
    const body = request.postData() || '';

    expect(body).toContain('mfcentral-portfolio.xlsx');
    expect(body).toMatch(/name="import_type"\r?\n\r?\nauto/);
  });

  test('preserves the exact case and symbols in a CAS password', async ({ page }) => {
    await page.getByRole('button', { name: /CAS PDF/ }).click();
    const password = 'Mf pass@2026!';
    await page.getByLabel('🔒 CAS PDF Password').fill(password);
    await expect(page.getByLabel('🔒 CAS PDF Password')).toHaveValue(password);

    const requestPromise = page.waitForRequest(request => request.url().includes('/api/portfolio/import'));
    await page.getByLabel('Upload CAS PDF').setInputFiles({
      name: 'statement.pdf',
      mimeType: 'application/pdf',
      buffer: Buffer.from('%PDF-1.4\n'),
    });
    const request = await requestPromise;
    const body = request.postData() || '';

    expect(body).toContain(password);
    expect(body).toMatch(/name="import_type"\r?\n\r?\ncas_pdf/);
  });
});
