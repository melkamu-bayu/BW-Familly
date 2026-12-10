import { expect, test, type Page } from '@playwright/test';
import { API, apiToken, login, uid } from './helpers';

/**
 * Page-by-page responsive audit of every admin route at nine screen sizes.
 * For each page it checks: no page-level horizontal overflow, the page title
 * and its actions inside the viewport and below the sticky header, navigation
 * reachable (sidebar on desktop, drawer on phones/tablets), nothing visible
 * pushed outside the screen unless it sits inside a scrollable container, and
 * touch targets on phones. Screenshots go to test-results/responsive-audit.
 */
export const VIEWPORTS = [
  [320, 568], [360, 800], [375, 812], [390, 844], [412, 915],
  [768, 1024], [1024, 768], [1366, 768], [1920, 1080],
] as const;

export const ROUTES: [string, string][] = [
  ['/', 'Dashboard'], ['/transactions', 'Revenue & Expenses'], ['/accounts', 'Accounts'],
  ['/vehicles', 'Vehicles, Machines & Equipment'], ['/properties', 'Rental Houses'], ['/shop', 'Shop & Inventory'],
  ['/ventures', 'Business Ventures'], ['/reports', 'Reports'], ['/intelligence', 'BW AI Business Intelligence'],
  ['/imports', 'Bulk Import Center'], ['/notifications', 'Notifications'], ['/users', 'Users & Roles'],
  ['/audit', 'Audit Trail'], ['/backup', 'Backup'], ['/profile', 'My Account'],
];

const DRAWER_BREAKPOINT = 860;   // styles.css: sidebar becomes a drawer at or below this width

async function audit(page: Page, width: number) {
  return page.evaluate((w) => {
    const vw = document.documentElement.clientWidth;
    const issues: string[] = [];
    const overflow = document.documentElement.scrollWidth - vw;
    if (overflow > 1) issues.push(`page scrolls sideways by ${overflow}px`);

    const name = (el: Element) => {
      const h = el as HTMLElement;
      const label = (h.getAttribute('aria-label') || h.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 40);
      return `${el.tagName.toLowerCase()}${h.className && typeof h.className === 'string' ? '.' + h.className.trim().split(/\s+/).join('.') : ''}${label ? ` "${label}"` : ''}`;
    };
    const inScroller = (el: Element) => {
      for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
        const s = getComputedStyle(p);
        if (/(auto|scroll|hidden)/.test(s.overflowX) && p.scrollWidth > p.clientWidth + 1) return true;
        if (/(auto|scroll)/.test(s.overflowX)) return true;
      }
      return false;
    };
    const sidebar = document.querySelector('.sidebar');
    const drawerClosed = !!sidebar && sidebar.getBoundingClientRect().right <= 0;
    const main = document.querySelector('main.content');
    if (main) {
      for (const el of Array.from(main.querySelectorAll<HTMLElement>('*'))) {
        const r = el.getBoundingClientRect();
        if (!r.width || !r.height) continue;
        const st = getComputedStyle(el);
        if (st.visibility === 'hidden' || st.display === 'none' || el.closest('.sr-only')) continue;
        if ((r.right > vw + 1 || r.left < -1) && !inScroller(el)) {
          issues.push(`outside the screen: ${name(el)} [${Math.round(r.left)}..${Math.round(r.right)} of ${vw}]`);
          break;
        }
      }
    }
    const header = document.querySelector('.topbar')?.getBoundingClientRect();
    const h1 = document.querySelector('main h1');
    if (!h1) issues.push('no page title');
    else {
      const r = h1.getBoundingClientRect();
      if (r.left < 0 || r.right > vw + 1) issues.push(`title clipped horizontally [${Math.round(r.left)}..${Math.round(r.right)}]`);
      if (header && r.top < header.bottom - 1) issues.push('title starts under the header');
      if (sidebar && !drawerClosed && w > 860 && r.left < sidebar.getBoundingClientRect().right - 1) issues.push('title covered by the sidebar');
    }
    for (const b of Array.from(document.querySelectorAll<HTMLElement>('.page-header button, .page-header a.btn'))) {
      const r = b.getBoundingClientRect();
      if (r.right > vw + 1 || r.left < -1) issues.push(`page action outside the screen: ${name(b)}`);
      if (w <= 480 && r.height < 36) issues.push(`small touch target (${Math.round(r.height)}px): ${name(b)}`);
    }
    const menu = document.querySelector<HTMLElement>('.menu-btn');
    if (w <= 860) {
      if (!menu || menu.getBoundingClientRect().width === 0) issues.push('no menu button on a narrow screen');
      else if (menu.getBoundingClientRect().height < 40) issues.push(`menu button too small (${Math.round(menu.getBoundingClientRect().height)}px)`);
      if (!drawerClosed) issues.push('drawer is open/overlapping before it was opened');
    } else if (drawerClosed) issues.push('sidebar hidden on desktop');
    return issues;
  }, width);
}

