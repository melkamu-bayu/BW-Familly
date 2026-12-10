import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/format.dart';
import 'api.dart';
import 'entities.dart';

/// One provider per API resource. Screens `ref.invalidate(...)` the relevant
/// providers after a write so every view shows server-authoritative data.

final summaryProvider = FutureProvider.autoDispose<Summary>(
    (ref) async => Summary.fromJson(await Api.get('/dashboard/summary')));

final categoryPerformanceProvider = FutureProvider.autoDispose<List<CategoryPerformance>>(
    (ref) async => (await Api.list('/dashboard/business-performance')).map(CategoryPerformance.fromJson).toList());

final weeklyTrendProvider = FutureProvider.autoDispose<List<TrendPoint>>((ref) async {
  final now = DateTime.now();
  final data = await Api.get('/analytics/trends', query: {
    'date_from': Fmt.isoDate(now.subtract(const Duration(days: 84))),
    'date_to': Fmt.isoDate(now),
    'group_by': 'week',
  });
  return ((data['points'] as List?) ?? []).map((e) => TrendPoint.fromJson(e)).toList();
});

final insightsProvider = FutureProvider.autoDispose<List<Insight>>(
    (ref) async => (await Api.list('/analytics/insights')).map(Insight.fromJson).toList());

final businessUnitsProvider = FutureProvider<List<BusinessUnit>>(
    (ref) async => (await Api.list('/business-units')).map(BusinessUnit.fromJson).toList());

final accountsProvider = FutureProvider.autoDispose<List<Account>>(
    (ref) async => (await Api.list('/accounts')).map(Account.fromJson).toList());

final transfersProvider = FutureProvider.autoDispose<List<Transfer>>((ref) async =>
    (await Api.list('/accounts/transfers/history', query: {'per_page': 100})).map(Transfer.fromJson).toList());

/// Filters for the revenue/expense ledger. `kind` is 'revenue' or 'expense'.
class TxnQuery {
  final String kind;
  final String? unitId, category, dateFrom, dateTo;
  final int page;
  const TxnQuery({required this.kind, this.unitId, this.category, this.dateFrom, this.dateTo, this.page = 1});

  TxnQuery copyWith({String? kind, String? unitId, String? category, String? dateFrom, String? dateTo, int? page, bool clearUnit = false, bool clearCategory = false, bool clearDates = false}) =>
      TxnQuery(
        kind: kind ?? this.kind,
        unitId: clearUnit ? null : unitId ?? this.unitId,
        category: clearCategory ? null : category ?? this.category,
        dateFrom: clearDates ? null : dateFrom ?? this.dateFrom,
        dateTo: clearDates ? null : dateTo ?? this.dateTo,
        page: page ?? this.page,
      );

  String get path => kind == 'revenue' ? '/revenue' : '/expenses';

  @override
  bool operator ==(Object other) =>
      other is TxnQuery && other.kind == kind && other.unitId == unitId && other.category == category &&
      other.dateFrom == dateFrom && other.dateTo == dateTo && other.page == page;

  @override
  int get hashCode => Object.hash(kind, unitId, category, dateFrom, dateTo, page);
}

const txnPageSize = 30;

final txnsProvider = FutureProvider.autoDispose.family<List<Txn>, TxnQuery>((ref, q) async {
  final rows = await Api.list(q.path, query: {
    'business_unit_id': q.unitId,
    'category': q.category,
    'date_from': q.dateFrom,
    'date_to': q.dateTo,
    'page': q.page,
    'per_page': txnPageSize,
  });
  return rows.map(Txn.fromJson).toList();
});

final vehiclesProvider = FutureProvider.autoDispose<List<Vehicle>>(
    (ref) async => (await Api.list('/vehicles')).map(Vehicle.fromJson).toList());

final vehicleProfitProvider = FutureProvider.autoDispose.family<VehicleProfitability, String>(
    (ref, id) async => VehicleProfitability.fromJson(await Api.get('/vehicles/$id/profitability')));

final maintenanceProvider = FutureProvider.autoDispose.family<List<MaintenanceRecord>, String>(
    (ref, id) async => (await Api.list('/vehicles/$id/maintenance')).map(MaintenanceRecord.fromJson).toList());

final propertiesProvider = FutureProvider.autoDispose<List<Property>>(
    (ref) async => (await Api.list('/properties')).map(Property.fromJson).toList());

final propertyDashboardProvider = FutureProvider.autoDispose.family<PropertyDashboard, String>(
    (ref, id) async => PropertyDashboard.fromJson(await Api.get('/properties/$id/dashboard')));

final tenantsProvider = FutureProvider.autoDispose.family<List<Tenant>, String>(
    (ref, id) async => (await Api.list('/properties/$id/tenants')).map(Tenant.fromJson).toList());

final rentHistoryProvider = FutureProvider.autoDispose.family<List<RentalTxn>, String>(
    (ref, id) async => (await Api.list('/properties/$id/rent-history')).map(RentalTxn.fromJson).toList());

final productsProvider = FutureProvider.autoDispose<List<Product>>(
    (ref) async => (await Api.list('/shop/products')).map(Product.fromJson).toList());

