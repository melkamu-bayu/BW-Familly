export interface CurrentUser {
  id: string;
  email: string;
  full_name: string;
  role: string;
  biometric_enabled: boolean;
  pin_is_set: boolean;
  permissions: string[];
  /** Minutes without activity before automatic sign-out (0 = off). */
  idle_timeout_minutes?: number;
}

export interface Account {
  id: string;
  name: string;
  account_type: string;
  account_number: string | null;
  opening_balance: string | number | null;
  current_balance: string | number;
  currency: string;
  status: string;
}

export interface Transfer {
  id: string;
  from_account_id: string;
  to_account_id: string;
  amount: string | number;
  transfer_date: string;
  created_at: string;
}

export interface BusinessUnit {
  id: string;
  name: string;
  unit_type: 'vehicle' | 'property' | 'shop' | 'project' | string;
  status: string | null;
  category_code: string;
  category_name: string;
}

export interface Txn {
  id: string;
  transaction_code: string;
  business_unit_id: string;
  account_id: string;
  category: string;
  description: string | null;
  amount: string | number;
  currency: string;
  payment_status: string;
  txn_date: string;
  created_at: string;
}

export interface Vehicle {
  id: string;
  business_unit_id: string;
  name: string;
  plate_number: string | null;
  vehicle_type: string | null;
  manufacturer: string | null;
  model: string | null;
  year: number | null;
  driver_name: string | null;
  mileage: number;
  operating_hours: number | null;
  status: string;
  insurance_expiry: string | null;
  registration_expiry: string | null;
  purchase_price: number | null;
  current_value: number | null;
  category_code: string;
  category_name: string;
}

export interface VehicleProfitability {
  revenue: number;
  expenses: number;
  profit: number;
  mileage: number;
  cost_per_km: number | null;
  profit_per_km: number | null;
  cost_per_operating_hour: number | null;
}

export interface MaintenanceRecord {
  id: string;
  description: string | null;
  cost: number | null;
  performed_at: string | null;
  next_due: string | null;
}

export interface Property {
  id: string;
  business_unit_id: string;
  name: string;
  address: string | null;
  property_type: string | null;
  rooms: number | null;
  monthly_rent: number;
  security_deposit: number | null;
  payment_frequency: string | null;
  status: string;
}

export interface Tenant {
  id: string;
  property_id: string;
  name: string;
  phone: string | null;
  contract_start: string | null;
  contract_end: string | null;
  active: boolean;
}

export interface RentalTxn {
  id: string;
  period_month: string;
  amount_due: number;
  amount_paid: number;
  status: string;
}

export interface PropertyDashboard {
  monthly_rent: number;
  annual_rent: number;
  collected_rent: number;
  outstanding_rent: number;
  property_expenses: number;
  net_rental_profit: number;
  occupancy_status: string;
}

export interface Product {
  id: string;
  name: string;
  sku: string | null;
  unit: string;
  purchase_price: number | null;
  selling_price: number | null;
  current_quantity: number;
  min_stock_level: number;
  warehouse_location: string | null;
  stock_value: number;
}

export interface Party {
  id: string;
  name: string;
  phone: string | null;
  email: string | null;
  outstanding_payable?: number;
  outstanding_balance?: number;
  credit_limit?: number;
}

export interface Purchase {
  id: string;
  invoice_number: string;
  supplier_id: string | null;
  total_cost: number;
  payment_status: string;
  purchase_date: string;
}

export interface Sale {
  id: string;
  invoice_number: string;
  customer_id: string | null;
  total_amount: number;
  discount: number;
  payment_status: string;
  sale_date: string;
}

export interface ShopDashboard {
  revenue: number;
  cost_of_goods_sold: number;
  gross_profit: number;
  operating_expenses: number;
  net_profit: number;
  low_stock_count: number;
}

export interface Summary {
  today: { revenue: number; expense: number; net_profit: number };
  this_month: { revenue: number; expense: number; net_profit: number };
  all_time: { revenue: number; expense: number; net_profit: number };
  cash_and_bank_balance: number;
  currency: string;
}

