import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../core/api_client.dart';
import '../../core/format.dart';
import '../../core/theme.dart';
import '../../data/api.dart';
import '../../data/entities.dart';
import '../../data/providers.dart';
import '../../ui/kit.dart';
import 'ventures_screen.dart';

const _maxDocBytes = 10 * 1024 * 1024;
const _docExtensions = ['pdf', 'png', 'jpg', 'jpeg', 'docx', 'xlsx'];

/// One business: overview, assets, assignment history and documents.
class VentureDetailScreen extends ConsumerStatefulWidget {
  final String ventureId;
  const VentureDetailScreen({super.key, required this.ventureId});
  @override
  ConsumerState<VentureDetailScreen> createState() => _VentureDetailScreenState();
}

class _VentureDetailScreenState extends ConsumerState<VentureDetailScreen> {
  String _tab = 'overview';

  @override
  Widget build(BuildContext context) {
    final detail = ref.watch(ventureDetailProvider(widget.ventureId));
    final canManage = ref.canManageVentures;
    final v = detail.valueOrNull;
    return PageScaffold(
      title: v?.name ?? 'Business',
      showBack: true,
      actions: [
        if (canManage && v != null)
          IconButton(
            tooltip: 'Edit',
            icon: const Icon(Icons.edit_outlined),
            onPressed: () async {
              final types = await ref.read(ventureTypesProvider.future);
              if (!context.mounted) return;
              final id = await openVentureForm(context, types: types, venture: v);
              if (id != null) invalidateVentures(ref);
            },
          ),
      ],
      onRefresh: () async => ref.invalidate(ventureDetailProvider(widget.ventureId)),
      children: [
        AsyncBlock<VentureDetail>(
          value: detail,
          onRetry: () => ref.invalidate(ventureDetailProvider(widget.ventureId)),
          builder: (v) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
              StatusPill(v.businessType ?? '—', tone: Tone.info),
              StatusPill(v.status),
            ]),
            const Gap(12),
            // all four sections stay visible (they wrap on narrow phones)
            Wrap(spacing: 8, runSpacing: 4, children: [
              for (final t in [
                ('overview', 'Overview'),
                ('assets', 'Assets (${v.assets.length})'),
                ('history', 'History'),
                ('documents', 'Documents (${v.documents.length})'),
              ])
                ChoiceChip(label: Text(t.$2), selected: _tab == t.$1, onSelected: (_) => setState(() => _tab = t.$1)),
            ]),
            const Gap(12),
            switch (_tab) {
              'assets' => _AssetsTab(venture: v, canManage: canManage),
              'history' => _HistoryTab(venture: v),
              'documents' => _DocumentsTab(venture: v, canManage: canManage),
              _ => _Overview(venture: v),
            },
          ]),
        ),
      ],
    );
  }
}

class _Overview extends StatelessWidget {
  final VentureDetail venture;
  const _Overview({required this.venture});

  @override
  Widget build(BuildContext context) {
    final v = venture;
    String money(double? x) => x == null ? '—' : Fmt.money(x);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      KpiGrid(tiles: [
        KpiTile(label: 'Revenue', value: Fmt.money(v.revenue)),
        KpiTile(label: 'Expenses', value: Fmt.money(v.expenses)),
        KpiTile(label: 'Net', value: Fmt.money(v.net), tone: v.net >= 0 ? Tone.positive : Tone.negative),
        KpiTile(label: 'Valuation', value: money(v.currentValuation)),
      ]),
      SectionCard(
        title: 'Details',
        child: Column(children: [
          InfoRow('Location', v.location ?? '—'),
          InfoRow('Responsible person', v.responsiblePerson ?? '—'),
          InfoRow('Start date', v.startDate == null ? '—' : Fmt.date(v.startDate)),
          InfoRow('Initial capital', money(v.initialCapital)),
          InfoRow('Current valuation', money(v.currentValuation)),
          InfoRow('Created', '${Fmt.dateTime(v.createdAt)}${v.createdBy != null ? ' · ${v.createdBy}' : ''}'),
        ]),
      ),
      if ((v.description ?? '').isNotEmpty) SectionCard(title: 'Description', child: Text(v.description!)),
      if ((v.notes ?? '').isNotEmpty) SectionCard(title: 'Notes', child: Text(v.notes!)),
      if (v.legacyLedger.isNotEmpty)
        SectionCard(
          title: 'Historical project ledger (read-only)',
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const Text('Entries of the retired gold-mining project ledger. Record new revenue and expenses in the Money tab.',
                style: TextStyle(color: AppTheme.text2, fontSize: 12)),
            for (final e in v.legacyLedger)
              InfoRow('${Fmt.date(e.txnDate)} · ${Fmt.humanize(e.txnType)}${e.category != null ? ' · ${Fmt.humanize(e.category)}' : ''}', Fmt.money(e.amount)),
          ]),
        ),
        ),
      const Padding(
        padding: EdgeInsets.only(top: 6),
        child: Text('Record revenue and expenses for this business in the Money tab.', style: TextStyle(color: AppTheme.text2, fontSize: 12)),
      ),
    ]);
  }
}

