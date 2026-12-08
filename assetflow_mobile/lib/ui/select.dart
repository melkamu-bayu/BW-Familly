import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../core/theme.dart';

/// One choice in an [AppSelect].
class SelectItem<T> {
  final T value;
  final String label;
  final String? detail;
  final bool enabled;
  const SelectItem(this.value, this.label, {this.detail, this.enabled = true});
}

/// Lists at or below this size open as a menu anchored to the field;
/// longer lists open as a searchable bottom sheet.
const int kAnchoredMenuMaxItems = 6;

/// Gap between a field and the menu it opens.
const double kMenuGap = 4;

/// The app's single dropdown/select field.
///
/// Replaces Flutter's DropdownButtonFormField, whose menu opens *over* the
/// field (aligned to the selected item), can grow to nearly the full screen
/// height and lets long labels overflow. Here:
/// - short lists open just below the field, exactly as wide as it, and
///   never taller than the space below it; when fewer than three options
///   would fit below (near the screen bottom, landscape, very large text)
///   the searchable sheet is used instead, so a menu never covers its field;
/// - long lists open as a bottom sheet with search, capped in height and
///   kept clear of the keyboard and the system navigation bar;
/// - labels never overflow (two lines in the menu, one line in the field);
/// - the field looks like every other input, including error and
///   disabled states, and works with [Form] validation.
class AppSelect<T> extends FormField<T> {
  AppSelect({
    super.key,
    required String label,
    required List<SelectItem<T>> items,
    super.initialValue,
    ValueChanged<T?>? onChanged,
    super.validator,
    String? helperText,
    String? hint,
    bool enabled = true,
    bool loading = false,
    bool? searchable,
    bool dense = false,
  }) : super(
          enabled: enabled && !loading,
          builder: (state) => _AppSelectBody<T>(
            state: state,
            label: label,
            items: items,
            onChanged: onChanged,
            helperText: helperText,
            hint: hint,
            loading: loading,
            searchable: searchable ?? items.length > kAnchoredMenuMaxItems,
            dense: dense,
          ),
        );
}

class _AppSelectBody<T> extends StatefulWidget {
  final FormFieldState<T> state;
  final String label;
  final List<SelectItem<T>> items;
  final ValueChanged<T?>? onChanged;
  final String? helperText;
  final String? hint;
  final bool loading;
  final bool searchable;
  final bool dense;
  const _AppSelectBody({
    required this.state,
    required this.label,
    required this.items,
    required this.onChanged,
    required this.helperText,
    required this.hint,
    required this.loading,
    required this.searchable,
    required this.dense,
  });

  @override
  State<_AppSelectBody<T>> createState() => _AppSelectBodyState<T>();
}

class _AppSelectBodyState<T> extends State<_AppSelectBody<T>> {
  final _menu = MenuController();
  bool _open = false;
  double _menuMaxHeight = 420;

  SelectItem<T>? get _selected {
    for (final i in widget.items) {
      if (i.value == widget.state.value) return i;
    }
    return null;
  }

  void _choose(T value) {
    widget.state.didChange(value);
    widget.onChanged?.call(value);
  }

  Future<void> _openPicker() async {
    if (!widget.state.widget.enabled || widget.items.isEmpty) return;
    // Close the keyboard first so the menu is placed against the real
    // available space rather than the space above the keyboard.
    FocusManager.instance.primaryFocus?.unfocus();
    if (_menu.isOpen) {
      _menu.close();
      return;
    }
    final below = widget.searchable ? null : _spaceBelow();
    if (below == null) {
      setState(() => _open = true);
      final picked = await showSelectSheet<T>(context, title: widget.label, items: widget.items, selected: widget.state.value);
      if (mounted) setState(() => _open = false);
      if (picked != null) _choose(picked.value);
    } else {
      setState(() => _menuMaxHeight = below);
      _menu.open();
    }
  }

