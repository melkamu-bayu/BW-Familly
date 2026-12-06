import { humanize, money, statusTone, validateAmount, validatePassword } from '../src/lib/format';

describe('format helpers', () => {
  it('formats money with currency and two decimals', () => {
    expect(money(1234.5)).toBe('ETB 1,234.50');
    expect(money('10')).toBe('ETB 10.00');
    expect(money(null)).toBe('—');
    expect(money('abc')).toBe('—');
  });
  it('humanizes identifiers', () => {
    expect(humanize('trip_income')).toBe('Trip Income');
    expect(humanize(null)).toBe('—');
  });
  it('validates amounts like the API (NUMERIC(16,2), > 0)', () => {
    expect(validateAmount('10')).toBeNull();
    expect(validateAmount('1,250.50')).toBeNull();
    expect(validateAmount('0')).not.toBeNull();
    expect(validateAmount('0', { allowZero: true })).toBeNull();
    expect(validateAmount('1.999')).not.toBeNull();
    expect(validateAmount('-1')).not.toBeNull();
    expect(validateAmount('')).not.toBeNull();
  });
  it('mirrors the server password policy', () => {
    expect(validatePassword('short')).not.toBeNull();
    expect(validatePassword('aaaaaaaaaaaa')).not.toBeNull();
    expect(validatePassword('Correct-Horse-Battery-9')).toBeNull();
  });
  it('maps statuses to tones', () => {
    expect(statusTone('paid')).toBe('green');
    expect(statusTone('outstanding')).toBe('red');
    expect(statusTone('partial')).toBe('amber');
  });
});
