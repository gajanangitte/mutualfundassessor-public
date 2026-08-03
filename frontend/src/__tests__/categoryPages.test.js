/**
 * Validates the programmatic category-page config (src/data/categoryPages.js),
 * the single source of truth consumed by App routes, BestCategoryFunds.jsx,
 * usePageTitle.js, and the prerenderer. Pure data checks, no build needed.
 */
import { describe, it, expect } from 'vitest'
import {
  CATEGORY_PAGES,
  CATEGORY_PAGE_BY_SLUG,
  categoryPagePath,
  findCategoryPage,
} from '../data/categoryPages'

const BODY_PROSE_FIELDS = ['intro', 'whatIs', 'whoFor']

describe('categoryPages config', () => {
  it('exports a non-empty array of categories', () => {
    expect(Array.isArray(CATEGORY_PAGES)).toBe(true)
    expect(CATEGORY_PAGES.length).toBeGreaterThan(0)
  })

  it('has unique slugs', () => {
    const slugs = CATEGORY_PAGES.map(c => c.slug)
    expect(new Set(slugs).size).toBe(slugs.length)
  })

  it('does not collide with the bespoke /best-elss-funds route', () => {
    expect(CATEGORY_PAGES.map(c => c.slug)).not.toContain('elss')
  })

  it('every slug is url-safe (lowercase, hyphenated)', () => {
    CATEGORY_PAGES.forEach(c => {
      expect(c.slug).toMatch(/^[a-z0-9]+(?:-[a-z0-9]+)*$/)
    })
  })

  it('every entry has a non-empty apiKey string', () => {
    CATEGORY_PAGES.forEach(c => {
      expect(typeof c.apiKey).toBe('string')
      expect(c.apiKey.length).toBeGreaterThan(0)
    })
  })

  it('every entry has the required copy fields', () => {
    CATEGORY_PAGES.forEach(c => {
      expect(c.name, `name for ${c.slug}`).toBeTruthy()
      expect(c.risk, `risk for ${c.slug}`).toBeTruthy()
      expect(c.metaTitle, `metaTitle for ${c.slug}`).toBeTruthy()
      expect(c.metaDescription, `metaDescription for ${c.slug}`).toBeTruthy()
      expect(c.keywords, `keywords for ${c.slug}`).toBeTruthy()
      expect(c.intro, `intro for ${c.slug}`).toBeTruthy()
      expect(c.whatIs, `whatIs for ${c.slug}`).toBeTruthy()
      expect(c.whoFor, `whoFor for ${c.slug}`).toBeTruthy()
    })
  })

  it('meta descriptions are a sensible length for SERP', () => {
    CATEGORY_PAGES.forEach(c => {
      expect(c.metaDescription.length, `metaDescription for ${c.slug}`).toBeGreaterThan(50)
      expect(c.metaDescription.length, `metaDescription for ${c.slug}`).toBeLessThan(300)
    })
  })

  it('every entry has at least 3 FAQs with question and answer', () => {
    CATEGORY_PAGES.forEach(c => {
      expect(Array.isArray(c.faqs), `faqs for ${c.slug}`).toBe(true)
      expect(c.faqs.length).toBeGreaterThanOrEqual(3)
      c.faqs.forEach(f => {
        expect(f.q, `faq q for ${c.slug}`).toBeTruthy()
        expect(f.a, `faq a for ${c.slug}`).toBeTruthy()
      })
    })
  })

  it('has unique FAQ questions within each page', () => {
    CATEGORY_PAGES.forEach(c => {
      const qs = c.faqs.map(f => f.q)
      expect(new Set(qs).size, `duplicate FAQ in ${c.slug}`).toBe(qs.length)
    })
  })

  it('every related slug resolves to a real category page', () => {
    CATEGORY_PAGES.forEach(c => {
      expect(Array.isArray(c.related), `related for ${c.slug}`).toBe(true)
      c.related.forEach(rel => {
        expect(findCategoryPage(rel), `${c.slug} -> ${rel}`).not.toBeNull()
      })
    })
  })

  it('does not list itself as a related category', () => {
    CATEGORY_PAGES.forEach(c => {
      expect(c.related, `self-ref in ${c.slug}`).not.toContain(c.slug)
    })
  })
})

describe('categoryPages helpers', () => {
  it('categoryPagePath builds the expected route', () => {
    expect(categoryPagePath('large-cap')).toBe('/best-large-cap-funds')
  })

  it('findCategoryPage returns the matching entry', () => {
    const first = CATEGORY_PAGES[0]
    expect(findCategoryPage(first.slug)).toBe(first)
  })

  it('findCategoryPage returns null for an unknown slug', () => {
    expect(findCategoryPage('does-not-exist')).toBeNull()
  })

  it('CATEGORY_PAGE_BY_SLUG maps every slug to its entry', () => {
    CATEGORY_PAGES.forEach(c => {
      expect(CATEGORY_PAGE_BY_SLUG[c.slug]).toBe(c)
    })
  })
})

describe('categoryPages copy style rules', () => {
  it('has no em/en dash in body prose (allowed only in meta titles)', () => {
    CATEGORY_PAGES.forEach(c => {
      BODY_PROSE_FIELDS.forEach(field => {
        expect(c[field], `${field} for ${c.slug}`).not.toMatch(/[\u2014\u2013]/)
      })
      c.faqs.forEach(f => {
        expect(f.q, `faq q for ${c.slug}`).not.toMatch(/[\u2014\u2013]/)
        expect(f.a, `faq a for ${c.slug}`).not.toMatch(/[\u2014\u2013]/)
      })
    })
  })

  it('has no spaced-hyphen pauses in body prose', () => {
    CATEGORY_PAGES.forEach(c => {
      BODY_PROSE_FIELDS.forEach(field => {
        expect(c[field], `${field} for ${c.slug}`).not.toMatch(/ - /)
      })
      c.faqs.forEach(f => {
        expect(f.a, `faq a for ${c.slug}`).not.toMatch(/ - /)
      })
    })
  })

  it('avoids the "not just / not only" crutch in body prose', () => {
    CATEGORY_PAGES.forEach(c => {
      BODY_PROSE_FIELDS.forEach(field => {
        expect(c[field].toLowerCase(), `${field} for ${c.slug}`).not.toMatch(/not (just|only)\b/)
      })
      c.faqs.forEach(f => {
        expect(f.a.toLowerCase(), `faq a for ${c.slug}`).not.toMatch(/not (just|only)\b/)
      })
    })
  })
})