class _AssetsTab extends ConsumerWidget {
  final VentureDetail venture;
  final bool canManage;
  const _AssetsTab({required this.venture, required this.canManage});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final v = venture;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (canManage && v.status != 'closed')
        Padding(
          padding: const EdgeInsets.only(bottom: 10),
          child: Wrap(spacing: 8, runSpacing: 8, children: [
            FilledButton.icon(
              onPressed: () async {
                final changed = await showFormSheet<bool>(context, title: 'Assign assets', child: _AssignSheet(venture: v));
                if (changed == true) invalidateVentures(ref);
              },
              icon: const Icon(Icons.add_link),
              label: const Text('Assign assets'),
            ),
            OutlinedButton.icon(
              onPressed: () => context.push('/vehicles'),
              icon: const Icon(Icons.add),
              label: const Text('Register new asset'),
            ),
          ]),
        ),
      SectionCard(
        padding: EdgeInsets.zero,
        child: v.assets.isEmpty
            ? const EmptyState(title: 'No assets assigned yet', icon: Icons.inventory_2_outlined)
            : Column(children: [
                for (final a in v.assets)
                  ListTile(
                    key: ValueKey('asset-${a.assetId}'),
                    title: Text(a.name, style: const TextStyle(fontWeight: FontWeight.w700)),
                    subtitle: Text([a.category ?? '—', if (a.identifier != null) a.identifier!, 'since ${Fmt.date(a.assignedAt)}'].join(' · ')),
                    trailing: canManage
                        ? IconButton(
                            tooltip: 'Remove ${a.name}',
                            icon: const Icon(Icons.link_off, color: AppTheme.danger),
                            onPressed: () => _remove(context, ref, a),
                          )
                        : (a.status == null ? null : StatusPill(a.status!)),
                  ),
              ]),
      ),
    ]);
  }

  Future<void> _remove(BuildContext context, WidgetRef ref, VentureAsset a) async {
    final ok = await confirmAction(context,
        title: 'Remove ${a.name}?',
        message: '${a.name} will no longer belong to ${venture.name}. The asset itself, its transactions and the assignment history are kept.',
        confirmLabel: 'Remove',
        danger: true);
    if (!ok) return;
    try {
      await Api.delete('/ventures/${venture.id}/assets/${a.assetId}');
      if (context.mounted) showSnack(context, 'Asset removed (the asset record is kept)');
    } catch (e) {
      if (context.mounted) showSnack(context, describeApiError(e), error: true);
    }
    invalidateVentures(ref);
  }
}

class _AssignSheet extends ConsumerStatefulWidget {
  final VentureDetail venture;
  const _AssignSheet({required this.venture});
  @override
  ConsumerState<_AssignSheet> createState() => _AssignSheetState();
}

class _AssignSheetState extends ConsumerState<_AssignSheet> {
  String _search = '';
  final Map<String, VentureAsset> _picked = {};
  bool _busy = false;
  String? _error;

  Future<void> _assign() async {
    if (_picked.isEmpty || _busy) return;
    final moving = _picked.values.where((a) => a.currentVentureId != null).toList();
    if (moving.isNotEmpty) {
      final ok = await confirmAction(context,
          title: 'Transfer between businesses?',
          message: '${moving.map((a) => '${a.name} (from ${a.currentVentureName})').join(', ')} will move to ${widget.venture.name}. The earlier assignment stays in the history.',
          confirmLabel: 'Transfer');
      if (!ok) return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final r = await Api.post('/ventures/${widget.venture.id}/assets', {'asset_ids': _picked.keys.toList(), 'transfer': moving.isNotEmpty}) as Map;
      final assigned = (r['assigned'] as List?)?.length ?? 0;
      final transferred = (r['transferred'] as List?)?.length ?? 0;
      if (mounted) {
        showSnack(context, '$assigned assigned${transferred > 0 ? ', $transferred transferred' : ''}');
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
    final avail = ref.watch(availableAssetsProvider(_search));
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const Text('Choose assets that are already registered. Nothing is copied: each asset keeps its own record.', style: TextStyle(color: AppTheme.text2)),
      const Gap(8),
      FormErrorBanner(_error),
      SearchField(hint: 'Search assets…', onChanged: (v) => setState(() => _search = v.trim())),
      AsyncBlock<List<VentureAsset>>(
        value: avail,
        onRetry: () => ref.invalidate(availableAssetsProvider(_search)),
        builder: (all) {
          final items = all.where((a) => a.currentVentureId != widget.venture.id).toList();
          if (items.isEmpty) return const EmptyState(title: 'No other assets found', icon: Icons.inventory_2_outlined);
          return Column(children: [
            for (final a in items)
              CheckboxListTile(
                key: ValueKey('pick-${a.assetId}'),
                value: _picked.containsKey(a.assetId),
                onChanged: (on) => setState(() {
                  if (on == true) {
                    _picked[a.assetId] = a;
                  } else {
                    _picked.remove(a.assetId);
                  }
                }),
                title: Text(a.name),
                subtitle: Text([a.category ?? '—', a.currentVentureName == null ? 'Unassigned' : 'In ${a.currentVentureName}'].join(' · ')),
                controlAffinity: ListTileControlAffinity.leading,
                contentPadding: EdgeInsets.zero,
              ),
          ]);
        },
      ),
      const Gap(8),
      SubmitButton(label: _picked.isEmpty ? 'Assign' : 'Assign ${_picked.length}', busy: _busy, onPressed: _assign),
    ]);
  }
}

