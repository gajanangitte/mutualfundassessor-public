import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('../lib/api', () => ({
  default: {
    get: vi.fn(),
    post: vi.fn(),
    put: vi.fn(),
    delete: vi.fn(),
  },
}))

vi.mock('react-helmet-async', () => ({
  Helmet: () => null,
  HelmetProvider: ({ children }) => children,
}))

vi.mock('../lib/ToastContext', () => ({
  useToast: () => ({ toast: vi.fn(), success: vi.fn(), error: vi.fn(), warn: vi.fn() }),
}))

vi.mock('../lib/analytics', () => ({
  trackPortfolioAction: vi.fn(),
  trackFunnelStep: vi.fn(),
  bumpSessionEngagement: vi.fn(),
  trackPageView: vi.fn(),
  startPageTimer: vi.fn(),
  endPageTimer: vi.fn(),
  initScrollTracking: vi.fn(),
  flushScrollDepth: vi.fn(),
}))

vi.mock('recharts', () => ({
  PieChart: ({ children }) => <div data-testid="pie-chart">{children}</div>,
  Pie: () => null,
  Cell: () => null,
  Tooltip: () => null,
  Legend: () => null,
  ResponsiveContainer: ({ children }) => <div>{children}</div>,
}))

import api from '../lib/api'
import Portfolio from '../pages/Portfolio'

function renderPortfolio() {
  return render(
    <MemoryRouter>
      <Portfolio />
    </MemoryRouter>
  )
}

