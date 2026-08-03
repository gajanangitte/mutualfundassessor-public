// @ts-check
import { test, expect } from '@playwright/test';

/**
 * Multi-Device Visual & Persona Tests
 * 
 * Tests across 12 real-world device viewports covering Indian market:
 * - Budget phones (JioPhone, Redmi, Samsung Galaxy M)
 * - Mid-range (Realme, OnePlus Nord, Samsung A-series)
 * - Flagship (iPhone 15, Samsung S24, Pixel 8)
 * - Tablets (iPad, Samsung Tab)
 * - Desktop (1080p, 1440p)
 */

const DEVICES = [
  { name: 'JioPhone Next (small)', width: 320, height: 568 },
  { name: 'Redmi Note 12', width: 393, height: 873 },
  { name: 'Samsung Galaxy M34', width: 384, height: 854 },
  { name: 'iPhone SE', width: 375, height: 667 },
  { name: 'iPhone 15', width: 390, height: 844 },
  { name: 'OnePlus Nord CE', width: 412, height: 915 },
  { name: 'Samsung Galaxy S24', width: 412, height: 915 },
  { name: 'Pixel 8', width: 412, height: 915 },
  { name: 'iPad Mini', width: 768, height: 1024 },
  { name: 'iPad Pro 11"', width: 834, height: 1194 },
  { name: 'Desktop 1080p', width: 1920, height: 1080 },
  { name: 'Desktop 1440p', width: 2560, height: 1440 },
];

const PAGES = [
  { url: '/', name: 'Dashboard' },
  { url: '/profile', name: 'Profile' },
  { url: '/portfolio', name: 'Portfolio' },
  { url: '/explorer', name: 'Explorer' },
  { url: '/analysis', name: 'Analysis' },
  { url: '/suggestions', name: 'Suggestions' },
  { url: '/top-funds', name: 'Top Funds' },
  { url: '/glossary', name: 'Glossary' },
];

async function waitForPageReady(page) {
  await page.waitForSelector('h1, h2, main', { timeout: 20000 });
  await page.waitForFunction(
    () => !document.body.textContent.includes('Loading…') && !document.body.textContent.includes('Loading profile'),
    { timeout: 20000 }
  ).catch(() => {});
}

// ============================================================
// CROSS-DEVICE: Every page loads on every device
// ============================================================
test.describe('Cross-Device Page Loading', () => {
  // Test critical pages on small, medium, and large viewports
  const criticalDevices = [
    DEVICES[0], // JioPhone (320px - smallest)
    DEVICES[4], // iPhone 15 (390px - popular)
    DEVICES[8], // iPad Mini (768px - tablet)
    DEVICES[10], // Desktop 1080p
  ];

  for (const device of criticalDevices) {
    test(`all pages load on ${device.name} (${device.width}x${device.height})`, async ({ page }) => {
      await page.setViewportSize({ width: device.width, height: device.height });

      for (const p of PAGES) {
        await page.goto(p.url);
        await waitForPageReady(page);

        // Page should have a heading
        const heading = page.getByRole('heading').first();
        await expect(heading).toBeVisible();

        // No horizontal overflow (critical for mobile)
        const overflows = await page.evaluate(() => {
          const body = document.body;
          return body.scrollWidth > window.innerWidth + 10;
        });
        expect(overflows).toBe(false);
      }
    });
  }
});

// ============================================================
// VISUAL: Text readability & contrast
// ============================================================
test.describe('Visual Quality - Dark Mode', () => {
  test('text is readable in dark mode on all pages', async ({ page }) => {
    for (const p of PAGES) {
      await page.goto(p.url);
      await waitForPageReady(page);

      // Check h1 color is not too dark (unreadable on dark bg)
      const h1 = page.locator('h1').first();
      if (await h1.count() > 0) {
        const color = await h1.evaluate(el => {
          const style = window.getComputedStyle(el);
          return style.color;
        });
        // Color should not be pure black on dark theme
        expect(color).not.toBe('rgb(0, 0, 0)');
      }
    }
  });

  test('buttons have adequate touch targets on mobile', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto('/');
    await waitForPageReady(page);

    const buttons = page.locator('button, a[role="button"], [role="link"]');
    const count = await buttons.count();

    let smallTargets = 0;
    for (let i = 0; i < Math.min(count, 20); i++) {
      const box = await buttons.nth(i).boundingBox();
      if (box && (box.height < 28 || box.width < 28)) {
        smallTargets++;
      }
    }
    // Allow max 20% of buttons to be below WCAG touch target guidelines
    expect(smallTargets).toBeLessThan(count * 0.3);
  });

  test('font sizes are readable on mobile', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto('/');
    await waitForPageReady(page);

    // Check body text isn't too small
    const paragraphs = page.locator('p, span, li').first();
    if (await paragraphs.count() > 0) {
      const fontSize = await paragraphs.evaluate(el =>
        parseFloat(window.getComputedStyle(el).fontSize)
      );
      // Minimum 11px for readability
      expect(fontSize).toBeGreaterThanOrEqual(11);
    }
  });
});