// Realistic, long data so tables, cards and dialogs are audited with content, not empty states.
test.beforeAll(async ({ request }) => {
  const token = await apiToken(request);
  const H = { Authorization: `Bearer ${token}` };
  const post = async (path: string, data: unknown) => {
    const r = await request.post(`${API}${path}`, { headers: H, data });
    expect(r.status(), `${path}: ${await r.text()}`).toBeLessThan(300);
    return r.json();
  };
  const existing = await (await request.get(`${API}/vehicles`, { headers: H })).json();
  if (existing.some((v: { name: string }) => v.name.startsWith('Audit '))) return;   // seeded already
  const acct = await post('/accounts', { name: 'Commercial Bank of Ethiopia – Bole Branch Operating Account', account_type: 'bank', account_number: '1000123456789', opening_balance: '2500000' });
  const veh = await post('/vehicles', { name: `Audit Sinotruk HOWO 371 Dump Truck ${uid()}`, category: 'VEHICLES', plate_number: 'AA-3-B12345', vehicle_type: 'Dump truck' });
  await post('/vehicles', { name: `Audit Caterpillar 320D2 Hydraulic Excavator ${uid()}`, category: 'MACHINES' });
  await post('/vehicles', { name: `Audit Honda EU70is Inverter Generator ${uid()}`, category: 'EQUIPMENT' });
  await post('/properties', { name: `Audit Bole Atlas G+4 Mixed-Use Building ${uid()}`, address: 'Bole Sub-City, Woreda 03, near Edna Mall, Addis Ababa', monthly_rent: 185000 });
  for (let i = 0; i < 8; i++) {
    await post('/revenue', { business_unit_id: veh.business_unit_id, account_id: acct.id, category: 'trip', amount: String(125000 + i * 3150.75),
      description: 'Gravel delivery Sululta–Legetafo road project, 14 round trips, invoice attached', txn_date: new Date(Date.now() - i * 86400000).toISOString().slice(0, 10), idempotency_key: crypto.randomUUID() });
    await post('/expenses', { business_unit_id: veh.business_unit_id, account_id: acct.id, category: 'fuel', amount: String(38250 + i * 410.5),
      description: 'Diesel refill at Total Bole Medhanialem, 420 litres, driver Abebe', txn_date: new Date(Date.now() - i * 86400000).toISOString().slice(0, 10), idempotency_key: crypto.randomUUID() });
  }
  const types = await (await request.get(`${API}/ventures/types`, { headers: H })).json();
  await post('/ventures', { name: `Audit Jimma Zone Specialty Coffee Washing Station and Export ${uid()}`, business_type_id: types[1].id,
    location: 'Goma Woreda, Jimma Zone, Oromia', responsible_person: 'Almaz Tadesse Gebremariam', initial_capital: '12500000', current_valuation: '18750000' });
  await post('/users', { full_name: 'Audit Hirut Wondimagegnehu Tesfaye', email: `audit.hirut.wondimagegnehu.${uid()}@bwfamily-holdings.example.com`, role: 'accountant', password: 'Audit-Strong-Pass-42' });
});

