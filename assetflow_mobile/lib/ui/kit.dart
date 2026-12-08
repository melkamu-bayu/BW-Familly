import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/api_client.dart';
import '../core/format.dart';
import '../core/theme.dart';

/// Design-system building blocks shared by every screen. Visual language
/// matches the admin web (cards with 1px borders, status pills, KPI tiles).

class Gap extends SizedBox {
  const Gap(double size, {super.key}) : super(width: size, height: size);
}

/// Page scaffold with a large title, optional actions and pull-to-refresh.
class PageScaffold extends StatelessWidget {
  final String title;
  final String? subtitle;
  final List<Widget> actions;
  final List<Widget> children;
  final Future<void> Function()? onRefresh;
  final Widget? floatingActionButton;
  final bool showBack;

  /// Custom content for the app bar (the branded home header). It stays
  /// fixed at the top while the page scrolls; [title] still names the page.
  final Widget? header;

  /// App-bar height when [header] is used.
  final double headerHeight;

  const PageScaffold({
    super.key,
    required this.title,
    this.subtitle,
    this.actions = const [],
    required this.children,
    this.onRefresh,
    this.floatingActionButton,
    this.showBack = false,
    this.header,
    this.headerHeight = 76,
  });

  @override
  Widget build(BuildContext context) {
    final list = ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: EdgeInsets.fromLTRB(16, header == null ? 4 : 8, 16, 96),
      children: [
        if (subtitle != null && header == null)
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: Text(subtitle!, style: const TextStyle(color: AppTheme.text2)),
          ),
        ...children,
      ],
    );
    return Scaffold(
      appBar: header != null
          ? AppBar(
              automaticallyImplyLeading: false,
              toolbarHeight: headerHeight,
              titleSpacing: 16,
              title: header,
              // a soft shadow appears when content scrolls under the fixed header
              scrolledUnderElevation: 3,
              shadowColor: const Color(0x260B1A33),
            )
          : AppBar(
              automaticallyImplyLeading: showBack,
              title: Text(title, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 21)),
              actions: [...actions, const SizedBox(width: 4)],
            ),
      floatingActionButton: floatingActionButton,
      body: SafeArea(
        top: false,
        child: onRefresh == null ? list : RefreshIndicator(onRefresh: onRefresh!, child: list),
      ),
    );
  }
}

class SectionCard extends StatelessWidget {
  final String? title;
  final Widget? trailing;
  final Widget child;
  final EdgeInsetsGeometry padding;
  const SectionCard({super.key, this.title, this.trailing, required this.child, this.padding = const EdgeInsets.all(14)});

  @override
  Widget build(BuildContext context) {
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      clipBehavior: Clip.antiAlias,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (title != null)
            Padding(
              padding: const EdgeInsets.fromLTRB(14, 12, 8, 4),
              child: Row(children: [
                Expanded(child: Text(title!, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 15))),
                if (trailing != null) trailing!,
              ]),
            ),
          Padding(padding: padding, child: child),
        ],
      ),
    );
  }
}

enum Tone { neutral, positive, negative, warning, info }

Color toneColor(Tone t) => switch (t) {
      Tone.positive => AppTheme.success,
      Tone.negative => AppTheme.danger,
      Tone.warning => AppTheme.warning,
      Tone.info => AppTheme.blue,
      Tone.neutral => AppTheme.ink,
    };

/// A KPI tile: label, big value, optional sub-line.
class KpiTile extends StatelessWidget {
  final String label;
  final String value;
  final String? sub;
  final Tone tone;
  final IconData? icon;
  const KpiTile({super.key, required this.label, required this.value, this.sub, this.tone = Tone.neutral, this.icon});

  @override
  Widget build(BuildContext context) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            Row(children: [
              if (icon != null) ...[Icon(icon, size: 16, color: AppTheme.text2), const Gap(6)],
              Expanded(
                // two lines so labels such as "Cash & bank balance" are never cut on small phones
                child: Text(label,
                    maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(color: AppTheme.text2, fontSize: 12.5, height: 1.25)),
              ),
            ]),
            const Gap(6),
            FittedBox(
              fit: BoxFit.scaleDown,
              alignment: Alignment.centerLeft,
              // single line: shrinks to fit instead of wrapping (and keeps
              // equal-height rows from reserving space for wrapped lines)
              child: Text(value, maxLines: 1, softWrap: false, style: TextStyle(fontSize: 19, fontWeight: FontWeight.w800, color: toneColor(tone))),
            ),
            if (sub != null) ...[
              const Gap(3),
              Text(sub!, maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(color: AppTheme.muted, fontSize: 11.5, height: 1.25)),
            ],
          ],
        ),
      ),
    );
  }
}