export interface PerformanceLine {
  category_code?: string;
  category?: string;
  name?: string;
  revenue: number;
  expense?: number;
  expenses?: number;
  profit: number;
  contribution_pct?: number;
  [key: string]: unknown;
}

export interface PLLine {
  label: string;
  revenue: number;
  expenses: number;
  profit: number;
}

export interface PLReport {
  consolidated: PLLine;
  by_category: PLLine[];
}

export interface TrendPoint {
  period_label: string;
  revenue: number;
  expenses: number;
  profit: number;
}

export interface Insight {
  text: string;
  category: string;
  severity: string;
}

export interface NotificationItem {
  id: string;
  type: string;
  title: string | null;
  body: string | null;
  is_read: boolean;
  created_at: string;
}

export interface Role {
  id: string;
  name: string;
  description: string | null;
  permissions: string[];
}

export interface AdminUser {
  id: string;
  full_name: string;
  email: string;
  phone: string | null;
  role: string;
  active: boolean;
  last_login_at: string | null;
  created_at: string | null;
  locked: boolean;
  status: 'active' | 'inactive' | 'suspended' | 'deleted';
  suspended_at: string | null;
  suspension_reason: string | null;
  deleted_at: string | null;
}

export interface AdminUserDetail extends AdminUser {
  active_sessions: number;
  failed_login_attempts: number;
  password_changed_at: string | null;
  deleted_by: string | null;
  is_self: boolean;
  recent_activity: { id: string; action: string; module: string | null; entity_type: string; entity_name: string | null; actor_name: string | null; result: string | null; created_at: string; role: 'actor' | 'subject' }[];
}

export interface AuditEntry {
  id: string;
  user_id: string | null;
  user_email: string | null;
  entity_type: string;
  entity_id: string;
  action: string;
  previous_value: Record<string, unknown> | null;
  new_value: Record<string, unknown> | null;
  created_at: string;
  actor_name: string | null;
  actor_role: string | null;
  module: string | null;
  entity_name: string | null;
  request_id: string | null;
  ip_address: string | null;
  result: string | null;
}

export interface BusinessType {
  id: string;
  name: string;
  description: string | null;
  active: boolean;
  sort_order: number;
  venture_count: number;
}

export interface VentureSummary {
  id: string;
  name: string;
  business_type_id: string;
  business_type: string | null;
  status: 'planning' | 'active' | 'suspended' | 'closed';
  location: string | null;
  responsible_person: string | null;
  start_date: string | null;
  initial_capital: number | null;
  current_valuation: number | null;
  asset_count: number;
  business_unit_id: string;
  project_id: string | null;
  updated_at: string | null;
}

export interface VentureAsset {
  asset_id: string;
  name: string;
  category_code?: string;
  category?: string;
  type?: string | null;
  identifier?: string | null;
  status?: string | null;
  current_value?: number | null;
  assignment_id?: string;
  assigned_at?: string;
  assigned_by?: string | null;
  unassigned_at?: string | null;
  unassigned_by?: string | null;
  end_reason?: string | null;
  note?: string | null;
  current_venture?: { venture_id: string; venture_name: string } | null;
}

export interface VentureDetail extends VentureSummary {
  business_type_active: boolean;
  description: string | null;
  notes: string | null;
  created_at: string | null;
  created_by: string | null;
  assets: VentureAsset[];
  asset_history: VentureAsset[];
  finance: { revenue: number; expenses: number; net: number; basis: string };
  project: { id: string; status: string; initial_investment: number; additional_investment: number } | null;
  /** Read-only history of the retired gold-mining project ledger (null when it holds no entries). */
  legacy_ledger: { entries: { id: string; txn_type: string; category: string | null; amount: number; txn_date: string }[]; totals: Record<string, number>; note: string } | null;
  documents: { id: string; filename: string; content_type: string; size_bytes: number; uploaded_at: string; uploaded_by: string | null }[];
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  per_page: number;
}
