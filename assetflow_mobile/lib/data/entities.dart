import '../core/format.dart';

/// Domain entities shared by every feature. Field names mirror the API (and
/// the admin web's types.ts) so both clients read the same contract.

String? _s(Object? v) => v?.toString();

class BusinessUnit {
  final String id, name, unitType, categoryCode, categoryName;
  final String? status;
  BusinessUnit.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        name = j['name'] ?? '',
        unitType = j['unit_type'] ?? '',
        status = j['status'],
        categoryCode = j['category_code'] ?? '',
        categoryName = j['category_name'] ?? '';
}

class Account {
  final String id, name, accountType, currency, status;
  final String? accountNumber;
  final double balance;
  final double? openingBalance;
  Account.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        name = j['name'] ?? '',
        accountType = j['account_type'] ?? '',
        accountNumber = j['account_number'],
        currency = j['currency'] ?? 'ETB',
        status = j['status'] ?? 'active',
        balance = toDouble(j['current_balance']),
        openingBalance = toDoubleOrNull(j['opening_balance']);
  bool get active => status == 'active';
}

class Transfer {
  final String id, fromAccountId, toAccountId, date;
  final double amount;
  Transfer.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        fromAccountId = j['from_account_id'],
        toAccountId = j['to_account_id'],
        amount = toDouble(j['amount']),
        date = j['transfer_date'] ?? '';
}

class Txn {
  final String id, code, businessUnitId, accountId, category, currency, paymentStatus, date;
  final String? description;
  final double amount;
  Txn.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        code = j['transaction_code'] ?? '',
        businessUnitId = j['business_unit_id'] ?? '',
        accountId = j['account_id'] ?? '',
        category = j['category'] ?? '',
        description = j['description'],
        amount = toDouble(j['amount']),
        currency = j['currency'] ?? 'ETB',
        paymentStatus = j['payment_status'] ?? '',
        date = j['txn_date'] ?? '';
}

class Vehicle {
  final String id, businessUnitId, name, status, categoryCode, categoryName;
  final String? plateNumber, vehicleType, manufacturer, model, driverName, insuranceExpiry, registrationExpiry;
  final int? year;
  final double mileage;
  final double? currentValue;
  Vehicle.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        businessUnitId = j['business_unit_id'] ?? '',
        name = j['name'] ?? '',
        plateNumber = j['plate_number'],
        vehicleType = j['vehicle_type'],
        manufacturer = j['manufacturer'],
        model = j['model'],
        year = (j['year'] as num?)?.toInt(),
        driverName = j['driver_name'],
        mileage = toDouble(j['mileage']),
        status = j['status'] ?? 'active',
        insuranceExpiry = j['insurance_expiry'],
        registrationExpiry = j['registration_expiry'],
        currentValue = toDoubleOrNull(j['current_value']),
        categoryCode = j['category_code'] ?? 'VEHICLES',
        categoryName = j['category_name'] ?? 'Vehicles';

  bool get isMachine => categoryCode == 'MACHINES';

  /// Insurance or registration expires within 30 days (or already has).
  bool get documentsDueSoon {
    bool soon(String? d) {
      final t = d == null ? null : DateTime.tryParse(d);
      return t != null && t.difference(DateTime.now()).inDays <= 30;
    }
    return soon(insuranceExpiry) || soon(registrationExpiry);
  }
}

class VehicleProfitability {
  final double revenue, expenses, profit, mileage;
  final double? costPerKm, profitPerKm;
  VehicleProfitability.fromJson(Map<String, dynamic> j)
      : revenue = toDouble(j['revenue']),
        expenses = toDouble(j['expenses']),
        profit = toDouble(j['profit']),
        mileage = toDouble(j['mileage']),
        costPerKm = toDoubleOrNull(j['cost_per_km']),
        profitPerKm = toDoubleOrNull(j['profit_per_km']);
}

class MaintenanceRecord {
  final String id;
  final String? description, performedAt, nextDue;
  final double? cost;
  MaintenanceRecord.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        description = j['description'],
        cost = toDoubleOrNull(j['cost']),
        performedAt = _s(j['performed_at']),
        nextDue = _s(j['next_due']);
}

