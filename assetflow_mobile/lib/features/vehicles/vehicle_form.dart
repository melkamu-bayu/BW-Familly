import 'package:flutter/material.dart';

import '../../core/api_client.dart';
import '../../core/validation/validators.dart';
import '../../data/api.dart';
import '../../data/entities.dart';
import '../../ui/kit.dart';
import '../../ui/select.dart';

Future<bool> openVehicleForm(BuildContext context, {Vehicle? vehicle}) async {
  final saved = await showFormSheet<bool>(
    context,
    title: vehicle == null ? 'Register vehicle or machine' : 'Edit ${vehicle.name}',
    child: _VehicleForm(vehicle: vehicle),
  );
  return saved == true;
}

const vehicleStatuses = ['active', 'maintenance', 'inactive', 'disposed'];

class _VehicleForm extends StatefulWidget {
  final Vehicle? vehicle;
  const _VehicleForm({this.vehicle});
  @override
  State<_VehicleForm> createState() => _VehicleFormState();
}

class _VehicleFormState extends State<_VehicleForm> {
  final _form = GlobalKey<FormState>();
  late final Vehicle? v = widget.vehicle;
  late final _name = TextEditingController(text: v?.name);
  late final _plate = TextEditingController(text: v?.plateNumber);
  late final _type = TextEditingController(text: v?.vehicleType);
  late final _make = TextEditingController(text: v?.manufacturer);
  late final _model = TextEditingController(text: v?.model);
  late final _year = TextEditingController(text: v?.year?.toString());
  late final _driver = TextEditingController(text: v?.driverName);
  late final _mileage = TextEditingController(text: (v?.mileage ?? 0).toStringAsFixed(0));
  late final _value = TextEditingController(text: v?.currentValue?.toStringAsFixed(2));
  late String _category = v?.categoryCode ?? 'VEHICLES';
  late String _status = v?.status ?? 'active';
  late String? _insurance = v?.insuranceExpiry;
  late String? _registration = v?.registrationExpiry;
  bool _busy = false;
  String? _error;

  String? _opt(TextEditingController c) => c.text.trim().isEmpty ? null : c.text.trim();

  Future<void> _save() async {
    if (!_form.currentState!.validate() || _busy) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    final body = <String, dynamic>{
      'plate_number': _opt(_plate),
      'vehicle_type': _opt(_type),
      'manufacturer': _opt(_make),
      'model': _opt(_model),
      'year': _year.text.trim().isEmpty ? null : int.parse(_year.text.trim()),
      'driver_name': _opt(_driver),
      'mileage': double.tryParse(_mileage.text.trim()) ?? 0,
      'status': _status,
      'insurance_expiry': _insurance,
      'registration_expiry': _registration,
      'current_value': _value.text.trim().isEmpty ? null : double.parse(_value.text.trim().replaceAll(',', '')),
    };
    try {
      if (v == null) {
        await Api.post('/vehicles', {...body, 'name': _name.text.trim(), 'category': _category});
      } else {
        await Api.patch('/vehicles/${v!.id}', body);
      }
      if (mounted) {
        showSnack(context, v == null ? 'Asset registered' : 'Asset updated');
        Navigator.pop(context, true);
      }
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _busy = false;
        _error = describeApiError(e);
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    Widget text(TextEditingController c, String label, {int max = 50, TextInputType? keyboard, String? Function(String?)? validator}) =>
        FieldGap(TextFormField(controller: c, maxLength: max, keyboardType: keyboard, validator: validator, decoration: InputDecoration(labelText: label, counterText: '')));

    return Form(
      key: _form,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        FormErrorBanner(_error),
        if (v == null) ...[
          text(_name, 'Name / asset number', max: 150, validator: (x) => Validators.requiredText(x, field: 'Name')),
          FieldGap(AppSelect<String>(
            label: 'Category',
            initialValue: _category,
            items: const [
              SelectItem('VEHICLES', 'Vehicle'),
              SelectItem('MACHINES', 'Machine (heavy equipment)'),
              SelectItem('EQUIPMENT', 'Equipment'),
              SelectItem('ELECTRONICS', 'Electronics'),
              SelectItem('FURNITURE', 'Furniture'),
              SelectItem('OTHER_ASSETS', 'Other asset'),
            ],
            onChanged: (x) => setState(() => _category = x!),
          )),
        ],
        text(_plate, 'Plate number'),
        text(_type, 'Type (e.g. truck, excavator)'),
        text(_make, 'Manufacturer'),
        text(_model, 'Model'),
        text(_year, 'Year', keyboard: TextInputType.number, validator: (x) {
          final t = (x ?? '').trim();
          if (t.isEmpty) return null;
          final y = int.tryParse(t);
          return y == null || y < 1950 || y > 2100 ? 'Use a 4-digit year' : null;
        }),
        text(_driver, 'Driver / operator', max: 150),
        text(_mileage, 'Mileage (km)', keyboard: TextInputType.number, validator: (x) => double.tryParse((x ?? '').trim()) == null || double.parse(x!.trim()) < 0 ? 'Enter a number' : null),
        FieldGap(AppSelect<String>(
          label: 'Status',
          initialValue: _status,
          items: [for (final s in vehicleStatuses) SelectItem(s, s[0].toUpperCase() + s.substring(1))],
          onChanged: (x) => setState(() => _status = x!),
        )),
        DateField(label: 'Insurance expiry', value: _insurance, allowFuture: true, onChanged: (d) => setState(() => _insurance = d)),
        DateField(label: 'Registration expiry', value: _registration, allowFuture: true, onChanged: (d) => setState(() => _registration = d)),
        text(_value, 'Current value (ETB)', keyboard: const TextInputType.numberWithOptions(decimal: true), validator: (x) => (x ?? '').trim().isEmpty ? null : Validators.amount(x)),
        SubmitButton(label: 'Save', busy: _busy, onPressed: _save),
      ]),
    );
  }
}