/// Two KPI tiles per row (wraps on any width).
class KpiGrid extends StatelessWidget {
  final List<Widget> tiles;
  const KpiGrid({super.key, required this.tiles});

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(builder: (context, c) {
      final columns = c.maxWidth > 560 ? 4 : 2;
      final w = (c.maxWidth - (columns - 1) * 8) / columns;
      // Rows of equal-height tiles, so a label that wraps on a small phone
      // does not leave its neighbour shorter.
      final rows = <Widget>[];
      for (var i = 0; i < tiles.length; i += columns) {
        final row = tiles.sublist(i, i + columns > tiles.length ? tiles.length : i + columns);
        rows.add(IntrinsicHeight(
          child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            for (var j = 0; j < columns; j++) ...[
              if (j > 0) const SizedBox(width: 8),
              SizedBox(width: w, child: j < row.length ? row[j] : const SizedBox.shrink()),
            ],
          ]),
        ));
        if (i + columns < tiles.length) rows.add(const SizedBox(height: 8));
      }
      return Padding(padding: const EdgeInsets.only(bottom: 12), child: Column(children: rows));
    });
  }
}

Tone statusTone(String? status) {
  final s = (status ?? '').toLowerCase();
  if (['active', 'paid', 'received', 'occupied', 'completed', 'ready'].contains(s)) return Tone.positive;
  if (['inactive', 'outstanding', 'suspended', 'closed', 'disposed', 'locked', 'rejected'].contains(s)) return Tone.negative;
  if (['partial', 'pending', 'maintenance', 'planning', 'vacant'].contains(s)) return Tone.warning;
  if (['advance', 'investment'].contains(s)) return Tone.info;
  return Tone.neutral;
}

class StatusPill extends StatelessWidget {
  final String label;
  final Tone? tone;
  const StatusPill(this.label, {super.key, this.tone});

  @override
  Widget build(BuildContext context) {
    final t = tone ?? statusTone(label);
    final bg = switch (t) {
      Tone.positive => AppTheme.success50,
      Tone.negative => AppTheme.danger50,
      Tone.warning => AppTheme.warning50,
      Tone.info => AppTheme.brand50,
      Tone.neutral => const Color(0xFFF0F3F9),
    };
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(color: bg, borderRadius: BorderRadius.circular(99)),
      child: Text(Fmt.humanize(label), style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700, color: toneColor(t == Tone.neutral ? Tone.neutral : t))),
    );
  }
}

class EmptyState extends StatelessWidget {
  final String title;
  final String? message;
  final IconData icon;
  final Widget? action;
  const EmptyState({super.key, required this.title, this.message, this.icon = Icons.inbox_outlined, this.action});

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 28, horizontal: 16),
      child: Column(children: [
        Icon(icon, size: 40, color: AppTheme.muted),
        const Gap(8),
        Text(title, textAlign: TextAlign.center, style: const TextStyle(fontWeight: FontWeight.w700, color: AppTheme.text2)),
        if (message != null) ...[
          const Gap(4),
          Text(message!, textAlign: TextAlign.center, style: const TextStyle(color: AppTheme.muted)),
        ],
        if (action != null) ...[const Gap(12), action!],
      ]),
    );
  }
}

class ErrorView extends StatelessWidget {
  final Object error;
  final VoidCallback? onRetry;
  const ErrorView({super.key, required this.error, this.onRetry});

  @override
  Widget build(BuildContext context) {
    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(color: AppTheme.danger50, borderRadius: BorderRadius.circular(10)),
      child: Row(children: [
        const Icon(Icons.error_outline, color: AppTheme.danger),
        const Gap(10),
        Expanded(child: Text(describeApiError(error), style: const TextStyle(color: AppTheme.danger))),
        if (onRetry != null) TextButton(onPressed: onRetry, child: const Text('Retry')),
      ]),
    );
  }
}

class LoadingBlock extends StatelessWidget {
  final double height;
  const LoadingBlock({super.key, this.height = 120});

  @override
  Widget build(BuildContext context) => SizedBox(
        height: height,
        child: const Center(child: CircularProgressIndicator(strokeWidth: 2.5)),
      );
}

/// Renders an AsyncValue with consistent loading / error / data states.
class AsyncBlock<T> extends StatelessWidget {
  final AsyncValue<T> value;
  final Widget Function(T data) builder;
  final VoidCallback? onRetry;
  final double loadingHeight;
  const AsyncBlock({super.key, required this.value, required this.builder, this.onRetry, this.loadingHeight = 120});

  @override
  Widget build(BuildContext context) {
    return value.when(
      skipLoadingOnRefresh: true,
      data: builder,
      loading: () => LoadingBlock(height: loadingHeight),
      error: (e, _) => ErrorView(error: e, onRetry: onRetry),
    );
  }
}