class Property {
  final String id, businessUnitId, name, status;
  final String? address, propertyType;
  final int? rooms;
  final double monthlyRent;
  final double? securityDeposit;
  Property.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        businessUnitId = j['business_unit_id'] ?? '',
        name = j['name'] ?? '',
        address = j['address'],
        propertyType = j['property_type'],
        rooms = (j['rooms'] as num?)?.toInt(),
        monthlyRent = toDouble(j['monthly_rent']),
        securityDeposit = toDoubleOrNull(j['security_deposit']),
        status = j['status'] ?? 'vacant';
}

class Tenant {
  final String id, name;
  final String? phone, contractStart, contractEnd;
  final bool active;
  Tenant.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        name = j['name'] ?? '',
        phone = j['phone'],
        contractStart = _s(j['contract_start']),
        contractEnd = _s(j['contract_end']),
        active = j['active'] ?? true;
}

class RentalTxn {
  final String id, periodMonth, status;
  final double amountDue, amountPaid;
  RentalTxn.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        periodMonth = _s(j['period_month']) ?? '',
        amountDue = toDouble(j['amount_due']),
        amountPaid = toDouble(j['amount_paid']),
        status = j['status'] ?? '';
  double get balance => (amountDue - amountPaid).clamp(0, double.infinity).toDouble();
}

class PropertyDashboard {
  final double monthlyRent, collected, outstanding, expenses, netProfit;
  final String occupancy;
  PropertyDashboard.fromJson(Map<String, dynamic> j)
      : monthlyRent = toDouble(j['monthly_rent']),
        collected = toDouble(j['collected_rent']),
        outstanding = toDouble(j['outstanding_rent']),
        expenses = toDouble(j['property_expenses']),
        netProfit = toDouble(j['net_rental_profit']),
        occupancy = j['occupancy_status'] ?? '';
}

class Product {
  final String id, name, unit;
  final String? sku, warehouseLocation;
  final double quantity, minStock, stockValue;
  final double? purchasePrice, sellingPrice;
  Product.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        name = j['name'] ?? '',
        sku = j['sku'],
        unit = j['unit'] ?? 'piece',
        purchasePrice = toDoubleOrNull(j['purchase_price']),
        sellingPrice = toDoubleOrNull(j['selling_price']),
        quantity = toDouble(j['current_quantity']),
        minStock = toDouble(j['min_stock_level']),
        warehouseLocation = j['warehouse_location'],
        stockValue = toDouble(j['stock_value']);
  bool get lowStock => quantity <= minStock;
}

class Party {
  final String id, name;
  final String? phone, email;
  final double outstanding;
  Party.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        name = j['name'] ?? '',
        phone = j['phone'],
        email = j['email'],
        outstanding = toDouble(j['outstanding_payable'] ?? j['outstanding_balance']);
}

class ShopOrder {
  final String id, invoiceNumber, paymentStatus, date;
  final String? partyId;
  final double total, discount;
  ShopOrder.purchase(Map<String, dynamic> j)
      : id = j['id'],
        invoiceNumber = j['invoice_number'] ?? '',
        partyId = j['supplier_id'],
        total = toDouble(j['total_cost']),
        discount = 0,
        paymentStatus = j['payment_status'] ?? '',
        date = _s(j['purchase_date']) ?? '';
  ShopOrder.sale(Map<String, dynamic> j)
      : id = j['id'],
        invoiceNumber = j['invoice_number'] ?? '',
        partyId = j['customer_id'],
        total = toDouble(j['total_amount']),
        discount = toDouble(j['discount']),
        paymentStatus = j['payment_status'] ?? '',
        date = _s(j['sale_date']) ?? '';
}

class ShopDashboard {
  final double revenue, cogs, grossProfit, operatingExpenses, netProfit;
  final int lowStockCount;
  ShopDashboard.fromJson(Map<String, dynamic> j)
      : revenue = toDouble(j['revenue']),
        cogs = toDouble(j['cost_of_goods_sold']),
        grossProfit = toDouble(j['gross_profit']),
        operatingExpenses = toDouble(j['operating_expenses']),
        netProfit = toDouble(j['net_profit']),
        lowStockCount = (j['low_stock_count'] as num?)?.toInt() ?? 0;
}

class ProjectDashboard {
  final String name, status;
  final double investment, expenses, revenue, netProfit;
  final double? roi;
  ProjectDashboard.fromJson(Map<String, dynamic> j)
      : name = j['name'] ?? '',
        status = j['status'] ?? '',
        investment = toDouble(j['total_investment']),
        expenses = toDouble(j['total_expenses']),
        revenue = toDouble(j['total_revenue']),
        netProfit = toDouble(j['net_profit']),
        roi = toDoubleOrNull(j['roi']);
}