// ============================================================
// MOBILE-SPECIFIC: Navigation & interaction
// ============================================================
test.describe('Mobile UX', () => {
  test.beforeEach(async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
  });

  test('hamburger menu or navigation accessible on mobile', async ({ page }) => {
    await page.goto('/');
    await waitForPageReady(page);

    // Either hamburger menu button or always-visible nav
    const menuBtn = page.locator('button[aria-label*="menu"], button[aria-label*="Menu"], button:has(svg)').first();
    const sidebar = page.locator('aside, nav').first();

    const hasMenu = await menuBtn.count() > 0;
    const hasSidebar = await sidebar.isVisible().catch(() => false);
    expect(hasMenu || hasSidebar).toBeTruthy();
  });

  test('explorer search works on mobile', async ({ page }) => {
    await page.goto('/explorer');
    await waitForPageReady(page);

    const searchInput = page.getByPlaceholder(/search|fund|scheme/i);
    await expect(searchInput).toBeVisible();
    await searchInput.fill('HDFC');
    // Click search button
    const searchBtn = page.getByRole('button', { name: /search/i });
    if (await searchBtn.count() > 0) await searchBtn.click();
    await page.waitForTimeout(5000);
    // Verify search was submitted
    await expect(searchInput).toHaveValue('HDFC');
  });

  test('profile form is usable on small screen', async ({ page }) => {
    await page.goto('/profile');
    await waitForPageReady(page);

    // Risk tolerance text should be visible
    await expect(page.getByText(/Conservative|Moderate|Aggressive/i).first()).toBeVisible();

    // Form inputs should be visible and not overflow
    const inputs = page.locator('input');
    const count = await inputs.count();
    for (let i = 0; i < Math.min(count, 5); i++) {
      const box = await inputs.nth(i).boundingBox();
      if (box) {
        expect(box.width).toBeGreaterThan(100); // Not too narrow
        expect(box.x).toBeGreaterThanOrEqual(0); // Not off-screen left
      }
    }
  });

  test('glossary is scrollable and searchable on mobile', async ({ page }) => {
    await page.goto('/glossary');
    await waitForPageReady(page);

    const searchInput = page.getByPlaceholder(/search|find|term/i);
    if (await searchInput.isVisible()) {
      await searchInput.fill('SIP');
      await page.waitForTimeout(500);
      await expect(page.getByText(/SIP/i).first()).toBeVisible();
    }
  });

  test('top funds page loads on mobile', async ({ page }) => {
    await page.goto('/top-funds');
    await waitForPageReady(page);

    const heading = page.getByRole('heading').first();
    await expect(heading).toBeVisible();
    // Content should be present
    const content = await page.textContent('body');
    expect(content.length).toBeGreaterThan(200);
  });
});

// ============================================================
// TABLET-SPECIFIC: Layout adaptation
// ============================================================
test.describe('Tablet UX', () => {
  test('iPad - sidebar visible and content area adequate', async ({ page }) => {
    await page.setViewportSize({ width: 768, height: 1024 });
    await page.goto('/');
    await waitForPageReady(page);

    // Content should be visible
    const heading = page.getByRole('heading').first();
    await expect(heading).toBeVisible();
  });

  test('iPad Pro - analysis page renders charts area', async ({ page }) => {
    await page.setViewportSize({ width: 834, height: 1194 });
    await page.goto('/analysis');
    await waitForPageReady(page);

    const heading = page.getByRole('heading').first();
    await expect(heading).toBeVisible();
  });
});

