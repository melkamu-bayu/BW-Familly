import 'dart:convert';
import 'dart:io';

import 'package:flutter/services.dart';

import 'fake_api.dart';

/// Loads Roboto and Material Icons from the Flutter SDK so text is measured
/// like on a device (the default test font is much wider).
Future<void> loadRealFonts() async {
  final root = Platform.environment['FLUTTER_ROOT'];
  final dir = Directory('$root/bin/cache/artifacts/material_fonts');
  final roboto = FontLoader('Roboto');
  for (final f in dir.listSync().whereType<File>().where((f) => f.path.contains('Roboto-'))) {
    roboto.addFont(Future.value(ByteData.view((await f.readAsBytes()).buffer)));
  }
  await roboto.load();
  final icons = FontLoader('MaterialIcons')
    ..addFont(Future.value(ByteData.view(File('${dir.path}/MaterialIcons-Regular.otf').readAsBytesSync().buffer)));
  await icons.load();
}

Map<String, dynamic> _p(num r, num e) => {'revenue': r, 'expense': e, 'net_profit': r - e};

/// Fake API with realistic data for every screen.
FakeApi realisticApi() {
  final api = FakeApi();
  final accounts = [
    {'id': 'a1', 'name': 'Main Cash', 'account_type': 'cash', 'currency': 'ETB', 'status': 'active', 'current_balance': 184250},
    {'id': 'a2', 'name': 'Commercial Bank of Ethiopia — Merkato branch', 'account_type': 'bank', 'currency': 'ETB', 'status': 'active', 'current_balance': 2436900.5},
    {'id': 'a3', 'name': 'telebirr business wallet', 'account_type': 'mobile_money', 'currency': 'ETB', 'status': 'active', 'current_balance': 38400},
  ];
  final units = [
    {'id': 'u1', 'name': 'Isuzu FSR AA-3-B4521', 'unit_type': 'vehicle', 'category_code': 'VEHICLES', 'category_name': 'Vehicles'},
    {'id': 'u2', 'name': 'EX-3952', 'unit_type': 'vehicle', 'category_code': 'MACHINES', 'category_name': 'Machines'},
    {'id': 'u3', 'name': 'Bole Villa 2', 'unit_type': 'property', 'category_code': 'PROPERTIES', 'category_name': 'Rental houses'},
    {'id': 'u4', 'name': 'Construction shop', 'unit_type': 'shop', 'category_code': 'SHOP', 'category_name': 'Shop'},
  ];
  api
    ..on('GET /dashboard/summary', {
      'today': _p(42500, 9800),
      'this_month': _p(1268400, 512750),
      'all_time': _p(18420000, 9310500),
      'cash_and_bank_balance': 2659550.5,
      'currency': 'ETB',
    })
    ..on('GET /dashboard/business-performance', [
      {'category': 'Vehicles', 'code': 'VEHICLES', 'revenue': 612000, 'expense': 238000, 'profit': 374000, 'percentage_contribution': 48},
      {'category': 'Machines', 'code': 'MACHINES', 'revenue': 356000, 'expense': 149500, 'profit': 206500, 'percentage_contribution': 28},
      {'category': 'Rental houses', 'code': 'PROPERTIES', 'revenue': 180000, 'expense': 41250, 'profit': 138750, 'percentage_contribution': 14},
      {'category': 'Shop', 'code': 'SHOP', 'revenue': 120400, 'expense': 84000, 'profit': 36400, 'percentage_contribution': 10},
    ])
    ..on('GET /analytics/trends', {
      'points': [
        for (var w = 38; w <= 49; w++)
          {'period_label': '2026-W$w', 'revenue': 230000 + (w % 5) * 41000 + w * 900, 'expense': 98000 + (w % 3) * 27000, 'profit': 0},
      ]
    })
    ..on('GET /analytics/insights', [
      {'text': 'Fuel spend on machines is up 18% compared with last month.', 'category': 'machines', 'severity': 'warning'},
      {'text': 'Bole Villa 2 rent for December is still outstanding.', 'category': 'properties', 'severity': 'info'},
    ])
    ..on('GET /shop/products', [
      {'id': 'p1', 'name': 'Dangote cement 50 kg', 'unit': 'bag', 'current_quantity': 6, 'min_stock_level': 40, 'selling_price': 1150, 'purchase_price': 960, 'stock_value': 5760},
      {'id': 'p2', 'name': 'Rebar 12 mm', 'unit': 'piece', 'current_quantity': 320, 'min_stock_level': 100, 'selling_price': 640, 'purchase_price': 540, 'stock_value': 172800},
    ])
    ..on('GET /notifications', [
      {'id': 'n1', 'type': 'rent_overdue', 'title': 'Rent overdue: Bole Villa 2', 'body': 'ETB 45,000 outstanding for December', 'is_read': false, 'created_at': '2026-12-07T09:00:00Z'},
      {'id': 'n2', 'type': 'low_stock', 'title': 'Low stock: Dangote cement 50 kg', 'body': '6 bags left (alert level 40)', 'is_read': false, 'created_at': '2026-12-07T08:00:00Z'},
    ])
    ..on('GET /accounts', accounts)
    ..on('GET /business-units', units)
    ..on('GET /expenses', [
      {'id': 't1', 'transaction_code': 'EXP-0412', 'business_unit_id': 'u2', 'account_id': 'a1', 'category': 'fuel', 'amount': 18500, 'currency': 'ETB', 'payment_status': 'paid', 'txn_date': '2026-12-07'},
      {'id': 't2', 'transaction_code': 'EXP-0411', 'business_unit_id': 'u1', 'account_id': 'a2', 'category': 'maintenance', 'amount': 42300, 'currency': 'ETB', 'payment_status': 'paid', 'txn_date': '2026-12-06'},
    ])
    ..on('GET /revenue', [
      {'id': 'r1', 'transaction_code': 'REV-0988', 'business_unit_id': 'u1', 'account_id': 'a2', 'category': 'transport_income', 'amount': 65000, 'currency': 'ETB', 'payment_status': 'received', 'txn_date': '2026-12-07'},
      {'id': 'r2', 'transaction_code': 'REV-0987', 'business_unit_id': 'u3', 'account_id': 'a2', 'category': 'rent_income', 'amount': 45000, 'currency': 'ETB', 'payment_status': 'received', 'txn_date': '2026-12-05'},
    ])
    ..on('GET /vehicles', [
      {'id': 'v1', 'name': 'Isuzu FSR AA-3-B4521', 'category_code': 'VEHICLES', 'status': 'active'},
      {'id': 'v2', 'name': 'EX-3952', 'category_code': 'MACHINES', 'status': 'active'},
    ])
    ..on('GET /properties', [
      {'id': 'h1', 'name': 'Bole Villa 2', 'status': 'occupied', 'monthly_rent': 45000},
    ])
    ..on('GET /shop/dashboard', {'revenue': 120400, 'cogs': 84000, 'gross_profit': 36400, 'expenses': 6000, 'net_profit': 30400, 'low_stock_count': 1})
    ..on('GET /accounts/transfers/history', [
      {'id': 'tr1', 'from_account_id': 'a2', 'to_account_id': 'a1', 'amount': 50000, 'transfer_date': '2026-12-04'},
    ])
    ..on('GET /shop/sales', [
      {'id': 's1', 'invoice_number': 'INV-2026-0311', 'customer_id': 'c1', 'total_amount': 23000, 'discount': 500, 'payment_status': 'paid', 'sale_date': '2026-12-07'},
      {'id': 's2', 'invoice_number': 'INV-2026-0310', 'customer_id': 'c1', 'total_amount': 115000, 'discount': 0, 'payment_status': 'pending', 'sale_date': '2026-12-05'},
    ])
    ..on('GET /shop/purchases', [
      {'id': 'pu1', 'invoice_number': 'PO-2026-077', 'supplier_id': 'sp1', 'total_cost': 192000, 'payment_status': 'pending', 'purchase_date': '2026-12-02'},
    ])
    ..on('GET /shop/suppliers', [
      {'id': 'sp1', 'name': 'Derba Midroc Cement Share Company', 'phone': '+251 11 551 2345', 'email': 'sales@derba.example', 'outstanding_payable': 192000},
    ])
    ..on('GET /shop/customers', [
      {'id': 'c1', 'name': 'Abebe Kebede Construction PLC', 'phone': '+251 91 123 4567', 'outstanding_balance': 115000},
    ])
    ..on('GET /projects/gold-mining/transactions', [
      {'id': 'g1', 'txn_type': 'expense', 'category': 'fuel', 'amount': 64000, 'txn_date': '2026-12-06'},
      {'id': 'g2', 'txn_type': 'revenue', 'category': 'gold_sale', 'amount': 420000, 'txn_date': '2026-12-03'},
    ])
    ..on('GET /reports/profit-loss', {
      'consolidated': {'label': 'All businesses', 'revenue': 1268400, 'expenses': 512750, 'profit': 755650},
      'by_category': [
        {'label': 'Vehicles', 'revenue': 612000, 'expenses': 238000, 'profit': 374000},
        {'label': 'Machines', 'revenue': 356000, 'expenses': 149500, 'profit': 206500},
        {'label': 'Rental houses', 'revenue': 180000, 'expenses': 41250, 'profit': 138750},
      ],
    })
    ..on('GET /reports/profit-loss/by-asset', [
      {'label': 'Isuzu FSR AA-3-B4521', 'revenue': 402000, 'expenses': 151000, 'profit': 251000},
      {'label': 'EX-3952', 'revenue': 356000, 'expenses': 149500, 'profit': 206500},
    ])
    ..on('GET /reports/cash-flow', {
      'total_inflow': 1268400, 'total_outflow': 512750, 'net_cash_flow': 755650,
      'points': [
        for (var w = 45; w <= 49; w++) {'period_label': '2026-W$w', 'inflow': 220000 + w * 1000, 'outflow': 90000 + w * 500, 'net': 0},
      ],
    })
    ..on('GET /reports/receivables', [
      {'customer_name': 'Abebe Kebede Construction PLC', 'outstanding_balance': 115000},
    ])
    ..on('GET /reports/payables', [
      {'supplier_name': 'Derba Midroc Cement Share Company', 'outstanding_payable': 192000},
    ])
    ..on('GET /audit-logs', {
      'items': [
        {'id': 'x1', 'entity_type': 'expense_transaction', 'entity_id': 't1', 'action': 'create', 'user_email': 'owner@bwfamily.example', 'created_at': '2026-12-07T10:00:00Z', 'new_value': {'amount': '18500.00'}},
      ],
      'total': 1,
    })
    ..on('GET /projects/gold-mining/dashboard', {'name': 'Gold mining — Shakiso', 'status': 'active', 'total_investment': 3200000, 'total_expenses': 940000, 'total_revenue': 1350000, 'net_profit': 410000, 'roi': 12.8});
  // Business Ventures
  api
    ..on('GET /ventures/types', ventureTypesFixture)
    ..on('GET /ventures', [ventureSummaryFixture, {...ventureSummaryFixture, 'id': 'v2', 'name': 'Bishoftu Dairy Cooperative and Livestock Holdings', 'business_type': 'Livestock Farming', 'project_id': null, 'status': 'planning'}])
    ..on('GET /ventures/v1', ventureDetailFixture)
    ..on('GET /ventures/assets/available', {'items': availableAssetsFixture, 'categories': []});
  // BW AI Business Intelligence: real API responses (test/fixtures/bi).
  Map<String, dynamic> bi(String n) => jsonDecode(File('test/fixtures/bi/$n.json').readAsStringSync()) as Map<String, dynamic>;
  api
    ..on('GET /intelligence/overview', bi('overview'))
    ..on('GET /intelligence/alerts', bi('alerts'))
    ..on('GET /intelligence/market', bi('market'))
    ..on('GET /intelligence/forecasts', bi('forecasts_ok'))
    ..on('GET /intelligence/plans', bi('plans_horizon_90d'))
    ..on('GET /intelligence/simulator/baseline', bi('simulator_baseline'))
    ..on('POST /intelligence/advisor', bi('advisor'))
    ..on('POST /intelligence/simulate', bi('simulate'));
  return api;
}