class ProjectTxn {
  final String id, type, date;
  final String? category;
  final double amount;
  ProjectTxn.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        type = j['txn_type'] ?? '',
        category = j['category'],
        amount = toDouble(j['amount']),
        date = _s(j['txn_date']) ?? '';
}

class PeriodTotals {
  final double revenue, expense, profit;
  PeriodTotals.fromJson(Map<String, dynamic>? j)
      : revenue = toDouble(j?['revenue']),
        expense = toDouble(j?['expense']),
        profit = toDouble(j?['net_profit']);
}

class Summary {
  final PeriodTotals today, month, allTime;
  final double cashAndBank;
  final String currency;
  Summary.fromJson(Map<String, dynamic> j)
      : today = PeriodTotals.fromJson(j['today']),
        month = PeriodTotals.fromJson(j['this_month']),
        allTime = PeriodTotals.fromJson(j['all_time']),
        cashAndBank = toDouble(j['cash_and_bank_balance']),
        currency = j['currency'] ?? 'ETB';
}

class CategoryPerformance {
  final String category, code;
  final double revenue, expense, profit, share;
  CategoryPerformance.fromJson(Map<String, dynamic> j)
      : category = j['category'] ?? '',
        code = j['code'] ?? '',
        revenue = toDouble(j['revenue']),
        expense = toDouble(j['expense']),
        profit = toDouble(j['profit']),
        share = toDouble(j['percentage_contribution']);
}

class TrendPoint {
  final String label;
  final double revenue, expense, profit;
  TrendPoint.fromJson(Map<String, dynamic> j)
      : label = j['period_label'] ?? '',
        revenue = toDouble(j['revenue']),
        expense = toDouble(j['expense'] ?? j['expenses']),
        profit = toDouble(j['profit']);
}

class Insight {
  final String text, severity;
  Insight.fromJson(Map<String, dynamic> j)
      : text = j['text'] ?? '',
        severity = j['severity'] ?? 'info';
}

class PLLine {
  final String label;
  final double revenue, expenses, profit;
  PLLine.fromJson(Map<String, dynamic> j)
      : label = j['label'] ?? '',
        revenue = toDouble(j['revenue']),
        expenses = toDouble(j['expenses']),
        profit = toDouble(j['profit']);
}

class PLReport {
  final PLLine consolidated;
  final List<PLLine> byCategory;
  PLReport.fromJson(Map<String, dynamic> j)
      : consolidated = PLLine.fromJson(j['consolidated'] as Map<String, dynamic>),
        byCategory = (j['by_category'] as List? ?? []).map((e) => PLLine.fromJson(e)).toList();
}

class CashFlow {
  final double inflow, outflow, net;
  final List<({String label, double inflow, double outflow})> points;
  CashFlow.fromJson(Map<String, dynamic> j)
      : inflow = toDouble(j['total_inflow']),
        outflow = toDouble(j['total_outflow']),
        net = toDouble(j['net_cash_flow']),
        points = (j['points'] as List? ?? [])
            .map((p) => (label: (p['period_label'] ?? '') as String, inflow: toDouble(p['inflow']), outflow: toDouble(p['outflow'])))
            .toList();
}

class Outstanding {
  final String name;
  final double amount;
  Outstanding.receivable(Map<String, dynamic> j)
      : name = j['customer_name'] ?? '',
        amount = toDouble(j['outstanding_balance'] ?? j['amount']);
  Outstanding.payable(Map<String, dynamic> j)
      : name = j['supplier_name'] ?? '',
        amount = toDouble(j['outstanding_payable'] ?? j['amount']);
}

class AppNotification {
  final String id, type, createdAt;
  final String? title, body;
  final bool isRead;
  AppNotification.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        type = j['type'] ?? '',
        title = j['title'],
        body = j['body'],
        isRead = j['is_read'] ?? false,
        createdAt = j['created_at'] ?? '';
}