describe('Portfolio', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('shows loading state initially', () => {
    api.get.mockReturnValue(new Promise(() => {}))
    renderPortfolio()
    expect(screen.getByText('Loading portfolio…')).toBeInTheDocument()
  })

  it('renders empty state when no holdings', async () => {
    api.get.mockResolvedValue({ data: [] })
    renderPortfolio()
    await waitFor(() => {
      expect(screen.getByText('No holdings yet')).toBeInTheDocument()
    })
    expect(screen.getByText('+ Add Manually')).toBeInTheDocument()
    expect(screen.getByText(/Use Groww's Mutual Funds - Holdings statement/)).toBeInTheDocument()
  })

  it('shows "Add Fund" button in header', async () => {
    api.get.mockResolvedValue({ data: [] })
    renderPortfolio()
    await waitFor(() => {
      expect(screen.getByText('+ Add Fund')).toBeInTheDocument()
    })
  })

  it('opens add form modal when "Add Fund" is clicked', async () => {
    const user = userEvent.setup()
    api.get.mockResolvedValue({ data: [] })
    renderPortfolio()
    await waitFor(() => {
      expect(screen.getByText('+ Add Fund')).toBeInTheDocument()
    })
    await user.click(screen.getByText('+ Add Fund'))
    expect(screen.getByText('Add New Fund')).toBeInTheDocument()
  })

  it('shows fund search autocomplete in modal', async () => {
    const user = userEvent.setup()
    api.get.mockImplementation((url) => {
      if (url === '/portfolio/holdings') return Promise.resolve({ data: [] })
      if (url === '/funds/search-live') {
        return Promise.resolve({
          data: [
            { scheme_code: '119551', scheme_name: 'Axis Bluechip Fund', category: 'Equity', source: 'live' },
          ],
        })
      }
      return Promise.resolve({ data: [] })
    })
    renderPortfolio()
    await waitFor(() => {
      expect(screen.getByText('+ Add Fund')).toBeInTheDocument()
    })
    await user.click(screen.getByText('+ Add Fund'))

    const searchInput = screen.getByPlaceholderText(/Axis Bluechip, HDFC Mid-Cap/)
    await user.type(searchInput, 'Axis')

    await waitFor(() => {
      expect(screen.getByText('Axis Bluechip Fund')).toBeInTheDocument()
    })
  })

  it('shows holdings table when data exists', async () => {
    api.get.mockResolvedValue({
      data: [
        {
          id: 1,
          scheme_code: '119551',
          scheme_name: 'Axis Bluechip Fund',
          units: 100.5,
          invested_amount: 50000,
          current_nav: 55.0,
          is_sip: false,
          purchase_date: '2024-01-15',
        },
      ],
    })
    renderPortfolio()
    await waitFor(() => {
      expect(screen.getAllByText('Axis Bluechip Fund').length).toBeGreaterThanOrEqual(1)
    })
    expect(screen.getByText('Fund')).toBeInTheDocument()
    expect(screen.getByText('Lump')).toBeInTheDocument()
  })

  it('shows portfolio summary cards when holdings exist', async () => {
    api.get.mockResolvedValue({
      data: [
        {
          id: 1,
          scheme_code: '119551',
          scheme_name: 'Test Fund',
          units: 100,
          invested_amount: 50000,
          current_nav: 60,
          is_sip: true,
        },
      ],
    })
    renderPortfolio()
    await waitFor(() => {
      expect(screen.getByText('Total Invested')).toBeInTheDocument()
    })
    expect(screen.getByText('Current Value')).toBeInTheDocument()
    expect(screen.getByText('Number of Funds')).toBeInTheDocument()
  })

  it('formats API timestamps without showing an invalid purchase date', async () => {
    api.get.mockResolvedValue({
      data: [
        {
          id: 1,
          scheme_code: '122639',
          scheme_name: 'Parag Parikh Flexi Cap Fund',
          units: 600,
          invested_amount: 50000,
          current_nav: 90.9438,
          is_sip: true,
          purchase_date: '2026-07-12T16:37:09.613425',
        },
      ],
    })
    renderPortfolio()

    await waitFor(() => {
      expect(screen.getByText('12 Jul 2026')).toBeInTheDocument()
    })
    expect(screen.queryByText('Invalid Date')).not.toBeInTheDocument()
  })

  it('accepts MFCentral Excel files and lets the backend detect the workbook type', async () => {
    const user = userEvent.setup()
    api.get.mockResolvedValue({ data: [] })
    api.post.mockResolvedValue({ data: { holdings: [], total_found: 0 } })
    renderPortfolio()

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Import portfolio from file' })).toBeInTheDocument()
    })
    await user.click(screen.getByRole('button', { name: 'Import portfolio from file' }))

    const fileInput = screen.getByLabelText('Upload portfolio CSV or Excel file')
    expect(fileInput.accept).toContain('.xls')
    expect(fileInput.accept).toContain('.xlsx')
    expect(screen.getByText(/Profile → Reports → Mutual Funds - Holdings statement → Download XLSX/)).toBeInTheDocument()
    expect(screen.getByText(/Console → Portfolio → Holdings → XLSX beside Download/)).toBeInTheDocument()
    expect(screen.getByText(/Sign in → Statements \/ CAS → Detailed CAS → Download XLSX/)).toBeInTheDocument()
    expect(screen.getByText(/Order history, transaction history alone, and balance\/cash statements may omit units/)).toBeInTheDocument()

    const file = new File(
      [new Uint8Array([0x50, 0x4b, 0x03, 0x04])],
      'mfcentral-portfolio.xlsx',
      { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' },
    )
    await user.upload(fileInput, file)

    await waitFor(() => {
      expect(api.post).toHaveBeenCalledWith(
        '/portfolio/import',
        expect.any(FormData),
        expect.objectContaining({ timeout: 120000 }),
      )
    })
    const formData = api.post.mock.calls[0][1]
    expect(formData.get('file').name).toBe('mfcentral-portfolio.xlsx')
    expect(formData.get('import_type')).toBe('auto')
  })

  it('shows XLSX upload percentage and workbook processing status', async () => {
    const user = userEvent.setup()
    let resolveImport
    api.get.mockResolvedValue({ data: [] })
    api.post.mockImplementation(() => new Promise((resolve) => {
      resolveImport = resolve
    }))
    renderPortfolio()

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Import portfolio from file' })).toBeInTheDocument()
    })
    await user.click(screen.getByRole('button', { name: 'Import portfolio from file' }))
    await user.upload(
      screen.getByLabelText('Upload portfolio CSV or Excel file'),
      new File(['workbook'], 'mfcentral-detailed.xlsx', {
        type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      }),
    )

    expect(await screen.findByText('Uploading mfcentral-detailed.xlsx — 0%')).toBeInTheDocument()
    const requestConfig = api.post.mock.calls[0][2]
    act(() => requestConfig.onUploadProgress({ loaded: 50, total: 100 }))
    expect(screen.getByText('Uploading mfcentral-detailed.xlsx — 50%')).toBeInTheDocument()
    expect(screen.getByRole('progressbar', { name: 'File upload progress' })).toHaveAttribute('aria-valuenow', '50')

    act(() => requestConfig.onUploadProgress({ loaded: 100, total: 100 }))
    expect(screen.getByText('Upload complete — processing workbook…')).toBeInTheDocument()
    expect(screen.getByText(/Reading every workbook sheet, reconciling holdings and transactions/)).toBeInTheDocument()

    await act(async () => {
      resolveImport({ data: { holdings: [], total_found: 0, matched: 0, unmatched: 0, import_type: 'excel' } })
    })
    expect(await screen.findByText('Found 0 funds')).toBeInTheDocument()
  })

  it('shows CAS PDF processing status after upload completes', async () => {
    const user = userEvent.setup()
    let resolveImport
    api.get.mockResolvedValue({ data: [] })
    api.post.mockImplementation(() => new Promise((resolve) => {
      resolveImport = resolve
    }))
    renderPortfolio()

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Import portfolio from file' })).toBeInTheDocument()
    })
    await user.click(screen.getByRole('button', { name: 'Import portfolio from file' }))
    await user.click(screen.getByRole('button', { name: /CAS PDF/ }))
    await user.upload(
      screen.getByLabelText('Upload CAS PDF'),
      new File(['pdf'], 'detailed-cas.pdf', { type: 'application/pdf' }),
    )

    const requestConfig = api.post.mock.calls[0][2]
    act(() => requestConfig.onUploadProgress({ loaded: 100, total: 100 }))
    expect(screen.getByText('Upload complete — processing CAS PDF…')).toBeInTheDocument()
    expect(screen.getByText(/Reading holdings and transactions, then matching schemes with official AMFI identifiers/)).toBeInTheDocument()

    await act(async () => {
      resolveImport({ data: { holdings: [], total_found: 0, matched: 0, unmatched: 0, import_type: 'cas_pdf' } })
    })
  })

  it('explains fuzzy AMFI matches and shows the original statement name', async () => {
    const user = userEvent.setup()
    api.get.mockResolvedValue({ data: [] })
    api.post.mockResolvedValue({
      data: {
        total_found: 1,
        matched: 1,
        unmatched: 0,
        import_type: 'excel',
        holdings: [{
          scheme_name: 'Current AMFI Scheme Name - Direct Plan - Growth',
          source_scheme_name: 'Provider Scheme Name - Direct Growth',
          scheme_code: '123456',
          units: 100,
          invested_amount: 10000,
          match_type: 'fuzzy',
          match_score: 0.82,
          match_warning: 'The statement name and ISIN point to different AMFI schemes.',
          match_conflict: true,
        }],
      },
    })
    renderPortfolio()

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Import portfolio from file' })).toBeInTheDocument()
    })
    await user.click(screen.getByRole('button', { name: 'Import portfolio from file' }))
    await user.upload(
      screen.getByLabelText('Upload portfolio CSV or Excel file'),
      new File(['scheme,units'], 'provider.csv', { type: 'text/csv' }),
    )

    expect(await screen.findByText('Why some scheme matches need review')).toBeInTheDocument()
    expect(screen.getByText(/Fuzzy matching affects only the scheme name-to-code mapping/)).toBeInTheDocument()
    expect(screen.getByText('Closest AMFI name match (82% name similarity) — not selected automatically')).toBeInTheDocument()
    expect(screen.getByText('Statement name: Provider Scheme Name - Direct Growth')).toBeInTheDocument()
    expect(screen.getByText('The statement name and ISIN point to different AMFI schemes.')).toBeInTheDocument()
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument()
    expect(screen.getByText(/Cannot save this row until the scheme is verified/)).toBeInTheDocument()
    expect(screen.getByText('0 selected')).toBeInTheDocument()
  })

  it('discloses reconstructed cost basis for transaction-ledger imports', async () => {
    const user = userEvent.setup()
    api.get.mockResolvedValue({ data: [] })
    api.post.mockResolvedValue({
      data: {
        total_found: 1,
        matched: 1,
        unmatched: 0,
        import_type: 'excel',
        holdings: [{
          scheme_name: 'Parag Parikh Flexi Cap Fund',
          scheme_code: '122639',
          units: 100,
          invested_amount: 10000,
          transaction_count: 2,
          cost_basis_method: 'weighted_average_from_transactions',
        }],
      },
    })
    renderPortfolio()

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Import portfolio from file' })).toBeInTheDocument()
    })
    await user.click(screen.getByRole('button', { name: 'Import portfolio from file' }))
    await user.upload(
      screen.getByLabelText('Upload portfolio CSV or Excel file'),
      new File(['scheme,units'], 'coin-tradebook.csv', { type: 'text/csv' }),
    )

    expect(await screen.findByText('Transaction history detected')).toBeInTheDocument()
    expect(screen.getByText(/remaining weighted-average cost reconstructed/)).toBeInTheDocument()
    expect(screen.getByRole('checkbox')).not.toBeChecked()
  })

  it('does not auto-select PDF holdings without a reliable cost basis', async () => {
    const user = userEvent.setup()
    api.get.mockResolvedValue({ data: [] })
    api.post.mockResolvedValue({
      data: {
        total_found: 1,
        matched: 1,
        unmatched: 0,
        import_type: 'cas_pdf',
        holdings: [{
          scheme_name: 'Test Flexi Cap Fund',
          scheme_code: '123456',
          units: 100,
          current_value: 12000,
          cost_basis_unavailable: true,
          transaction_count: 2,
          transaction_history_complete: false,
        }],
      },
    })
    renderPortfolio()

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Import portfolio from file' })).toBeInTheDocument()
    })
    await user.click(screen.getByRole('button', { name: 'Import portfolio from file' }))
    await user.click(screen.getByRole('button', { name: /CAS PDF/ }))
    await user.upload(
      screen.getByLabelText('Upload CAS PDF'),
      new File([new Uint8Array([0x25, 0x50, 0x44, 0x46])], 'statement.pdf', {
        type: 'application/pdf',
      }),
    )

    expect(await screen.findByText('Invested amount unavailable in this PDF')).toBeInTheDocument()
    expect(screen.getByText(/Cannot save safely without invested amount/)).toBeInTheDocument()
    expect(screen.getByText('2 txns (partial)')).toBeInTheDocument()
    expect(screen.getByText('0 selected')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Import 0 Funds' })).toBeDisabled()
  })

  it('preserves mixed-case CAS passwords with spaces and symbols', async () => {
    const user = userEvent.setup()
    api.get.mockResolvedValue({ data: [] })
    api.post.mockResolvedValue({ data: { holdings: [], total_found: 0 } })
    renderPortfolio()

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Import portfolio from file' })).toBeInTheDocument()
    })
    await user.click(screen.getByRole('button', { name: 'Import portfolio from file' }))
    await user.click(screen.getByRole('button', { name: /CAS PDF/ }))

    const password = 'Mf pass@2026!'
    const passwordInput = screen.getByLabelText('🔒 CAS PDF Password')
    fireEvent.change(passwordInput, { target: { value: password } })
    expect(passwordInput).toHaveValue(password)

    const file = new File([new Uint8Array([0x25, 0x50, 0x44, 0x46])], 'statement.pdf', {
      type: 'application/pdf',
    })
    fireEvent.change(screen.getByLabelText('Upload CAS PDF'), { target: { files: [file] } })

    await waitFor(() => {
      expect(api.post).toHaveBeenCalled()
    })
    const formData = api.post.mock.calls[0][1]
    expect(formData.get('password')).toBe(password)
    expect(formData.get('import_type')).toBe('cas_pdf')
  })

  it('shows provider-specific Detailed CAS instructions without unsafe completeness claims', async () => {
    const user = userEvent.setup()
    api.get.mockResolvedValue({ data: [] })
    renderPortfolio()

    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Import portfolio from file' })).toBeInTheDocument()
    })
    await user.click(screen.getByRole('button', { name: 'Import portfolio from file' }))
    await user.click(screen.getByRole('button', { name: /CAS PDF/ }))
    await user.click(screen.getByText('📥 How to get the correct Detailed CAS PDF'))

    expect(screen.getByText((_, element) => (
      element?.tagName === 'LI'
      && element.textContent.includes('CAMS / KFintech:')
      && element.textContent.includes('create any password the portal accepts')
    ))).toBeInTheDocument()
    expect(screen.getByText((_, element) => (
      element?.tagName === 'LI'
      && element.textContent.includes('MFCentral:')
      && element.textContent.includes('If XLSX is offered, upload it under CSV / Excel')
    ))).toBeInTheDocument()
    expect(screen.getByText((_, element) => (
      element?.tagName === 'LI'
      && element.textContent.includes('NSDL / CDSL:')
      && element.textContent.includes('do not provide a parser-verifiable transaction ledger')
    ))).toBeInTheDocument()
    expect(screen.getByText(/NSDL\/CDSL and some other PDFs may omit reliable cost basis or transactions/)).toBeInTheDocument()
    expect(screen.queryByText(/Verify OTP — PDF is emailed/)).not.toBeInTheDocument()
    expect(screen.queryByText(/full transaction history for accurate XIRR/)).not.toBeInTheDocument()

    expect(screen.getByRole('link', { name: 'KFintech CAS request' })).toHaveAttribute(
      'href',
      'https://mfs.kfintech.com/investor/General/ConsolidatedAccountStatement',
    )
  })

  it('bases total gain only on funds with a live value, not on missing-NAV funds', async () => {
    api.get.mockResolvedValue({
      data: [
        { id: 1, scheme_code: '111', scheme_name: 'Valued Fund', units: 100, invested_amount: 50000, current_nav: 600 },
        { id: 2, scheme_code: '222', scheme_name: 'No NAV Fund', units: 100, invested_amount: 30000 },
      ],
    })
    renderPortfolio()
    await waitFor(() => {
      expect(screen.getByText('Total Gain/Loss')).toBeInTheDocument()
    })
    // Gain uses only the valued fund: 60000 - 50000 = +10000 on 50000 invested = +20.00%.
    // The old bug diluted this over all invested (10000 / 80000 = 12.50%).
    expect(screen.getByText('Across 1 of 2 funds with live NAV')).toBeInTheDocument()
    expect(screen.queryByText('+12.50%')).not.toBeInTheDocument()
    expect(screen.getAllByText('+20.00%').length).toBeGreaterThanOrEqual(1)
  })

  it('shows no gain figure when no holding has a live value', async () => {
    api.get.mockResolvedValue({
      data: [
        { id: 1, scheme_code: '111', scheme_name: 'No NAV A', units: 100, invested_amount: 50000 },
        { id: 2, scheme_code: '222', scheme_name: 'No NAV B', units: 100, invested_amount: 30000 },
      ],
    })
    renderPortfolio()
    await waitFor(() => {
      expect(screen.getByText('Total Gain/Loss')).toBeInTheDocument()
    })
    expect(screen.getByText('Live NAV not available yet')).toBeInTheDocument()
    expect(screen.queryByText('+0.00%')).not.toBeInTheDocument()
  })
})