/// Bottom-aligned row with label and value (detail sheets).
class InfoRow extends StatelessWidget {
  final String label;
  final String value;
  final Color? valueColor;
  const InfoRow(this.label, this.value, {super.key, this.valueColor});

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 5),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        SizedBox(width: 130, child: Text(label, style: const TextStyle(color: AppTheme.text2))),
        Expanded(child: Text(value, style: TextStyle(fontWeight: FontWeight.w600, color: valueColor))),
      ]),
    );
  }
}

class SearchField extends StatelessWidget {
  final String hint;
  final ValueChanged<String> onChanged;
  const SearchField({super.key, required this.hint, required this.onChanged});

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: TextField(
        onChanged: onChanged,
        textInputAction: TextInputAction.search,
        decoration: InputDecoration(
          hintText: hint,
          prefixIcon: const Icon(Icons.search),
          isDense: true,
        ),
      ),
    );
  }
}

void showSnack(BuildContext context, String message, {bool error = false}) {
  ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(SnackBar(
      content: Text(message),
      backgroundColor: error ? AppTheme.danger : AppTheme.success,
      behavior: SnackBarBehavior.floating,
    ));
}

Future<bool> confirmAction(BuildContext context,
    {required String title, required String message, String confirmLabel = 'Confirm', bool danger = false}) async {
  final ok = await showDialog<bool>(
    context: context,
    builder: (context) => AlertDialog(
      title: Text(title),
      content: Text(message),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
        FilledButton(
          style: danger ? FilledButton.styleFrom(backgroundColor: AppTheme.danger) : null,
          onPressed: () => Navigator.pop(context, true),
          child: Text(confirmLabel),
        ),
      ],
    ),
  );
  return ok ?? false;
}

/// Opens a scrollable bottom-sheet form that resizes above the keyboard.
Future<T?> showFormSheet<T>(BuildContext context, {required String title, required Widget child}) {
  return showModalBottomSheet<T>(
    context: context,
    isScrollControlled: true,
    useSafeArea: true,
    showDragHandle: true,
    builder: (context) {
      // Android draws edge to edge: keep the form clear of the system
      // navigation bar (gesture or 3-button) and, when open, the keyboard.
      final mq = MediaQuery.of(context);
      final bottom = mq.viewInsets.bottom > mq.viewPadding.bottom ? mq.viewInsets.bottom : mq.viewPadding.bottom;
      return Padding(
      padding: EdgeInsets.only(bottom: bottom),
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(16, 0, 16, 20),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: [
          Text(title, style: const TextStyle(fontSize: 19, fontWeight: FontWeight.w800)),
          const Gap(14),
          child,
        ]),
      ),
    );
    },
  );
}

/// Primary submit button that disables itself while [busy] (prevents duplicate submissions).
class SubmitButton extends StatelessWidget {
  final String label;
  final bool busy;
  final VoidCallback? onPressed;
  const SubmitButton({super.key, required this.label, required this.busy, required this.onPressed});

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(top: 8),
      child: FilledButton(
        style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(50)),
        onPressed: busy ? null : onPressed,
        child: busy
            ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2.4, color: Colors.white))
            : Text(label, style: const TextStyle(fontWeight: FontWeight.w700)),
      ),
    );
  }
}

class FormErrorBanner extends StatelessWidget {
  final String? message;
  const FormErrorBanner(this.message, {super.key});

  @override
  Widget build(BuildContext context) {
    if (message == null) return const SizedBox.shrink();
    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(color: AppTheme.danger50, borderRadius: BorderRadius.circular(10)),
      child: Text(message!, style: const TextStyle(color: AppTheme.danger)),
    );
  }
}

/// Labelled form field spacing helper.
class FieldGap extends StatelessWidget {
  final Widget child;
  const FieldGap(this.child, {super.key});
  @override
  Widget build(BuildContext context) => Padding(padding: const EdgeInsets.only(bottom: 12), child: child);
}

/// Date picker field that shows an ISO date.
class DateField extends StatelessWidget {
  final String label;
  final String? value;
  final ValueChanged<String> onChanged;
  final bool allowFuture;
  const DateField({super.key, required this.label, required this.value, required this.onChanged, this.allowFuture = false});

  @override
  Widget build(BuildContext context) {
    return FieldGap(InkWell(
      onTap: () async {
        final now = DateTime.now();
        final initial = DateTime.tryParse(value ?? '') ?? now;
        final picked = await showDatePicker(
          context: context,
          initialDate: initial,
          firstDate: DateTime(2000),
          lastDate: allowFuture ? DateTime(now.year + 10) : now,
        );
        if (picked != null) onChanged(Fmt.isoDate(picked));
      },
      child: InputDecorator(
        decoration: InputDecoration(labelText: label, suffixIcon: const Icon(Icons.calendar_today_outlined, size: 18)),
        child: Text(value == null || value!.isEmpty ? 'Select…' : Fmt.date(value)),
      ),
    ));
  }
}