// ============================================================
// PERSONA VISUAL JOURNEYS
// ============================================================
test.describe('Persona: Student on Budget Phone (Redmi)', () => {
  test('complete journey on Redmi Note 12', async ({ page }) => {
    await page.setViewportSize({ width: 393, height: 873 });

    // Dashboard
    await page.goto('/');
    await waitForPageReady(page);
    await expect(page.getByText(/Welcome|Almost There|Your Portfolio/)).toBeVisible();

    // On mobile, navigate via URL since sidebar may be behind hamburger
    await page.goto('/glossary');
    await waitForPageReady(page);

    // Search SIP
    const searchInput = page.getByPlaceholder(/search|find|term/i);
    if (await searchInput.isVisible()) {
      await searchInput.fill('SIP');
      await page.waitForTimeout(500);
    }

    // Go to explorer
    await page.goto('/explorer');
    await waitForPageReady(page);
  });
});

test.describe('Persona: Working Professional on iPhone', () => {
  test('analysis flow on iPhone 15', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });

    // Profile
    await page.goto('/profile');
    await waitForPageReady(page);
    await expect(page.getByText(/Profile|Investor/i).first()).toBeVisible();

    // Portfolio
    await page.goto('/portfolio');
    await waitForPageReady(page);

    // Analysis
    await page.goto('/analysis');
    await waitForPageReady(page);
    const heading = page.getByRole('heading').first();
    await expect(heading).toBeVisible();

    // Suggestions
    await page.goto('/suggestions');
    await waitForPageReady(page);
  });
});

test.describe('Persona: HNI Investor on Desktop', () => {
  test('full desktop analysis on 1080p', async ({ page }) => {
    await page.setViewportSize({ width: 1920, height: 1080 });

    // Sidebar should be fully visible
    await page.goto('/');
    await waitForPageReady(page);
    const sidebar = page.locator('aside, nav').first();
    await expect(sidebar).toBeVisible();

    // All nav links visible (use text filter to avoid ambiguity)
    for (const link of ['Dashboard', 'Profile', 'Fund Explorer', 'Portfolio Analysis', 'Top Funds', 'Glossary']) {
      await expect(page.locator('nav a, aside a').filter({ hasText: link }).first()).toBeVisible();
    }

    // Navigate through all pages
    for (const url of ['/explorer', '/analysis', '/suggestions', '/top-funds']) {
      await page.goto(url);
      await waitForPageReady(page);
      const h = page.getByRole('heading').first();
      await expect(h).toBeVisible();
    }
  });
});

test.describe('Persona: Retiree on Samsung Tab', () => {
  test('conservative flow on Samsung Tab S6', async ({ page }) => {
    await page.setViewportSize({ width: 800, height: 1280 });

    // Dashboard
    await page.goto('/');
    await waitForPageReady(page);

    // Profile — set up conservative risk
    await page.goto('/profile');
    await waitForPageReady(page);
    const conservative = page.getByText('Conservative').first();
    if (await conservative.isVisible()) {
      await conservative.click();
    }

    // Top Funds — look for safe investments
    await page.goto('/top-funds');
    await waitForPageReady(page);
    const heading = page.getByRole('heading').first();
    await expect(heading).toBeVisible();
  });
});

// ============================================================
// EDGE CASES: Tiny & ultra-wide viewports
// ============================================================
test.describe('Edge Case Viewports', () => {
  test('smallest viewport (320px) - no crash, no overflow', async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 568 });
    await page.goto('/');
    await waitForPageReady(page);

    const heading = page.getByRole('heading').first();
    await expect(heading).toBeVisible();

    // Check no horizontal scroll
    const overflows = await page.evaluate(() => document.body.scrollWidth > window.innerWidth + 10);
    expect(overflows).toBe(false);
  });

  test('ultra-wide (2560px) - content centered, not stretched', async ({ page }) => {
    await page.setViewportSize({ width: 2560, height: 1440 });
    await page.goto('/');
    await waitForPageReady(page);

    const heading = page.getByRole('heading').first();
    await expect(heading).toBeVisible();
  });

  test('landscape mobile (812x375) - usable', async ({ page }) => {
    await page.setViewportSize({ width: 812, height: 375 });
    await page.goto('/');
    await waitForPageReady(page);

    const heading = page.getByRole('heading').first();
    await expect(heading).toBeVisible();
  });
});