  /// Height available for an anchored menu under the field, or null when
  /// fewer than three options (or the whole list, if shorter) would fit.
  double? _spaceBelow() {
    final box = context.findRenderObject();
    if (box is! RenderBox || !box.hasSize) return null;
    final mq = MediaQuery.of(context);
    final fieldBottom = box.localToGlobal(Offset(0, box.size.height)).dy;
    final screenBottom = mq.size.height - math.max(mq.viewPadding.bottom, mq.viewInsets.bottom) - 8;
    final space = screenBottom - fieldBottom - kMenuGap;
    final scaler = MediaQuery.textScalerOf(context);
    final line = scaler.scale(15) * 1.4;
    final detailLine = scaler.scale(12.5) * 1.4;
    final charsPerLine = (box.size.width - 60) / (scaler.scale(15) * 0.55);
    double rowHeight(SelectItem<T> i) {
      final lines = i.label.length > charsPerLine ? 2 : 1;
      return math.max(48, 16 + line * lines + (i.detail == null ? 0 : detailLine));
    }
    final rows = widget.items.map(rowHeight).toList();
    final all = rows.fold<double>(12, (a, b) => a + b);
    final firstThree = rows.take(3).fold<double>(12, (a, b) => a + b);
    if (space < math.min(all, firstThree)) return null;
    return math.min(space, _menuMaxHeightCap(context));
  }

  @override
  Widget build(BuildContext context) {
    final state = widget.state;
    final enabled = state.widget.enabled;
    final selected = _selected;
    final field = InputDecorator(
      isEmpty: selected == null,
      isFocused: _open,
      decoration: InputDecoration(
        labelText: widget.label,
        hintText: widget.hint,
        helperText: widget.helperText,
        errorText: state.errorText,
        enabled: enabled,
        isDense: widget.dense,
        suffixIcon: widget.loading
            ? const Padding(padding: EdgeInsets.all(14), child: SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2)))
            : AnimatedRotation(
                turns: _open ? 0.5 : 0,
                duration: const Duration(milliseconds: 150),
                child: Icon(Icons.expand_more, color: enabled ? AppTheme.text2 : AppTheme.border),
              ),
      ),
      child: selected == null
          ? null
          : Text(selected.label, maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(color: enabled ? null : AppTheme.text2)),
    );

    final tappable = Semantics(
      button: true,
      enabled: enabled,
      label: widget.label,
      value: selected?.label,
      child: InkWell(
        borderRadius: BorderRadius.circular(14),
        onTap: enabled ? _openPicker : null,
        child: field,
      ),
    );
    if (widget.searchable) return tappable;

    return LayoutBuilder(builder: (context, box) {
      final width = box.maxWidth;
      final maxHeight = _menuMaxHeight;
      return MenuAnchor(
        controller: _menu,
        alignmentOffset: const Offset(0, kMenuGap),
        onOpen: () => setState(() => _open = true),
        onClose: () => setState(() => _open = false),
        style: MenuStyle(
          backgroundColor: const WidgetStatePropertyAll(Colors.white),
          surfaceTintColor: const WidgetStatePropertyAll(Colors.transparent),
          elevation: const WidgetStatePropertyAll(6),
          shadowColor: const WidgetStatePropertyAll(Color(0x330B1A33)),
          shape: WidgetStatePropertyAll(RoundedRectangleBorder(borderRadius: BorderRadius.circular(14), side: const BorderSide(color: AppTheme.border))),
          padding: const WidgetStatePropertyAll(EdgeInsets.symmetric(vertical: 6)),
          minimumSize: WidgetStatePropertyAll(Size(width, 0)),
          maximumSize: WidgetStatePropertyAll(Size(width, maxHeight)),
        ),
        menuChildren: [
          for (final item in widget.items)
            _MenuOption<T>(
              item: item,
              width: width,
              selected: selected != null && item.value == selected.value,
              onPressed: () => _choose(item.value),
            ),
        ],
        builder: (context, controller, child) => tappable,
      );
    });
  }
}

/// Menus never take more than about half of the visible screen, so the
/// field and its context stay visible on short and landscape screens.
double _menuMaxHeightCap(BuildContext context) {
  final mq = MediaQuery.of(context);
  final visible = mq.size.height - mq.viewPadding.vertical - mq.viewInsets.bottom;
  return (visible * 0.5).clamp(160.0, 420.0);
}

class _MenuOption<T> extends StatelessWidget {
  final SelectItem<T> item;
  final double width;
  final bool selected;
  final VoidCallback onPressed;
  const _MenuOption({required this.item, required this.width, required this.selected, required this.onPressed});

  @override
  Widget build(BuildContext context) {
    return MenuItemButton(
      onPressed: item.enabled ? onPressed : null,
      style: ButtonStyle(
        minimumSize: WidgetStatePropertyAll(Size(width, 48)),
        padding: const WidgetStatePropertyAll(EdgeInsets.symmetric(horizontal: 16, vertical: 8)),
        backgroundColor: WidgetStatePropertyAll(selected ? AppTheme.brand50 : null),
      ),
      trailingIcon: selected ? const Icon(Icons.check, size: 20, color: AppTheme.blue) : null,
      child: ConstrainedBox(
        // leave room for padding and the check mark
        constraints: BoxConstraints(maxWidth: width - 32 - (selected ? 44 : 0)),
        child: _OptionText(item: item, selected: selected),
      ),
    );
  }
}