class AuditEntry {
  final String id, entityType, entityId, action, createdAt;
  final String? userEmail;
  final Map<String, dynamic>? previous, next;
  AuditEntry.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        entityType = j['entity_type'] ?? '',
        entityId = j['entity_id'] ?? '',
        action = j['action'] ?? '',
        userEmail = j['user_email'],
        previous = (j['previous_value'] as Map?)?.cast<String, dynamic>(),
        next = (j['new_value'] as Map?)?.cast<String, dynamic>(),
        createdAt = j['created_at'] ?? '';
}

// ---------------------------------------------------------------- Business Ventures

class BusinessType {
  final String id, name;
  final String? description;
  final bool active;
  final int sortOrder, ventureCount;
  BusinessType.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        name = j['name'] ?? '',
        description = j['description'],
        active = j['active'] == true,
        sortOrder = (j['sort_order'] as num?)?.toInt() ?? 100,
        ventureCount = (j['venture_count'] as num?)?.toInt() ?? 0;
}

class VentureSummary {
  final String id, name, businessTypeId, status, businessUnitId;
  final String? businessType, location, responsiblePerson, startDate, projectId;
  final double? initialCapital, currentValuation;
  final int assetCount;
  VentureSummary.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        name = j['name'] ?? '',
        businessTypeId = _s(j['business_type_id']) ?? '',
        businessType = j['business_type'],
        status = j['status'] ?? 'active',
        location = j['location'],
        responsiblePerson = j['responsible_person'],
        startDate = _s(j['start_date']),
        initialCapital = toDoubleOrNull(j['initial_capital']),
        currentValuation = toDoubleOrNull(j['current_valuation']),
        assetCount = (j['asset_count'] as num?)?.toInt() ?? 0,
        businessUnitId = _s(j['business_unit_id']) ?? '',
        projectId = _s(j['project_id']);
}

class VentureAsset {
  final String assetId, name;
  final String? category, categoryCode, identifier, status, assignmentId, assignedAt, assignedBy, unassignedAt, unassignedBy, endReason, note;
  final String? currentVentureId, currentVentureName;
  VentureAsset.fromJson(Map<String, dynamic> j)
      : assetId = _s(j['asset_id']) ?? '',
        name = j['name'] ?? '',
        category = j['category'],
        categoryCode = j['category_code'],
        identifier = j['identifier'],
        status = j['status'],
        assignmentId = _s(j['assignment_id']),
        assignedAt = _s(j['assigned_at']),
        assignedBy = j['assigned_by'],
        unassignedAt = _s(j['unassigned_at']),
        unassignedBy = j['unassigned_by'],
        endReason = j['end_reason'],
        note = j['note'],
        currentVentureId = _s((j['current_venture'] as Map?)?['venture_id']),
        currentVentureName = (j['current_venture'] as Map?)?['venture_name'] as String?;
}

class VentureDocument {
  final String id, filename, contentType;
  final int sizeBytes;
  final String? uploadedAt, uploadedBy;
  VentureDocument.fromJson(Map<String, dynamic> j)
      : id = j['id'],
        filename = j['filename'] ?? 'document',
        contentType = j['content_type'] ?? '',
        sizeBytes = (j['size_bytes'] as num?)?.toInt() ?? 0,
        uploadedAt = _s(j['uploaded_at']),
        uploadedBy = j['uploaded_by'];
}

class VentureDetail extends VentureSummary {
  final String? description, notes, createdAt, createdBy;
  final bool businessTypeActive;
  final List<VentureAsset> assets, history;
  final List<VentureDocument> documents;
  final double revenue, expenses, net;
  final bool hasProject;
  VentureDetail.fromJson(Map<String, dynamic> j)
      : description = j['description'],
        notes = j['notes'],
        createdAt = _s(j['created_at']),
        createdBy = j['created_by'],
        businessTypeActive = j['business_type_active'] == true,
        assets = ((j['assets'] as List?) ?? const []).map((e) => VentureAsset.fromJson(e as Map<String, dynamic>)).toList(),
        history = ((j['asset_history'] as List?) ?? const []).map((e) => VentureAsset.fromJson(e as Map<String, dynamic>)).toList(),
        documents = ((j['documents'] as List?) ?? const []).map((e) => VentureDocument.fromJson(e as Map<String, dynamic>)).toList(),
        revenue = toDouble((j['finance'] as Map?)?['revenue']),
        expenses = toDouble((j['finance'] as Map?)?['expenses']),
        net = toDouble((j['finance'] as Map?)?['net']),
        hasProject = j['project'] != null,
        super.fromJson(j);
}
