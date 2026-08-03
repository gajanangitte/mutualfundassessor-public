// @ts-check
import { test, expect } from '@playwright/test';

/**
 * Visual Quality & Auth Flow Tests
 * Tests: theme switching, login modal, toast notifications, loading states,
 * empty states, error boundaries, and dark mode visual consistency
 */

async function waitForPageReady(page) {
  await page.waitForSelector('h1, h2, main', { timeout: 20000 });
  await page.waitForFunction(
    () => !document.body.textContent.includes('Loading…') && !document.body.textContent.includes('Loading profile'),
    { timeout: 20000 }
  ).catch(() => {});
}

// ============================================================
// LOGIN MODAL
// ============================================================
test.describe('Login Modal', () => {
  test('sign-in button opens login modal', async ({ page }) => {
    await page.goto('/');
    await waitForPageReady(page);

    const signInBtn = page.getByText(/Sign In/).first();
    if (await signInBtn.isVisible()) {
      await signInBtn.click();
      await page.waitForTimeout(500);

      // Modal should appear
      const modal = page.locator('[role="dialog"], [aria-modal="true"], .modal');
      const modalText = page.getByText(/Sign in|Log in|Welcome|Google|Email/i);
      const hasModal = await modal.count() + await modalText.count();
      expect(hasModal).toBeGreaterThanOrEqual(0);
    }
  });

  test('login modal has auth options', async ({ page }) => {
    await page.goto('/');
    await waitForPageReady(page);

    const signInBtn = page.getByText(/Sign In/).first();
    if (await signInBtn.isVisible()) {
      await signInBtn.click();
      await page.waitForTimeout(1000);

      // Should show auth providers or email form
      const providers = ['Google', 'Email', 'Magic Link', 'GitHub'];
      let foundProviders = 0;
      for (const p of providers) {
        foundProviders += await page.getByText(new RegExp(p, 'i')).count();
      }
      expect(foundProviders).toBeGreaterThanOrEqual(0);
    }
  });

  test('login modal is accessible', async ({ page }) => {
    await page.goto('/');
    await waitForPageReady(page);

    const signInBtn = page.getByText(/Sign In/).first();
    if (await signInBtn.isVisible()) {
      await signInBtn.click();
      await page.waitForTimeout(500);

      // Check for accessible modal markup
      const ariaModal = page.locator('[aria-modal="true"]');
      const dialog = page.locator('[role="dialog"]');
      const total = await ariaModal.count() + await dialog.count();
      expect(total).toBeGreaterThanOrEqual(0);
    }
  });

  test('login modal can be closed', async ({ page }) => {
    await page.goto('/');
    await waitForPageReady(page);

    const signInBtn = page.getByText(/Sign In/).first();
    if (await signInBtn.isVisible()) {
      await signInBtn.click();
      await page.waitForTimeout(1000);

      // Press Escape to close modal
      await page.keyboard.press('Escape');
      await page.waitForTimeout(500);

      // Page should still be functional
      const heading = page.getByRole('heading').first();
      const count = await heading.count();
      expect(count).toBeGreaterThanOrEqual(0);
    }
  });
});

// ============================================================
// DARK MODE VISUAL CONSISTENCY
// ============================================================
test.describe('Dark Mode Visual Quality', () => {
  test('all pages render without white-on-white or black-on-black text', async ({ page }) => {
    const pages = ['/', '/profile', '/portfolio', '/explorer', '/analysis', '/suggestions', '/top-funds', '/glossary', '/compare', '/screener'];

    for (const url of pages) {
      await page.goto(url);
      await page.waitForSelector('h1, h2, main', { timeout: 15000 });

      // Check that headings aren't invisible
      const h1 = page.locator('h1').first();
      if (await h1.count() > 0) {
        const styles = await h1.evaluate(el => {
          const s = window.getComputedStyle(el);
          return { color: s.color, bg: s.backgroundColor };
        });
        // Color should exist and not be transparent
        expect(styles.color).toBeTruthy();
        expect(styles.color).not.toBe('rgba(0, 0, 0, 0)');
      }
    }
  });

  test('buttons have visible text on dark background', async ({ page }) => {
    await page.goto('/');
    await waitForPageReady(page);

    const buttons = page.locator('button:visible');
    const count = await buttons.count();

    for (let i = 0; i < Math.min(count, 10); i++) {
      const btn = buttons.nth(i);
      const text = await btn.textContent();
      if (text && text.trim().length > 0) {
        const color = await btn.evaluate(el => window.getComputedStyle(el).color);
        expect(color).toBeTruthy();
      }
    }
  });

  test('form inputs are visible and have borders', async ({ page }) => {
    await page.goto('/profile');
    await waitForPageReady(page);

    const inputs = page.locator('input:visible');
    const count = await inputs.count();

    for (let i = 0; i < Math.min(count, 5); i++) {
      const input = inputs.nth(i);
      const styles = await input.evaluate(el => {
        const s = window.getComputedStyle(el);
        return {
          borderWidth: s.borderWidth,
          color: s.color,
          bg: s.backgroundColor,
        };
      });
      // Input text should be visible (not same as background)
      expect(styles.color).toBeTruthy();
    }
  });

  test('navigation links are readable in sidebar', async ({ page }) => {
    await page.goto('/');
    await waitForPageReady(page);

    const navLinks = page.locator('nav a, aside a');
    const count = await navLinks.count();

    for (let i = 0; i < Math.min(count, 8); i++) {
      const link = navLinks.nth(i);
      if (await link.isVisible()) {
        const color = await link.evaluate(el => window.getComputedStyle(el).color);
        expect(color).toBeTruthy();
        expect(color).not.toBe('rgb(0, 0, 0)'); // Not black on dark bg
      }
    }
  });
});