class _HistoryTab extends StatelessWidget {
  final VentureDetail venture;
  const _HistoryTab({required this.venture});

  @override
  Widget build(BuildContext context) => SectionCard(
        padding: EdgeInsets.zero,
        child: venture.history.isEmpty
            ? const EmptyState(title: 'No earlier assignments', icon: Icons.history)
            : Column(children: [
                for (final a in venture.history)
                  ListTile(
                    title: Text(a.name),
                    subtitle: Text('${Fmt.date(a.assignedAt)} → ${Fmt.date(a.unassignedAt)}${a.unassignedBy != null ? ' · ${a.unassignedBy}' : ''}'
                        '${(a.note ?? '').isNotEmpty ? '\n${a.note}' : ''}'),
                    trailing: StatusPill(a.endReason ?? 'ended', tone: a.endReason == 'transferred' ? Tone.info : null),
                  ),
              ]),
      );
}

class _DocumentsTab extends ConsumerStatefulWidget {
  final VentureDetail venture;
  final bool canManage;
  const _DocumentsTab({required this.venture, required this.canManage});
  @override
  ConsumerState<_DocumentsTab> createState() => _DocumentsTabState();
}

class _DocumentsTabState extends ConsumerState<_DocumentsTab> {
  bool _busy = false;

  Future<void> _upload() async {
    final res = await FilePicker.platform.pickFiles(type: FileType.custom, allowedExtensions: _docExtensions, withData: true);
    final file = res?.files.single;
    if (file == null || file.bytes == null || !mounted) return;
    if (file.size > _maxDocBytes) {
      showSnack(context, 'Documents can be at most 10 MB', error: true);
      return;
    }
    setState(() => _busy = true);
    try {
      await Api.upload('/ventures/${widget.venture.id}/documents', file.bytes!, file.name);
      if (mounted) showSnack(context, 'Document uploaded');
      invalidateVentures(ref);
    } catch (e) {
      if (mounted) showSnack(context, describeApiError(e), error: true);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _download(VentureDocument d) async {
    try {
      final bytes = await Api.bytes('/ventures/${widget.venture.id}/documents/${d.id}');
      final path = await FilePicker.platform.saveFile(dialogTitle: 'Save document', fileName: d.filename, bytes: bytes);
      if (mounted && path != null) showSnack(context, 'Saved ${d.filename}');
    } catch (e) {
      if (mounted) showSnack(context, describeApiError(e), error: true);
    }
  }

  Future<void> _remove(VentureDocument d) async {
    final ok = await confirmAction(context,
        title: 'Remove ${d.filename}?',
        message: 'The document is hidden from this business. The removal is recorded in the audit trail.',
        confirmLabel: 'Remove',
        danger: true);
    if (!ok) return;
    try {
      await Api.delete('/ventures/${widget.venture.id}/documents/${d.id}');
      if (mounted) showSnack(context, 'Document removed');
    } catch (e) {
      if (mounted) showSnack(context, describeApiError(e), error: true);
    }
    invalidateVentures(ref);
  }

  @override
  Widget build(BuildContext context) {
    final docs = widget.venture.documents;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (widget.canManage)
        Padding(
          padding: const EdgeInsets.only(bottom: 10),
          child: Align(
            alignment: Alignment.centerLeft,
            child: FilledButton.icon(
              onPressed: _busy ? null : _upload,
              icon: _busy ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)) : const Icon(Icons.upload_file),
              label: const Text('Upload document'),
            ),
          ),
        ),
      SectionCard(
        padding: EdgeInsets.zero,
        child: docs.isEmpty
            ? const EmptyState(title: 'No documents yet', message: 'PDF, PNG, JPG, DOCX or XLSX up to 10 MB', icon: Icons.description_outlined)
            : Column(children: [
                for (final d in docs)
                  ListTile(
                    leading: const Icon(Icons.description_outlined, color: AppTheme.blue),
                    title: Text(d.filename),
                    subtitle: Text('${(d.sizeBytes / 1024).ceil()} KB · ${Fmt.date(d.uploadedAt)}${d.uploadedBy != null ? ' · ${d.uploadedBy}' : ''}'),
                    trailing: Row(mainAxisSize: MainAxisSize.min, children: [
                      IconButton(tooltip: 'Download ${d.filename}', icon: const Icon(Icons.download_outlined), onPressed: () => _download(d)),
                      if (widget.canManage)
                        IconButton(tooltip: 'Remove ${d.filename}', icon: const Icon(Icons.delete_outline, color: AppTheme.danger), onPressed: () => _remove(d)),
                    ]),
                  ),
              ]),
      ),
    ]);
  }
}