const ventureTypesFixture = [
  {'id': 't1', 'name': 'Gold Mining', 'description': 'Artisanal and small-scale gold mining.', 'active': true, 'sort_order': 10, 'venture_count': 1},
  {'id': 't2', 'name': 'Livestock Farming', 'description': 'Cattle, poultry and dairy.', 'active': true, 'sort_order': 30, 'venture_count': 1},
  {'id': 't3', 'name': 'Software Development', 'description': null, 'active': false, 'sort_order': 50, 'venture_count': 0},
];

const ventureSummaryFixture = {
  'id': 'v1', 'name': 'Gold Mining Project', 'business_type_id': 't1', 'business_type': 'Gold Mining', 'status': 'active',
  'location': 'Shakiso, Guji Zone', 'responsible_person': 'Abebe Kebede', 'start_date': '2025-03-01',
  'initial_capital': 3200000, 'current_valuation': 4100000, 'asset_count': 2, 'business_unit_id': 'u9', 'project_id': 'p1',
  'updated_at': '2026-12-09T10:00:00Z',
};

const ventureDetailFixture = {
  ...ventureSummaryFixture,
  'business_type_active': true,
  'description': 'Existing gold-mining project, linked to Business Ventures.',
  'notes': 'Licence renewal due in March.',
  'created_at': '2026-12-09T08:00:00Z',
  'created_by': 'Owner',
  'assets': [
    {'asset_id': 'a1', 'name': 'CAT 320 Excavator', 'category_code': 'MACHINES', 'category': 'Machines', 'identifier': 'EX-3952', 'status': 'active',
     'assignment_id': 'as1', 'assigned_at': '2026-12-09T09:00:00Z', 'assigned_by': 'Owner'},
    {'asset_id': 'a2', 'name': 'Honda 7kVA Generator', 'category_code': 'EQUIPMENT', 'category': 'Equipment', 'identifier': null, 'status': 'active',
     'assignment_id': 'as2', 'assigned_at': '2026-12-09T09:00:00Z', 'assigned_by': 'Owner'},
  ],
  'asset_history': [
    {'asset_id': 'a3', 'name': 'Isuzu FSR', 'category': 'Vehicles', 'assignment_id': 'as0', 'assigned_at': '2026-11-01T09:00:00Z', 'assigned_by': 'Owner',
     'unassigned_at': '2026-12-01T09:00:00Z', 'unassigned_by': 'Owner', 'end_reason': 'transferred', 'note': 'Moved to the shop'},
  ],
  'finance': {'revenue': 1350000, 'expenses': 940000, 'net': 410000, 'basis': 'All recorded transactions'},
  'project': {'id': 'p1', 'status': 'active', 'initial_investment': 3200000, 'additional_investment': 0},
  'documents': [
    {'id': 'd1', 'filename': 'mining-licence-2026.pdf', 'content_type': 'application/pdf', 'size_bytes': 245000, 'uploaded_at': '2026-12-09T09:30:00Z', 'uploaded_by': 'Owner'},
  ],
};

const availableAssetsFixture = [
  {'asset_id': 'a4', 'name': 'Toyota Hilux', 'category_code': 'VEHICLES', 'category': 'Vehicles', 'identifier': 'AA-12345', 'current_venture': null},
  {'asset_id': 'a3', 'name': 'Isuzu FSR', 'category_code': 'VEHICLES', 'category': 'Vehicles', 'identifier': 'AA-77777',
   'current_venture': {'venture_id': 'v2', 'venture_name': 'Bishoftu Dairy'}},
  {'asset_id': 'a1', 'name': 'CAT 320 Excavator', 'category_code': 'MACHINES', 'category': 'Machines', 'current_venture': {'venture_id': 'v1', 'venture_name': 'Gold Mining Project'}},
];