/** Dialog must fit the screen with its title and footer buttons reachable. */
async function auditDialog(page: Page, label: string) {
  const dialog = page.getByRole('dialog').last();
  await expect(dialog).toBeVisible();
  return page.evaluate((l) => {
    const vw = document.documentElement.clientWidth, vh = window.innerHeight;
    const d = Array.from(document.querySelectorAll('[role=dialog]')).pop() as HTMLElement;
    const r = d.getBoundingClientRect();
    const out: string[] = [];
    if (r.left < -1 || r.right > vw + 1 || r.top < -1 || r.bottom > vh + 1) out.push(`${l}: dialog outside the screen`);
    for (const b of Array.from(d.querySelectorAll<HTMLElement>('.modal-footer button, .modal-header button'))) {
      const br = b.getBoundingClientRect();
      if (br.right > vw + 1 || br.left < -1 || br.bottom > vh + 1) out.push(`${l}: dialog button cut off: ${b.innerText || b.getAttribute('aria-label')}`);
    }
    const body = d.querySelector('.modal-body') as HTMLElement | null;
    if (body && body.scrollWidth > body.clientWidth + 1) out.push(`${l}: dialog body scrolls sideways`);
    return out;
  }, label);
}

for (const [w, h] of VIEWPORTS) {
  test(`every admin page fits ${w}×${h}`, async ({ page }) => {
    test.setTimeout(240_000);
    await page.setViewportSize({ width: w, height: h });
    await login(page);
    const problems: string[] = [];
    for (const [path, title] of ROUTES) {
      await page.goto(path);
      await expect(page.getByRole('heading', { level: 1, name: title })).toBeVisible({ timeout: 20_000 });
      await page.waitForLoadState('networkidle');
      await page.waitForTimeout(250);
      for (const issue of await audit(page, w)) problems.push(`${path}: ${issue}`);
      if (w <= 412 || w === 768 || w === 1366) {
        await page.screenshot({ path: `test-results/responsive-audit/${w}x${h}${path === '/' ? '/dashboard' : path}.png`, fullPage: true });
      }
    }
    // dialogs and forms
    const dialogs: [string, string, string][] = [
      ['/transactions', '+ New revenue', 'record revenue'], ['/ventures', '+ Add business', 'add business'],
      ['/users', '+ Add user', 'add user'], ['/accounts', '+ New account', 'new account'], ['/vehicles', '+ Register asset', 'register asset'],
    ];
    for (const [path, button, label] of dialogs) {
      await page.goto(path);
      const b = page.getByRole('button', { name: button, exact: true }).first();
      try { await b.waitFor({ timeout: 15_000 }); } catch { problems.push(`${path}: button "${button}" not found`); continue; }
      await b.click();
      problems.push(...await auditDialog(page, label));
      if (w <= 412) await page.screenshot({ path: `test-results/responsive-audit/${w}x${h}/dialog-${label.replace(/ /g, '-')}.png` });
      await page.keyboard.press('Escape');
      await expect(page.getByRole('dialog')).toHaveCount(0, { timeout: 5_000 }).catch(() => problems.push(`${label}: Escape does not close the dialog`));
    }
    // navigation is reachable: drawer on narrow screens, sidebar on wide ones
    if (w <= DRAWER_BREAKPOINT) {
      await page.getByRole('button', { name: 'Open menu' }).click();
      const nav = page.getByRole('navigation', { name: 'Main navigation' });
      await expect(nav.getByRole('link', { name: 'Accounts' })).toBeInViewport();
      const backdrop = page.locator('.drawer-backdrop');
      if (await backdrop.count()) {
        await backdrop.click({ position: { x: w - 10, y: h / 2 } });
        await expect(nav.getByRole('link', { name: 'Accounts' })).not.toBeInViewport();
      } else problems.push('drawer: no backdrop to close it by tapping outside');
    } else {
      await expect(page.getByRole('navigation', { name: 'Main navigation' }).getByRole('link', { name: 'Accounts' })).toBeInViewport();
    }
    expect(problems, problems.join('\n')).toEqual([]);
  });
}