class _OptionText extends StatelessWidget {
  final SelectItem item;
  final bool selected;
  const _OptionText({required this.item, required this.selected});

  @override
  Widget build(BuildContext context) {
    return Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(
        item.label,
        maxLines: 2,
        overflow: TextOverflow.ellipsis,
        style: TextStyle(
          fontSize: 15,
          fontWeight: selected ? FontWeight.w700 : FontWeight.w500,
          color: item.enabled ? (selected ? AppTheme.blue : AppTheme.navy) : AppTheme.text2,
        ),
      ),
      if (item.detail != null)
        Text(item.detail!, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 12.5, color: AppTheme.text2)),
    ]);
  }
}

/// Searchable bottom-sheet picker, used for long lists and for filter
/// choices. Returns the picked item, or null when dismissed.
Future<SelectItem<T>?> showSelectSheet<T>(
  BuildContext context, {
  required String title,
  required List<SelectItem<T>> items,
  T? selected,
}) {
  return showModalBottomSheet<SelectItem<T>>(
    context: context,
    isScrollControlled: true,
    useSafeArea: true,
    showDragHandle: true,
    builder: (context) => _SelectSheet<T>(title: title, items: items, selected: selected),
  );
}

class _SelectSheet<T> extends StatefulWidget {
  final String title;
  final List<SelectItem<T>> items;
  final T? selected;
  const _SelectSheet({required this.title, required this.items, required this.selected});
  @override
  State<_SelectSheet<T>> createState() => _SelectSheetState<T>();
}

class _SelectSheetState<T> extends State<_SelectSheet<T>> {
  String _q = '';

  @override
  Widget build(BuildContext context) {
    final mq = MediaQuery.of(context);
    final bottom = mq.viewInsets.bottom > mq.viewPadding.bottom ? mq.viewInsets.bottom : mq.viewPadding.bottom;
    final q = _q.trim().toLowerCase();
    final shown = q.isEmpty
        ? widget.items
        : widget.items.where((i) => i.label.toLowerCase().contains(q) || (i.detail ?? '').toLowerCase().contains(q)).toList();
    final showSearch = widget.items.length > kAnchoredMenuMaxItems;
    return Padding(
      padding: EdgeInsets.only(bottom: bottom),
      child: ConstrainedBox(
        constraints: BoxConstraints(maxHeight: (mq.size.height - mq.viewPadding.vertical - mq.viewInsets.bottom) * 0.75),
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 0, 20, 8),
            child: Text(widget.title, maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800)),
          ),
          if (showSearch)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
              child: TextField(
                autofocus: false,
                onChanged: (v) => setState(() => _q = v),
                textInputAction: TextInputAction.search,
                decoration: const InputDecoration(hintText: 'Search', prefixIcon: Icon(Icons.search), isDense: true),
              ),
            ),
          Flexible(
            child: shown.isEmpty
                ? const Padding(padding: EdgeInsets.all(24), child: Text('No matches', textAlign: TextAlign.center, style: TextStyle(color: AppTheme.text2)))
                : ListView.builder(
                    shrinkWrap: true,
                    padding: const EdgeInsets.only(bottom: 12),
                    itemCount: shown.length,
                    itemBuilder: (context, i) {
                      final item = shown[i];
                      final isSel = item.value == widget.selected;
                      return ListTile(
                        enabled: item.enabled,
                        selected: isSel,
                        selectedTileColor: AppTheme.brand50,
                        minTileHeight: 52,
                        contentPadding: const EdgeInsets.symmetric(horizontal: 20),
                        title: Text(item.label, maxLines: 2, overflow: TextOverflow.ellipsis, style: TextStyle(fontWeight: isSel ? FontWeight.w700 : FontWeight.w500)),
                        subtitle: item.detail == null ? null : Text(item.detail!, maxLines: 1, overflow: TextOverflow.ellipsis),
                        trailing: isSel ? const Icon(Icons.check, color: AppTheme.blue) : null,
                        onTap: () => Navigator.pop(context, item),
                      );
                    },
                  ),
          ),
        ]),
      ),
    );
  }
}