final suppliersProvider = FutureProvider.autoDispose<List<Party>>(
    (ref) async => (await Api.list('/shop/suppliers')).map(Party.fromJson).toList());

final customersProvider = FutureProvider.autoDispose<List<Party>>(
    (ref) async => (await Api.list('/shop/customers')).map(Party.fromJson).toList());

final salesProvider = FutureProvider.autoDispose<List<ShopOrder>>(
    (ref) async => (await Api.list('/shop/sales', query: {'per_page': 100})).map(ShopOrder.sale).toList());

final purchasesProvider = FutureProvider.autoDispose<List<ShopOrder>>(
    (ref) async => (await Api.list('/shop/purchases', query: {'per_page': 100})).map(ShopOrder.purchase).toList());

final shopDashboardProvider = FutureProvider.autoDispose<ShopDashboard>(
    (ref) async => ShopDashboard.fromJson(await Api.get('/shop/dashboard')));

final projectDashboardProvider = FutureProvider.autoDispose<ProjectDashboard>(
    (ref) async => ProjectDashboard.fromJson(await Api.get('/projects/gold-mining/dashboard')));

final projectTxnsProvider = FutureProvider.autoDispose<List<ProjectTxn>>(
    (ref) async => (await Api.list('/projects/gold-mining/transactions')).map(ProjectTxn.fromJson).toList());

/// Inclusive date range for reports (ISO dates).
typedef DateRange = ({String from, String to});

final plProvider = FutureProvider.autoDispose.family<PLReport, DateRange>((ref, r) async =>
    PLReport.fromJson(await Api.get('/reports/profit-loss', query: {'date_from': r.from, 'date_to': r.to})));

final plByAssetProvider = FutureProvider.autoDispose.family<List<PLLine>, DateRange>((ref, r) async =>
    (await Api.list('/reports/profit-loss/by-asset', query: {'date_from': r.from, 'date_to': r.to})).map(PLLine.fromJson).toList());

final cashFlowProvider = FutureProvider.autoDispose.family<CashFlow, DateRange>((ref, r) async => CashFlow.fromJson(
    await Api.get('/reports/cash-flow', query: {'date_from': r.from, 'date_to': r.to, 'group_by': 'week'})));

final receivablesProvider = FutureProvider.autoDispose<List<Outstanding>>(
    (ref) async => (await Api.list('/reports/receivables')).map(Outstanding.receivable).toList());

final payablesProvider = FutureProvider.autoDispose<List<Outstanding>>(
    (ref) async => (await Api.list('/reports/payables')).map(Outstanding.payable).toList());

final notificationsProvider = FutureProvider.autoDispose.family<List<AppNotification>, bool>((ref, unreadOnly) async =>
    (await Api.list('/notifications', query: {'unread_only': unreadOnly, 'limit': 200})).map(AppNotification.fromJson).toList());

final unreadCountProvider = FutureProvider.autoDispose<int>((ref) async =>
    (await Api.list('/notifications', query: {'unread_only': true, 'limit': 200})).length);

typedef AuditQuery = ({String? entityType, String? action, int page});

final auditProvider = FutureProvider.autoDispose.family<({List<AuditEntry> items, int total}), AuditQuery>((ref, q) async {
  final data = await Api.get('/audit-logs', query: {'entity_type': q.entityType, 'action': q.action, 'page': q.page, 'per_page': 30});
  return (
    items: ((data['items'] as List?) ?? []).map((e) => AuditEntry.fromJson(e)).toList(),
    total: (data['total'] as num?)?.toInt() ?? 0,
  );
});

// ---------------------------------------------------------------- Business Ventures

final ventureTypesProvider = FutureProvider.autoDispose<List<BusinessType>>(
    (ref) async => (await Api.list('/ventures/types')).map(BusinessType.fromJson).toList());

/// Search and filters for the Business Ventures list.
class VentureQuery {
  final String search;
  final String? typeId, status;
  const VentureQuery({this.search = '', this.typeId, this.status});
  @override
  bool operator ==(Object other) => other is VentureQuery && other.search == search && other.typeId == typeId && other.status == status;
  @override
  int get hashCode => Object.hash(search, typeId, status);
}

final venturesProvider = FutureProvider.autoDispose.family<List<VentureSummary>, VentureQuery>((ref, q) async =>
    (await Api.list('/ventures', query: {'search': q.search, 'type_id': q.typeId, 'status': q.status})).map(VentureSummary.fromJson).toList());

final ventureDetailProvider = FutureProvider.autoDispose.family<VentureDetail, String>(
    (ref, id) async => VentureDetail.fromJson(await Api.get('/ventures/$id') as Map<String, dynamic>));

final availableAssetsProvider = FutureProvider.autoDispose.family<List<VentureAsset>, String>((ref, search) async {
  final data = await Api.get('/ventures/assets/available', query: {'search': search});
  return ((data['items'] as List?) ?? const []).map((e) => VentureAsset.fromJson(e as Map<String, dynamic>)).toList();
});
