/**
 * Tests for the generate-seo-pages.mjs post-build script.
 * Validates that per-route HTML files are generated correctly with unique meta tags.
 */
import { describe, it, expect, beforeAll } from 'vitest'
import { readFileSync, existsSync } from 'fs'
import { join, dirname } from 'path'
import { fileURLToPath } from 'url'

const __dirname = dirname(fileURLToPath(import.meta.url))
const DIST = join(__dirname, '..', '..', 'dist')
const BASE_URL = 'https://mutualfundassessor.web.app'

const ROUTES = [
  '/portfolio',
  '/explorer',
  '/analysis',
  '/suggestions',
  '/top-funds',
  '/glossary',
  '/profile',
]

// Expected unique content per route
const EXPECTED_TITLES = {
  '/portfolio': 'Portfolio Tracker',
  '/explorer': 'Fund Explorer',
  '/analysis': 'Portfolio Analysis',
  '/suggestions': 'AI Portfolio Expert',
  '/top-funds': 'Top Funds',
  '/glossary': 'Mutual Fund Glossary',
  '/profile': 'Your Profile',
}

describe('Generated SEO Pages', () => {
  let baseHtml = ''
  const routeHtmls = {}

  beforeAll(() => {
    // Read base index.html
    const basePath = join(DIST, 'index.html')
    if (existsSync(basePath)) {
      baseHtml = readFileSync(basePath, 'utf-8')
    }

    // Read all route-specific HTML files
    for (const route of ROUTES) {
      const routePath = join(DIST, route.slice(1), 'index.html')
      if (existsSync(routePath)) {
        routeHtmls[route] = readFileSync(routePath, 'utf-8')
      }
    }
  })

  // Skip if dist doesn't exist (pre-build)
  const itIfBuilt = existsSync(join(DIST, 'index.html')) ? it : it.skip

  describe('File existence', () => {
    itIfBuilt('base index.html exists', () => {
      expect(baseHtml.length).toBeGreaterThan(0)
    })

    ROUTES.forEach(route => {
      itIfBuilt(`${route}/index.html exists`, () => {
        expect(routeHtmls[route]).toBeDefined()
        expect(routeHtmls[route].length).toBeGreaterThan(0)
      })
    })
  })

  describe('Unique titles', () => {
    ROUTES.forEach(route => {
      itIfBuilt(`${route} has unique title containing "${EXPECTED_TITLES[route]}"`, () => {
        const html = routeHtmls[route]
        const titleMatch = html.match(/<title>([^<]*)<\/title>/)
        expect(titleMatch).not.toBeNull()
        expect(titleMatch[1]).toContain(EXPECTED_TITLES[route])
      })
    })

    itIfBuilt('no two routes share the same title', () => {
      const titles = ROUTES.map(route => {
        const match = routeHtmls[route].match(/<title>([^<]*)<\/title>/)
        return match ? match[1] : ''
      })
      const unique = new Set(titles)
      expect(unique.size).toBe(ROUTES.length)
    })

    itIfBuilt('route titles differ from base index.html title', () => {
      const baseTitleMatch = baseHtml.match(/<title>([^<]*)<\/title>/)
      const baseTitle = baseTitleMatch ? baseTitleMatch[1] : ''

      ROUTES.forEach(route => {
        const routeTitleMatch = routeHtmls[route].match(/<title>([^<]*)<\/title>/)
        const routeTitle = routeTitleMatch ? routeTitleMatch[1] : ''
        expect(routeTitle).not.toBe(baseTitle)
      })
    })
  })

  describe('Canonical URLs', () => {
    ROUTES.forEach(route => {
      itIfBuilt(`${route} has canonical URL pointing to ${route}`, () => {
        const html = routeHtmls[route]
        const canonicalMatch = html.match(/<link rel="canonical" href="([^"]*)"/)
        expect(canonicalMatch).not.toBeNull()
        expect(canonicalMatch[1]).toBe(`${BASE_URL}${route}`)
      })
    })

    itIfBuilt('base index.html has canonical URL pointing to root', () => {
      const match = baseHtml.match(/<link rel="canonical" href="([^"]*)"/)
      expect(match).not.toBeNull()
      expect(match[1]).toBe(`${BASE_URL}/`)
    })
  })

  describe('Open Graph tags', () => {
    ROUTES.forEach(route => {
      itIfBuilt(`${route} has og:url pointing to correct route`, () => {
        const html = routeHtmls[route]
        const ogUrlMatch = html.match(/<meta property="og:url" content="([^"]*)"/)
        expect(ogUrlMatch).not.toBeNull()
        expect(ogUrlMatch[1]).toBe(`${BASE_URL}${route}`)
      })

      itIfBuilt(`${route} has og:title different from base`, () => {
        const html = routeHtmls[route]
        const routeOgTitle = html.match(/<meta property="og:title" content="([^"]*)"/)
        const baseOgTitle = baseHtml.match(/<meta property="og:title" content="([^"]*)"/)

        expect(routeOgTitle).not.toBeNull()
        expect(baseOgTitle).not.toBeNull()
        expect(routeOgTitle[1]).not.toBe(baseOgTitle[1])
      })

      itIfBuilt(`${route} has og:description`, () => {
        const html = routeHtmls[route]
        const match = html.match(/<meta property="og:description" content="([^"]*)"/)
        expect(match).not.toBeNull()
        expect(match[1].length).toBeGreaterThan(20)
      })
    })
  })

  describe('Twitter Card tags', () => {
    ROUTES.forEach(route => {
      itIfBuilt(`${route} has twitter:title`, () => {
        const html = routeHtmls[route]
        const match = html.match(/<meta name="twitter:title" content="([^"]*)"/)
        expect(match).not.toBeNull()
        expect(match[1].length).toBeGreaterThan(5)
      })

      itIfBuilt(`${route} has twitter:description`, () => {
        const html = routeHtmls[route]
        const match = html.match(/<meta name="twitter:description" content="([^"]*)"/)
        expect(match).not.toBeNull()
        expect(match[1].length).toBeGreaterThan(20)
      })
    })
  })

  describe('Meta descriptions', () => {
    ROUTES.forEach(route => {
      itIfBuilt(`${route} has unique meta description`, () => {
        const html = routeHtmls[route]
        const match = html.match(/<meta name="description" content="([^"]*)"/)
        expect(match).not.toBeNull()
        expect(match[1].length).toBeGreaterThan(50)
        expect(match[1].length).toBeLessThan(300) // Google truncates at ~155 chars
      })
    })

    itIfBuilt('no two routes share the same meta description', () => {
      const descriptions = ROUTES.map(route => {
        const match = routeHtmls[route].match(/<meta name="description" content="([^"]*)"/)
        return match ? match[1] : ''
      })
      const unique = new Set(descriptions)
      expect(unique.size).toBe(ROUTES.length)
    })
  })

  describe('Noscript fallback', () => {
    ROUTES.forEach(route => {
      itIfBuilt(`${route} has noscript content`, () => {
        const html = routeHtmls[route]
        expect(html).toContain('<noscript>')
        expect(html).toContain('enable JavaScript')
      })

      itIfBuilt(`${route} noscript has back link to home`, () => {
        const html = routeHtmls[route]
        const noscriptMatch = html.match(/<noscript>([\s\S]*?)<\/noscript>/)
        expect(noscriptMatch).not.toBeNull()
        expect(noscriptMatch[1]).toContain(BASE_URL)
        expect(noscriptMatch[1]).toContain('← Back to Mutual Fund Assessor')
      })
    })
  })

  describe('HTML structure preservation', () => {
    ROUTES.forEach(route => {
      itIfBuilt(`${route} retains <!doctype html>`, () => {
        expect(routeHtmls[route]).toMatch(/^<!doctype html>/i)
      })

      itIfBuilt(`${route} retains <div id="root">`, () => {
        expect(routeHtmls[route]).toContain('<div id="root"></div>')
      })

      itIfBuilt(`${route} retains main.jsx script`, () => {
        expect(routeHtmls[route]).toContain('type="module"')
      })

      itIfBuilt(`${route} retains consent-gated analytics`, () => {
        // DPDP: Google Analytics now loads only after the visitor consents, so
        // the raw measurement ID is no longer hardcoded in the static HTML.
        // Consent Mode v2 must still be initialised (dataLayer + denied default).
        expect(routeHtmls[route]).toContain('dataLayer')
        expect(routeHtmls[route]).toContain('analytics_storage')
      })

      itIfBuilt(`${route} retains JSON-LD structured data`, () => {
        expect(routeHtmls[route]).toContain('application/ld+json')
      })

      itIfBuilt(`${route} retains robots meta`, () => {
        expect(routeHtmls[route]).toContain('name="robots"')
      })
    })
  })

  describe('Base index.html enhancements', () => {
    itIfBuilt('has hreflang tags', () => {
      expect(baseHtml).toContain('hreflang="en-IN"')
      expect(baseHtml).toContain('hreflang="en"')
      expect(baseHtml).toContain('hreflang="x-default"')
    })

    itIfBuilt('has rich result meta directives', () => {
      expect(baseHtml).toContain('max-image-preview:large')
      expect(baseHtml).toContain('max-snippet:-1')
    })

    itIfBuilt('has FinancialService JSON-LD', () => {
      expect(baseHtml).toContain('"@type": "FinancialService"')
    })

    itIfBuilt('has HowTo JSON-LD', () => {
      expect(baseHtml).toContain('"@type": "HowTo"')
      expect(baseHtml).toContain('HowToStep')
    })

    itIfBuilt('has FAQPage JSON-LD with multiple questions', () => {
      expect(baseHtml).toContain('"@type": "FAQPage"')
      const questionCount = (baseHtml.match(/"@type": "Question"/g) || []).length
      expect(questionCount).toBeGreaterThanOrEqual(7)
    })

    itIfBuilt('has WebApplication JSON-LD with enhanced fields', () => {
      expect(baseHtml).toContain('"@type": "WebApplication"')
      expect(baseHtml).toContain('"softwareVersion"')
      expect(baseHtml).toContain('"inLanguage"')
    })

    itIfBuilt('has preconnect hints', () => {
      expect(baseHtml).toContain('rel="preconnect"')
      expect(baseHtml).toContain('rel="dns-prefetch"')
    })

    itIfBuilt('has lang="en-IN" on html tag', () => {
      expect(baseHtml).toContain('lang="en-IN"')
    })

    itIfBuilt('has og:image:alt meta tag', () => {
      expect(baseHtml).toContain('og:image:alt')
    })

    itIfBuilt('has twitter:image:alt meta tag', () => {
      expect(baseHtml).toContain('twitter:image:alt')
    })

    itIfBuilt('has apple-mobile-web-app-capable meta tag', () => {
      expect(baseHtml).toContain('apple-mobile-web-app-capable')
    })

    itIfBuilt('has format-detection meta tag', () => {
      expect(baseHtml).toContain('format-detection')
    })

    itIfBuilt('has Organization JSON-LD schema', () => {
      expect(baseHtml).toContain('"@type": "Organization"')
    })

    itIfBuilt('has SearchAction for sitelinks', () => {
      expect(baseHtml).toContain('"@type": "SearchAction"')
      expect(baseHtml).toContain('search_term_string')
    })

    itIfBuilt('has datePublished and dateModified in WebApplication', () => {
      expect(baseHtml).toContain('"datePublished"')
      expect(baseHtml).toContain('"dateModified"')
    })

    itIfBuilt('BreadcrumbList has all 8 routes', () => {
      // The main BreadcrumbList should have 8 items
      const breadcrumbMatch = baseHtml.match(/"@type": "BreadcrumbList"[\s\S]*?"itemListElement"[\s\S]*?\]/);
      expect(breadcrumbMatch).not.toBeNull()
      expect(baseHtml).toContain('"position": 8')
    })
  })

  describe('Per-route hreflang tags', () => {
    ROUTES.forEach(route => {
      itIfBuilt(`${route} has hreflang pointing to own URL`, () => {
        expect(routeHtmls[route]).toContain(`hreflang="en-IN" href="${BASE_URL}${route}"`)
        expect(routeHtmls[route]).toContain(`hreflang="en" href="${BASE_URL}${route}"`)
        expect(routeHtmls[route]).toContain(`hreflang="x-default" href="${BASE_URL}${route}"`)
      })
    })
  })

  describe('Per-route BreadcrumbList JSON-LD', () => {
    ROUTES.forEach(route => {
      itIfBuilt(`${route} has a per-route BreadcrumbList`, () => {
        // Should have TWO BreadcrumbList schemas: global + per-route
        const matches = routeHtmls[route].match(/"@type": "BreadcrumbList"/g)
        expect(matches.length).toBeGreaterThanOrEqual(2)
      })

      itIfBuilt(`${route} per-route breadcrumb includes Home`, () => {
        expect(routeHtmls[route]).toContain('"name": "Home"')
      })
    })
  })

  describe('Auto-generated sitemap.xml', () => {
    let sitemapContent = ''

    beforeAll(() => {
      const sitemapPath = join(DIST, 'sitemap.xml')
      if (existsSync(sitemapPath)) {
        sitemapContent = readFileSync(sitemapPath, 'utf-8')
      }
    })

    itIfBuilt('sitemap.xml exists in dist', () => {
      expect(existsSync(join(DIST, 'sitemap.xml'))).toBe(true)
    })

    itIfBuilt('sitemap has xhtml namespace for hreflang', () => {
      expect(sitemapContent).toContain('xmlns:xhtml="http://www.w3.org/1999/xhtml"')
    })

    itIfBuilt('sitemap has all 8 routes', () => {
      expect(sitemapContent).toContain(`${BASE_URL}/</loc>`)
      ROUTES.forEach(route => {
        expect(sitemapContent).toContain(`${BASE_URL}${route}</loc>`)
      })
    })

    itIfBuilt('sitemap has hreflang alternates per URL', () => {
      expect(sitemapContent).toContain('xhtml:link rel="alternate" hreflang="en-IN"')
      expect(sitemapContent).toContain('xhtml:link rel="alternate" hreflang="x-default"')
    })

    itIfBuilt('sitemap has current lastmod date', () => {
      // Should have a lastmod date in YYYY-MM-DD format
      expect(sitemapContent).toMatch(/<lastmod>\d{4}-\d{2}-\d{2}<\/lastmod>/)
    })

    itIfBuilt('sitemap has proper changefreq values', () => {
      expect(sitemapContent).toContain('<changefreq>daily</changefreq>')
      expect(sitemapContent).toContain('<changefreq>weekly</changefreq>')
      expect(sitemapContent).toContain('<changefreq>monthly</changefreq>')
    })

    itIfBuilt('sitemap has priority values', () => {
      expect(sitemapContent).toContain('<priority>1.0</priority>')
      expect(sitemapContent).toContain('<priority>0.9</priority>')
      expect(sitemapContent).toContain('<priority>0.5</priority>')
    })
  })
})