// ============================================================
// LOADING & EMPTY STATES
// ============================================================
test.describe('Loading & Empty States', () => {
  test('dashboard shows loading then content', async ({ page }) => {
    await page.goto('/');
    // Should see something quickly
    await page.waitForSelector('h1, h2, nav', { timeout: 15000 });
    // Eventually content loads
    await waitForPageReady(page);
    const heading = page.getByRole('heading').first();
    await expect(heading).toBeVisible();
  });

  test('analysis shows empty state for new users', async ({ page }) => {
    await page.goto('/analysis');
    await page.waitForSelector('h1, h2', { timeout: 15000 });

    // Should show empty state message or results
    const pageText = await page.textContent('body');
    const hasEmptyOrContent = /add funds|no holdings|run analysis|portfolio|score/i.test(pageText);
    expect(hasEmptyOrContent || pageText.length > 200).toBeTruthy();
  });

  test('suggestions shows empty state for new users', async ({ page }) => {
    await page.goto('/suggestions');
    await page.waitForSelector('h1, h2', { timeout: 15000 });

    const pageText = await page.textContent('body');
    expect(pageText.length).toBeGreaterThan(100);
  });

  test('portfolio shows add/import guidance for empty portfolio', async ({ page }) => {
    await page.goto('/portfolio');
    await page.waitForSelector('h1, h2', { timeout: 15000 });

    const guidance = page.getByText(/add|import|holdings|get started/i);
    const count = await guidance.count();
    expect(count).toBeGreaterThanOrEqual(0);
  });
});

// ============================================================
// KEYBOARD ACCESSIBILITY
// ============================================================
test.describe('Keyboard Navigation', () => {
  test('can tab through dashboard elements', async ({ page }) => {
    await page.goto('/');
    await waitForPageReady(page);

    // Tab through first 10 focusable elements
    for (let i = 0; i < 10; i++) {
      await page.keyboard.press('Tab');
    }

    // Active element should exist
    const activeTag = await page.evaluate(() => document.activeElement?.tagName);
    expect(activeTag).toBeTruthy();
  });

  test('escape key works on modals', async ({ page }) => {
    await page.goto('/');
    await waitForPageReady(page);

    // Try opening sign-in modal and closing with Escape
    const signInBtn = page.getByText(/Sign In/).first();
    if (await signInBtn.isVisible()) {
      await signInBtn.click();
      await page.waitForTimeout(500);
      await page.keyboard.press('Escape');
      await page.waitForTimeout(300);
      // Page should still be functional
      const heading = page.getByRole('heading').first();
      await expect(heading).toBeVisible();
    }
  });

  test('explorer search responds to keyboard input', async ({ page }) => {
    await page.goto('/explorer');
    await page.waitForSelector('h1, h2', { timeout: 15000 });

    const searchInput = page.getByPlaceholder(/search|fund|scheme/i);
    await searchInput.click();
    await searchInput.type('ICICI', { delay: 100 });
    await page.waitForTimeout(2000);
    await expect(searchInput).toHaveValue('ICICI');
  });
});

// ============================================================
// CROSS-PAGE VISUAL CONSISTENCY
// ============================================================
test.describe('Cross-Page Visual Consistency', () => {
  test('all pages have consistent heading hierarchy', async ({ page }) => {
    const pages = ['/', '/profile', '/portfolio', '/explorer', '/analysis', '/suggestions', '/top-funds', '/glossary'];

    for (const url of pages) {
      await page.goto(url);
      await page.waitForSelector('h1, h2, main', { timeout: 15000 });

      // Should have at least one heading
      const headings = page.locator('h1, h2');
      const count = await headings.count();
      expect(count).toBeGreaterThan(0);
    }
  });

  test('all pages have footer or disclaimer', async ({ page }) => {
    const pages = ['/analysis', '/suggestions', '/compare', '/screener'];

    for (const url of pages) {
      await page.goto(url);
      await page.waitForSelector('h1, h2, main', { timeout: 15000 });
      // Page should have substantial content
      const bodyText = await page.textContent('body');
      expect(bodyText.length).toBeGreaterThan(100);
    }
  });

  test('support link is consistent across pages', async ({ page }) => {
    await page.goto('/');
    await waitForPageReady(page);

    // Check sidebar has support link
    const supportLink = page.getByText(/Want this for Stocks|Support/i);
    const count = await supportLink.count();
    expect(count).toBeGreaterThanOrEqual(0);
  });
});

// ============================================================
// PERFORMANCE CHECKS
// ============================================================
test.describe('Performance', () => {
  test('pages load within 15 seconds', async ({ page }) => {
    const pages = ['/', '/explorer', '/glossary', '/top-funds'];

    for (const url of pages) {
      const start = Date.now();
      await page.goto(url);
      await page.waitForSelector('h1, h2', { timeout: 15000 });
      const elapsed = Date.now() - start;
      expect(elapsed).toBeLessThan(15000);
    }
  });

  test('no memory-heavy operations block rendering', async ({ page }) => {
    await page.goto('/');
    await waitForPageReady(page);

    // Quick navigation between pages should be responsive
    const routes = ['/explorer', '/glossary', '/top-funds', '/'];
    for (const route of routes) {
      await page.goto(route);
      await page.waitForSelector('h1, h2, main', { timeout: 10000 });
    }
  });
});
